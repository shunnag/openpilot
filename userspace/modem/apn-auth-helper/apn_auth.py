#!/usr/bin/env python3
# Copyright (c) 2026 shunnag
"""WPA3 fork: APN authentication for AGNOS >= 20.7, where stock /usr/comma/modem.py drives the modem.

Runs as comma from the runtime unit wpa3-apn-auth.service, once at boot and once per change of
/data/apn_auth/settings.json. It keeps the modem's CID 1 authentication profile equal to the stored settings:
it reads the profile, writes it only when it differs, and reads it back. When its own write changed the profile
and the data call is still down 30 s later, it restarts the modem once with AT+CFUN=1,1, within a budget.

It talks to /dev/modem_at0 only while holding stock's lock /dev/shm/modem.lock, which it never creates. It never
logs, prints or stores a user name or password: they exist only in the store, in this process and in the bytes
written to the tty. The comma SIM, an unknown modem, a missing store and an empty auth setting get no AT command.

comma four (EG916): the profile is AT+CGAUTH for CID 1; AT+CGAUTH=1,0,"","" clears it.
comma 3X (EG25-G): UNVERIFIED. The EG25 has no AT+CGAUTH, so the helper uses AT+QICSGP for CID 1 with exactly the
APN and context type 1 (IPv4) that stock already wrote, and only when the modem reads them back unchanged.
"""
import csv
import errno
import fcntl
import hashlib
import json
import os
import select
import sys
import termios
import time

STORE = "/data/apn_auth/settings.json"
STATE = "/dev/shm/modem"
LOCK = "/dev/shm/modem.lock"
PORT = "/dev/modem_at0"
GSM_APN = "/data/params/d/GsmApn"
STATUS = "/dev/shm/wpa3_apn_auth"
RUN = "/dev/shm/wpa3_apn_auth_run"
OWN_LOCK = "/dev/shm/wpa3_apn_auth.lock"
FIRST = "/data/wpa3_apn_helper/first.json"
VERSION = "/VERSION"
BOOT_ID = "/proc/sys/kernel/random/boot_id"
COMMA_SIM_PREFIX = "8985235"

RUN_LIMIT = 540.0       # the whole run; the unit's TimeoutStartSec=600 is the backstop
MODEM_WAIT = 180.0      # for stock to publish CONNECTED
LOCK_WAIT = 60.0        # for stock's AT lock; then "busy"
DATA_WAIT = 30.0        # for the data call after the helper's own write, before the one restart (owner decision)
BACK_WAIT = 180.0       # for the modem to come back after a restart
DEBOUNCE = 20.0         # the store must be unchanged this long: one UI edit saves its fields one by one
STATE_POLL = 2.0
LOCK_POLL = 0.5
LINE_WAIT = 5.0         # per reply line
DRAIN_QUIET = 2.0       # after a timeout, read and drop until this much silence...
DRAIN_MAX = 10.0        # ...or this long in total, so a late reply never reaches stock's next read
OK_WAIT = 5.0           # for the OK of AT+CFUN=1,1, which may never come
VANISH_WAIT = 10.0      # for the port to go after AT+CFUN=1,1, holding the lock
VANISH_POLL = 0.1
RESET_SPACING = 600.0
RESETS_PER_BOOT = 2
PORT_RESTARTS = 2
SIM_RESTARTS = 2
# Exit status when the store changed after the run's last check of it: the unit restarts the helper only for this
# status (RestartForceExitStatus=75), because the .path unit does not fire for changes made while the run is active.
RERUN_EXIT = 75

MODES = {0: "none", 1: "pap", 2: "chap"}
now = time.monotonic    # CLOCK_MONOTONIC, the clock of stock's seconds_since_boot
pause = time.sleep


class Done(Exception):
  """The run ends with this status."""
  def __init__(self, status, detail=None):
    super().__init__(status)
    self.status, self.detail = status, detail


class Changed(Exception):
  """The store changed while waiting: start over with the new settings."""


class PortChanged(Exception):
  """The modem left CONNECTED or its AT port link changed: it re-enumerated."""


class SimChanged(Exception):
  """The SIM is not the one the run checked: start over, so the comma-SIM and modem gates run again."""


class Rejected(Exception):
  """ERROR or +CME ERROR."""


def say(message):
  # Fixed messages only: never a store value, an AT argument or a reply line.
  print("wpa3-apn-auth: " + message, flush=True)


def store_gen():
  try:
    st = os.stat(STORE)
  except FileNotFoundError:
    return None
  return hashlib.sha256(f"{st.st_ino}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()[:16]


def read_store():
  # Read-only equivalent of the UI's apn_auth_store.read(); the UI owns writes.
  try:
    with open(STORE, encoding="utf-8") as f:
      settings = json.load(f)
    values = tuple(settings.get(key, "") for key in ("auth", "user", "password"))
  except (OSError, ValueError, AttributeError, TypeError):
    return None
  return values if all(isinstance(value, str) for value in values) else None


def valid_text(value, limit=64):
  return len(value) <= limit and all(0x21 <= ord(c) <= 0x7e and c not in '"\\,' for c in value)


def resolve(values):
  """(protocol, user, password), or a status that sends no AT command."""
  if values is None:
    return "invalid"
  auth, user, password = values
  if not auth:
    return "unmanaged"
  if auth == "none":
    return 0, "", ""
  if auth not in ("pap", "chap") or not valid_text(user) or not valid_text(password):
    return "invalid"
  if not user or not password:
    return "incomplete"
  return (1 if auth == "pap" else 2), user, password


def modem_state():
  try:
    with open(STATE, encoding="utf-8") as f:
      state = json.load(f)
  except (OSError, ValueError):
    return {}
  return state if isinstance(state, dict) else {}


def ready(state):
  return (state.get("state") == "CONNECTED" and isinstance(state.get("modem_version"), str) and bool(state["modem_version"])
          and isinstance(state.get("iccid"), str) and bool(state["iccid"]))


def link_id():
  try:
    st = os.lstat(PORT)
    return st.st_ino, st.st_ctime_ns, os.readlink(PORT)
  except OSError:
    return None


def modem_kind(version):
  if version.startswith("EG916"):
    return "eg916"
  if version.startswith("EG25"):
    return "eg25"
  return None


def read_small(path, limit=256):
  try:
    with open(path, "rb") as f:
      return f.read(limit).decode("utf-8", "replace").strip()
  except FileNotFoundError:
    return None


def agnos_version():
  value = read_small(VERSION, 64) or ""
  return value if value and all(c.isdigit() or c == "." for c in value) else "unknown"


def write_file(path, text, mode):
  # Atomic, never through a symlink another user planted in /dev/shm.
  temporary = path + ".tmp"
  try:
    os.unlink(temporary)
  except FileNotFoundError:
    pass
  fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
  try:
    os.fchmod(fd, mode)
    data = text.encode()
    while data:
      data = data[os.write(fd, data):]
  finally:
    os.close(fd)
  os.replace(temporary, path)


def read_json(path):
  try:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
  except OSError:
    return None
  try:
    with os.fdopen(fd, encoding="utf-8") as f:
      return json.load(f)
  except (OSError, ValueError):
    return None


def own_sha():
  try:
    with open(os.path.abspath(__file__), "rb") as f:
      return hashlib.sha256(f.read()).hexdigest()[:9]
  except OSError:
    return ""


def parse_fields(line):
  try:
    return next(csv.reader([line.split(":", 1)[1].strip()], skipinitialspace=True, strict=True))
  except (IndexError, StopIteration, csv.Error):
    return None


class Session:
  """One hold of stock's AT lock with the AT port open: never the port without the lock."""

  def __init__(self, helper, link):
    self.helper, self.link = helper, link
    self.lock = self.fd = None
    self.buf = b""

  def __enter__(self):
    self.lock = self.helper.take_lock()
    try:
      self.recheck()
      try:
        self.fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
      except (FileNotFoundError, OSError) as e:
        if isinstance(e, FileNotFoundError) or e.errno in (errno.ENXIO, errno.ENODEV, errno.EIO):
          raise PortChanged() from None
        raise
      attrs = termios.tcgetattr(self.fd)
      attrs[0] = attrs[1] = attrs[3] = 0
      attrs[2] = termios.CLOCAL | termios.CREAD | termios.CS8
      attrs[4] = attrs[5] = termios.B9600
      attrs[6][termios.VMIN] = attrs[6][termios.VTIME] = 0
      termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
      termios.tcflush(self.fd, termios.TCIFLUSH)
    except BaseException:
      self.close()
      raise
    return self

  def __exit__(self, *_):
    self.close()

  def close(self):
    self.close_port()
    if self.lock is not None:
      try:
        fcntl.flock(self.lock, fcntl.LOCK_UN)
      finally:
        os.close(self.lock)
        self.lock = None

  def close_port(self):
    if self.fd is not None:
      os.close(self.fd)
      self.fd = None

  def recheck(self):
    state = modem_state()
    if not ready(state) or link_id() != self.link:
      raise PortChanged()
    if state["iccid"] != self.helper.iccid:
      raise SimChanged()

  def sim_check(self):
    """Right before a write or a reset, under the lock: the SIM the modem has now, read by the helper itself.

    Stock's state file can lag a SIM change (an eSIM profile switch, or a re-init while the lock was held)."""
    try:
      lines = self.cmd("AT+QCCID", "+QCCID:")
    except Rejected:
      raise Done("error", "iccid") from None
    iccid = lines[0].split(":", 1)[1].strip().rstrip("F") if lines else ""
    if not iccid:
      raise Done("error", "iccid")
    if iccid.startswith(COMMA_SIM_PREFIX):
      say("comma SIM: nothing sent")
      raise Done("comma-sim")
    if iccid != self.helper.iccid:
      raise SimChanged()

  def hello(self):
    try:
      self.cmd("AT")
    except Rejected:
      raise Done("error", "at-rejected") from None

  def send(self, command):
    data, end = (command + "\r").encode(), time.monotonic() + LINE_WAIT
    while data:
      if not select.select([], [self.fd], [], max(0.0, end - time.monotonic()))[1]:
        self.drain()
        raise Done("error", "at-timeout")
      try:
        data = data[os.write(self.fd, data):]
      except BlockingIOError:
        continue

  def line(self, timeout):
    end = time.monotonic() + timeout
    while b"\n" not in self.buf:
      left = end - time.monotonic()
      if left <= 0 or not select.select([self.fd], [], [], left)[0]:
        return None
      try:
        chunk = os.read(self.fd, 256)
      except BlockingIOError:
        continue
      except OSError as e:
        if e.errno == errno.EIO:
          return None
        raise
      if not chunk:
        return None
      self.buf = (self.buf + chunk)[-4096:]
    raw, self.buf = self.buf.split(b"\n", 1)
    return raw.decode("utf-8", "replace").strip()

  def drain(self):
    # Keep the lock: a late reply must not reach stock's next read, which logs its first line.
    start = last = time.monotonic()
    while time.monotonic() - last < DRAIN_QUIET and time.monotonic() - start < DRAIN_MAX:
      try:
        if select.select([self.fd], [], [], 0.1)[0]:
          if not os.read(self.fd, 256):
            break
          last = time.monotonic()
      except BlockingIOError:
        continue
      except OSError:
        break
    self.buf = b""

  def cmd(self, command, prefix=None):
    """The reply lines that start with prefix. Other lines (URCs) are dropped."""
    self.send(command)
    lines = []
    while True:
      line = self.line(LINE_WAIT)
      if line is None:
        self.drain()
        raise Done("error", "at-timeout")
      if not line:
        continue
      if line == command:
        # Echo is on: stock has not finished its init. Stop before any credential is sent.
        self.drain()
        raise Done("error", "echo")
      if line == "OK":
        return lines
      if line == "ERROR" or line.startswith("+CME ERROR"):
        raise Rejected()
      if prefix and line.startswith(prefix):
        lines.append(line)

  def call_up(self):
    """Stock's rule: a "," in +QNETDEVSTATUS means a data call. None when unknown."""
    try:
      lines = self.cmd("AT+QNETDEVSTATUS?", "+QNETDEVSTATUS:")
    except Rejected:
      return None
    return ("," in lines[0].split(":", 1)[1]) if lines else None

  def profile(self, kind):
    """(protocol, user, password or None when hidden, apn or None, context type or None)."""
    try:
      if kind == "eg916":
        lines = self.cmd("AT+CGAUTH?", "+CGAUTH:")
      else:
        lines = self.cmd("AT+QICSGP=1", "+QICSGP:")
    except Rejected:
      raise Done("error", "readback") from None
    for line in lines:
      fields = parse_fields(line)
      try:
        if kind == "eg916" and fields and fields[0].strip() == "1":
          protocol, user, password, apn, context = int(fields[1]), fields[2] if len(fields) > 2 else "", \
            fields[3] if len(fields) > 3 else None, None, None
        elif kind == "eg25" and fields and len(fields) >= 5:
          context, apn, user, password, protocol = int(fields[0]), fields[1], fields[2], fields[3], int(fields[4])
        else:
          continue
      except (ValueError, IndexError):
        raise Done("error", "readback") from None
      if protocol != 0 and not password:
        password = None  # firmware that does not show it
      return protocol, user, password, apn, context
    raise Done("error", "readback")

  def write(self, kind, want, apn):
    protocol, user, password = want
    if kind == "eg916":
      command = 'AT+CGAUTH=1,0,"",""' if protocol == 0 else f'AT+CGAUTH=1,{protocol},"{user}","{password}"'
    elif protocol == 0:
      command = f'AT+QICSGP=1,1,"{apn}","","",0'
    else:
      command = f'AT+QICSGP=1,1,"{apn}","{user}","{password}",{protocol}'
    try:
      self.cmd(command)
    except Rejected:
      raise Done("error", "at-rejected") from None

  def reset(self):
    self.send("AT+CFUN=1,1")
    end = time.monotonic() + OK_WAIT
    while (left := end - time.monotonic()) > 0:
      if self.line(left) in (None, "OK"):
        break
    # A tty left open makes the ttyUSB numbers move when the modem comes back.
    self.close_port()
    end = now() + VANISH_WAIT
    while os.path.exists(PORT):
      if now() >= end:
        raise Done("error", "reset-failed")
      pause(VANISH_POLL)


class Helper:
  def __init__(self, check=False):
    self.check = check
    self.deadline = now() + RUN_LIMIT
    self.sha = own_sha()
    self.gen = self.mode = self.kind = self.readback = self.data = self.first = self.iccid = None
    self.first_new = False
    self.run = None
    self.sim_restarts = 0
    self.rerun = False

  # --- files -------------------------------------------------------------------------------------------------------

  def status(self, status, detail=None, running=False):
    body = {"v": 1, "helper": self.sha, "gen": self.gen, "mode": self.mode, "modem": self.kind,
            "status": status, "detail": detail, "readback": self.readback, "data": self.data,
            "resets_boot": self.run["resets"] if self.run else 0, "first": self.first,
            "at": round(now(), 1), "deadline": round(self.deadline, 1), "running": running}
    if self.check:
      if not running:
        print(json.dumps(body, sort_keys=True), flush=True)
      return
    write_file(STATUS, json.dumps(body, sort_keys=True) + "\n", 0o644)

  def working(self, detail):
    self.status("working", detail, running=True)

  def load_run(self):
    """The run record of this boot. The first run of a boot creates it, whatever its outcome, and records the store
    generation it found: the settings that existed at boot, the only ones the hidden-password rule trusts."""
    boot = read_small(BOOT_ID, 64) or ""
    run = read_json(RUN)
    if (not isinstance(run, dict) or run.get("boot_id") != boot or not isinstance(run.get("gens"), dict)
        or type(run.get("resets")) is not int or not isinstance(run.get("last_reset"), (int, float, type(None)))):
      run = {"boot_id": boot, "boot_gen": self.gen, "gens": {}, "resets": 0, "last_reset": None}
      self.run = run
      self.save_run()
    self.run = run

  def save_run(self):
    if not self.check:
      write_file(RUN, json.dumps(self.run, sort_keys=True) + "\n", 0o600)

  def entry(self):
    entry = self.run["gens"].setdefault(self.gen, {})
    for key in ("written", "settled", "reset"):
      entry[key] = entry.get(key) is True
    return entry

  def load_first(self):
    first = read_json(FIRST)
    version = agnos_version()
    if isinstance(first, dict) and first.get("agnos") == version:
      self.first = {key: str(first.get(key, "")) for key in ("agnos", "found", "outcome")}
    return version

  def record_first(self, found):
    version = self.load_first()
    if self.check or self.first is not None:
      return
    self.first, self.first_new = {"agnos": version, "found": found, "outcome": "pending"}, True
    self.save_first()

  def save_first(self):
    try:
      os.makedirs(os.path.dirname(FIRST), mode=0o700, exist_ok=True)
      write_file(FIRST, json.dumps(self.first, sort_keys=True) + "\n", 0o600)
    except OSError:
      say("cannot record the first check")

  def finish(self, status, detail=None):
    if self.first_new:
      self.first["outcome"] = status + ("/" + detail if detail else "")
      self.save_first()
      self.first_new = False
    self.status(status, detail)

  # --- waits -------------------------------------------------------------------------------------------------------

  def take_lock(self):
    end = min(now() + LOCK_WAIT, self.deadline)
    fd, seen = None, False
    try:
      while True:
        if fd is None:
          try:
            fd = os.open(LOCK, os.O_RDONLY | os.O_NOFOLLOW)  # never created here: stock creates it 0666
          except FileNotFoundError:
            fd = None
        if fd is not None:
          seen = True
          try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result, fd = fd, None
            return result
          except BlockingIOError:
            pass
        if now() >= end:
          raise Done("busy" if seen else "modem-not-found")
        self.working("lock")
        pause(LOCK_POLL)
    finally:
      if fd is not None:
        os.close(fd)

  def wait_ready(self, debounce=0.0, old=None):
    """Stock CONNECTED with an AT port link that resolves (and is not old, the link before a restart)."""
    start = now()
    end = min(start + MODEM_WAIT, self.deadline)
    while True:
      if store_gen() != self.gen:
        raise Changed()
      state, link = modem_state(), link_id()
      if (ready(state) and link is not None and link != old and os.path.exists(PORT)
          and now() - start >= debounce):
        return state, link
      if now() >= end:
        raise Done("modem-not-found")
      self.working("debounce" if now() - start < debounce else "modem")
      pause(1.0)

  def wait_data(self, link):
    """"up", "reinit" (stock or LPA restarted the modem) or "down" after DATA_WAIT."""
    end = min(now() + DATA_WAIT, self.deadline)
    while True:
      state = modem_state()
      if state.get("state") != "CONNECTED" or link_id() != link:
        return "reinit"
      if state.get("connected") is True:
        self.data = True
        return "up"
      if now() >= end:
        return "down"
      self.working("data-wait")
      pause(STATE_POLL)

  # --- the run -----------------------------------------------------------------------------------------------------

  def main(self):
    while True:
      self.gen, self.readback, self.data = store_gen(), None, None
      self.load_run()
      if self.gen is None:
        say("no settings: nothing to do")
        self.finish("unmanaged")
      else:
        try:
          self.once()
        except Changed:
          if now() < self.deadline:
            say("settings changed, starting over")
            continue
          self.finish("error", "deadline")
        except SimChanged:
          self.sim_restarts += 1
          if self.sim_restarts <= SIM_RESTARTS and now() < self.deadline:
            say("SIM changed, starting over")
            continue
          self.finish("error", "sim-changed")
        except Done as done:
          self.finish(done.status, done.detail)
      if self.check or store_gen() == self.gen:
        return
      if now() >= self.deadline:
        # The store changed after the last check: exit RERUN_EXIT so that the unit starts a new run.
        say("settings changed at the end of the run: asking for another run")
        self.rerun = True
        return
      say("settings changed during the run, checking again")

  def gate(self, state):
    """No AT command for an unknown modem or the comma SIM; remembers the SIM this run checked."""
    self.kind = modem_kind(state["modem_version"])
    if self.kind is None:
      say("not supported on this modem: nothing sent")
      raise Done("unsupported", "unknown-modem")
    if state["iccid"].startswith(COMMA_SIM_PREFIX):
      say("comma SIM: nothing sent")
      raise Done("comma-sim")
    self.iccid = state["iccid"]

  def once(self):
    values = read_store()
    want = resolve(values)
    self.mode = None if isinstance(want, str) else MODES[want[0]]
    if isinstance(want, str):
      say({"unmanaged": "auth not set: nothing to do", "invalid": "settings invalid: nothing sent",
           "incomplete": "user name or password empty: nothing sent"}[want])
      raise Done(want)
    self.load_first()
    state, link = self.wait_ready(0.0 if self.check else DEBOUNCE)
    self.gate(state)
    entry = self.entry()
    if entry.get("blocked") in ("mismatch", "lost-after-reset") and not self.check:
      say("this setting already failed this boot: nothing sent")
      raise Done(entry["blocked"])
    try:
      self.apply(want, entry, link)
    except Done:
      if entry["written"] and not self.check:
        entry["settled"] = True
        self.save_run()
      raise

  def apply(self, want, entry, link):
    restarts = 0
    while True:
      try:
        outcome, call = self.transaction_a(want, entry, link)
        break
      except PortChanged:
        restarts += 1
        if restarts > PORT_RESTARTS:
          raise Done("error", "port-changed") from None
        say("modem port changed, starting over")
        state, link = self.wait_ready(old=link)
        self.gate(state)  # a re-enumerated modem may hold another SIM: the fresh state is checked again
    if outcome == "present":
      say("profile matches")
      raise Done("applied", "present")
    if outcome == "cleanup":
      say("cleared leftover profile strings, readback ok")
      raise Done("applied", "written")
    self.activate(want, entry, link, call)

  def transaction_a(self, want, entry, link):
    protocol, user, password = want
    self.working("lock")
    with Session(self, link) as at:
      at.hello()
      apn = None
      if self.kind == "eg25":
        apn = read_small(GSM_APN, 128)
        apn = "" if apn is None else apn
        if apn and not valid_text(apn, 100):
          raise Done("error", "apn")
      cur = at.profile(self.kind)
      if self.kind == "eg25" and (cur[4] != 1 or cur[3] != apn):
        # Not what stock wrote for CID 1 (it is re-initialising, or the APN changed): leave the modem alone.
        raise Done("error", "apn-mismatch")
      self.readback = self.compare(cur, want)
      effective = cur[0] != protocol or (protocol != 0 and (cur[1] != user or (cur[2] is not None and cur[2] != password)))
      cleanup = protocol == 0 and cur[0] == 0 and bool(cur[1] or cur[2])
      if (not effective and protocol != 0 and cur[2] is None and self.gen != self.run["boot_gen"]
          and not entry["written"]):
        effective = True  # hidden password: write once for a setting changed during this boot
      differs = effective or cleanup
      if self.check:
        raise Done("check", "differs" if differs else "match")
      self.record_first("differs" if differs else "present")
      if not differs:
        if entry["written"] and not entry["settled"]:
          say("resuming an interrupted run")
          self.data = at.call_up()
          return "resume", self.data
        return "present", None
      at.recheck()
      at.sim_check()
      self.working("write")
      entry["written"], entry["settled"] = True, False
      self.save_run()
      at.write(self.kind, want, apn)
      back = at.profile(self.kind)
      self.readback = self.compare(back, want)
      if not self.matches(back, want, apn):
        entry["blocked"] = "mismatch"
        say("readback differs after the write")
        raise Done("mismatch")
      say("wrote profile, readback ok")
      if not effective:
        return "cleanup", None
      self.data = at.call_up()
      return "written", self.data

  @staticmethod
  def compare(cur, want):
    protocol, user, password = want
    return {"protocol": cur[0] == protocol, "user": cur[1] == user,
            "password": None if cur[2] is None and protocol != 0 else (cur[2] or "") == password}

  def matches(self, cur, want, apn):
    readback = self.compare(cur, want)
    if self.kind == "eg25" and (cur[4] != 1 or cur[3] != apn):
      return False
    return readback["protocol"] and readback["user"] and readback["password"] is not False

  def activate(self, want, entry, link, call):
    if call is not False:
      say("saved in the modem; the data call is up or unknown, so it applies at the next restart")
      raise Done("pending", "call-up")
    outcome = self.wait_data(link)
    if outcome == "up":
      say("data came up after the write")
      raise Done("applied", "written")
    if outcome == "reinit":
      say("the modem restarted by itself after the write")
      self.after_restart(want, "stock-reinit", link)
    run = self.run
    if (entry["reset"] or run["resets"] >= RESETS_PER_BOOT
        or (run["last_reset"] is not None and now() - run["last_reset"] < RESET_SPACING)):
      say("restart budget spent: reboot to apply")
      raise Done("pending", "budget")
    self.working("reset")
    try:
      with Session(self, link) as at:
        if modem_state().get("doorbell") is True:
          say("doorbell open: no restart")
          raise Done("pending", "doorbell")
        at.hello()
        self.data = at.call_up()
        if self.data is True:
          say("data came up after the write")
          raise Done("applied", "written")
        if self.data is None:
          say("data call state unknown: no restart")
          raise Done("pending", "restart")
        at.recheck()
        at.sim_check()
        entry["reset"] = True
        run["resets"] += 1
        run["last_reset"] = now()
        self.save_run()
        say("data down 30 s after the write: restarting the modem once")
        at.reset()
    except PortChanged:
      say("the modem restarted by itself after the write")
      self.after_restart(want, "stock-reinit", link)
    self.after_restart(want, "reset", link)

  def after_restart(self, want, detail, old):
    """Transaction C, once stock is CONNECTED again on a new port link (a dangling old link still lstat()s)."""
    self.working("reconnect")
    end = min(now() + BACK_WAIT, self.deadline)
    while True:
      state, link = modem_state(), link_id()
      if ready(state) and link is not None and link != old and os.path.exists(PORT):
        break
      if now() >= end:
        say("modem not back after the restart")
        raise Done("modem-not-found")
      pause(1.0)
    entry = self.entry()
    try:
      with Session(self, link) as at:
        at.hello()
        apn = None
        if self.kind == "eg25":
          apn = read_small(GSM_APN, 128) or ""
        cur = at.profile(self.kind)
        self.readback = self.compare(cur, want)
        self.data = at.call_up()
    except PortChanged:
      raise Done("modem-not-found") from None
    if not self.matches(cur, want, apn):
      entry["blocked"] = "lost-after-reset"
      say("the modem lost the profile in the restart")
      raise Done("lost-after-reset")
    say("profile kept across the restart")
    raise Done("applied", detail)


def take_own_lock():
  fd = os.open(OWN_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
  try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
  except BlockingIOError:
    os.close(fd)
    return None
  return fd


def main(argv=None):
  argv = sys.argv[1:] if argv is None else argv
  if argv not in ([], ["--check"]):
    say("usage: apn_auth.py [--check]")
    return 2
  if os.geteuid() == 0:
    # Root-owned files in /dev/shm would break the unit until the next reboot.
    say("refusing to run as root")
    return 1
  check = argv == ["--check"]
  own = None
  if not check:
    own = take_own_lock()
    if own is None:
      say("another run is active")
      return 0
  helper = Helper(check)
  try:
    helper.main()
    if helper.rerun:
      return RERUN_EXIT
  except Exception as e:  # noqa: BLE001 - the type only, never its text
    say("stopped on " + type(e).__name__)
    try:
      helper.finish("error", type(e).__name__)
    except Exception:  # noqa: BLE001
      pass
    return 1
  finally:
    if own is not None:
      os.close(own)
  return 0


if __name__ == "__main__":
  sys.exit(main())
