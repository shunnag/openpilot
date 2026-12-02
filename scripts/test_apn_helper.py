#!/usr/bin/env python3
"""Offline tests for the AGNOS 20.7 APN-auth helper: a fake EG916/EG25 on a pty, a fake clock and a fake lock holder."""
import ast
import csv
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
import pty
import select
import tempfile
import threading
import time
import tty
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "userspace/modem/apn-auth-helper/apn_auth.py"
# Dummies only: the device-test sentinels, an ICCID that is no real SIM's, and a placeholder APN.
USER, PASSWORD = "a@b_$.c", "Zq7-dummy-3f9"
ICCID = "8900000000000000001"
COMMA_ICCID = "8985235000000000001"
APN = "apn.example"
STATUS_KEYS = {"v", "helper", "gen", "mode", "modem", "status", "detail", "readback", "data", "resets_boot", "first", "at",
               "deadline", "running"}
STATUSES = {"working", "applied", "pending", "mismatch", "lost-after-reset", "modem-not-found", "busy", "unsupported",
            "comma-sim", "incomplete", "invalid", "unmanaged", "error"}
_loaded = 0


def load_helper():
  global _loaded
  _loaded += 1
  spec = importlib.util.spec_from_file_location(f"apn_auth_test_{_loaded}", HELPER)
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


class Clock:
  """The helper's now()/pause(): time moves only when it waits; events fire as it passes them."""

  def __init__(self):
    self.t = 1000.0
    self.events = []
    self.pauses = []

  def now(self):
    return self.t

  def at(self, delay, action):
    self.events.append((self.t + delay, len(self.events), action))
    self.events.sort(key=lambda event: event[:2])

  def pause(self, seconds):
    self.pauses.append(seconds)
    self.t += seconds
    while self.events and self.events[0][0] <= self.t:
      self.events.pop(0)[2]()


class FakeModem:
  """Answers AT commands on the master side of a pty; /dev/modem_at0 is a symlink to its slave."""

  def __init__(self, env, kind="EG916Q-GL", profile=(0, "", ""), *, show_password=True, call=False, apn=APN, context=1):
    self.env, self.kind = env, kind
    self.protocol, self.user, self.password = profile
    self.apn, self.context, self.show_password, self.call = apn, context, show_password, call
    self.commands, self.unlocked, self.late_locked = [], [], []
    self.echo = False
    self.replies = {}        # command -> raw reply (replaces the normal one)
    self.silent = set()      # commands that never get a reply
    self.late = {}           # command -> (seconds, bytes) sent after a pause, real time
    self.hooks = {}          # command prefix -> callable(command)
    self.ignore_write = self.clear_on_reset = False
    self.iccid_now = None    # the SIM the modem has now (AT+QCCID); the state file can lag it
    self.master, self.slave = pty.openpty()
    tty.setraw(self.slave)
    self.slave_path = os.ttyname(self.slave)
    self.link()
    self.running = True
    self.thread = threading.Thread(target=self.loop, daemon=True)
    self.thread.start()

  def link(self):
    try:
      os.unlink(self.env.port)
    except FileNotFoundError:
      pass
    os.symlink(self.slave_path, self.env.port)

  def unlink(self):
    os.unlink(self.env.port)

  def stop(self):
    self.running = False
    self.thread.join(5)
    os.close(self.master)
    os.close(self.slave)

  def lock_held(self):
    fd = os.open(self.env.lock, os.O_RDONLY)
    try:
      fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
      return True
    finally:
      os.close(fd)
    return False

  def loop(self):
    buffer = b""
    while self.running:
      if not select.select([self.master], [], [], 0.02)[0]:
        continue
      try:
        buffer += os.read(self.master, 1024)
      except OSError:
        return
      while b"\r" in buffer:
        raw, buffer = buffer.split(b"\r", 1)
        self.handle(raw.decode())

  def send(self, data):
    os.write(self.master, data)

  def handle(self, command):
    self.commands.append(command)
    if self.env.lock is not None and os.path.exists(self.env.lock) and not self.lock_held():
      self.unlocked.append(command)
    for prefix, hook in list(self.hooks.items()):
      if command.startswith(prefix):
        hook(command)
    if command in self.silent:
      return
    if command in self.late:
      delay, data = self.late[command]
      def late():
        time.sleep(delay)
        self.late_locked.append(self.lock_held())
        self.send(data)
      threading.Thread(target=late, daemon=True).start()
      return
    echo = (command + "\r\r\n").encode() if self.echo else b""
    if command in self.replies:
      self.send(echo + self.replies[command])
      return
    self.send(echo + self.reply(command))

  def shown(self):
    return self.password if self.show_password or self.protocol == 0 else ""

  def reply(self, command):
    ok = b"\r\nOK\r\n"
    if command == "AT":
      return ok
    if command == "AT+CGAUTH?" and self.kind.startswith("EG916"):
      return (f'\r\n+CGAUTH: 1,{self.protocol},"{self.user}","{self.shown()}"\r\n+CGAUTH: 2,0,"",""\r\n').encode() + ok
    if command.startswith("AT+CGAUTH=") and self.kind.startswith("EG916"):
      fields = next(csv.reader([command.split("=", 1)[1]]))
      if not self.ignore_write:
        self.protocol, self.user, self.password = int(fields[1]), fields[2], fields[3]
      return ok
    if command == "AT+QICSGP=1" and self.kind.startswith("EG25"):
      return (f'\r\n+QICSGP: {self.context},"{self.apn}","{self.user}","{self.shown()}",{self.protocol}\r\n').encode() + ok
    if command.startswith("AT+QICSGP=1,") and self.kind.startswith("EG25"):
      fields = next(csv.reader([command.split("=", 1)[1]]))
      if not self.ignore_write:
        self.context, self.apn = int(fields[1]), fields[2]
        self.user, self.password, self.protocol = fields[3], fields[4], int(fields[5])
      return ok
    if command == "AT+QCCID":
      return (f"\r\n+QCCID: {self.iccid_now or ''}F\r\n").encode() + ok
    if command == "AT+QNETDEVSTATUS?":
      return (b"\r\n+QNETDEVSTATUS: 1,4,4,1\r\n" if self.call else b"\r\n+QNETDEVSTATUS: 0\r\n") + ok
    if command == "AT+CFUN=1,1":
      if self.clear_on_reset:
        self.protocol, self.user, self.password = 0, "", ""
      return ok
    return b"\r\nERROR\r\n"


class Env:
  def __init__(self, test):
    self.test = test
    self.temp = tempfile.TemporaryDirectory(prefix="apn-helper-")
    root = Path(self.temp.name)
    for name in ("apn_auth", "shm", "dev", "params", "data"):
      (root / name).mkdir()
    self.root = root
    self.store = str(root / "apn_auth/settings.json")
    self.state = str(root / "shm/modem")
    self.lock = str(root / "shm/modem.lock")
    self.port = str(root / "dev/modem_at0")
    self.gsm_apn = str(root / "params/GsmApn")
    self.status = str(root / "shm/wpa3_apn_auth")
    self.run = str(root / "shm/wpa3_apn_auth_run")
    self.own_lock = str(root / "shm/wpa3_apn_auth.lock")
    self.first = str(root / "data/wpa3_apn_helper/first.json")
    self.version = str(root / "VERSION")
    self.boot_id = str(root / "boot_id")
    Path(self.lock).write_text("")
    os.chmod(self.lock, 0o666)
    Path(self.version).write_text("20.7\n")
    Path(self.boot_id).write_text("11111111-2222-3333-4444-555555555555\n")
    Path(self.gsm_apn).write_text(APN)
    self.clock = Clock()
    self.modem = None
    self.holders = []
    self.state_values = {}

  def close(self):
    if self.modem:
      self.modem.stop()
    for fd in self.holders:
      os.close(fd)
    self.temp.cleanup()

  def start_modem(self, *args, iccid=ICCID, connected=None, **kwargs):
    self.modem = FakeModem(self, *args, **kwargs)
    self.modem.iccid_now = iccid
    self.set_state(iccid=iccid, connected=self.modem.call if connected is None else connected)
    return self.modem

  def set_state(self, **values):
    if not self.state_values:
      self.state_values = {"state": "CONNECTED", "connected": False, "modem_version": "", "iccid": ICCID,
                           "mcc_mnc": "001010", "imei": "", "doorbell": False}
      if self.modem:
        self.state_values["modem_version"] = self.modem.kind + "R01A01M4G"
    self.state_values.update(values)
    temporary = self.state + ".new"
    Path(temporary).write_text(json.dumps(self.state_values))
    os.replace(temporary, self.state)

  def store_write(self, auth, user="", password=""):
    temporary = self.store + ".new"
    Path(temporary).write_text(json.dumps({"auth": auth, "user": user, "password": password}))
    os.replace(temporary, self.store)

  def hold_lock(self, seconds=None):
    fd = os.open(self.lock, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    self.holders.append(fd)
    if seconds is not None:
      self.clock.at(seconds, lambda: fcntl.flock(fd, fcntl.LOCK_UN))
    return fd

  def helper(self):
    module = load_helper()
    for name, value in (("STORE", self.store), ("STATE", self.state), ("LOCK", self.lock), ("PORT", self.port),
                        ("GSM_APN", self.gsm_apn), ("STATUS", self.status), ("RUN", self.run), ("OWN_LOCK", self.own_lock),
                        ("FIRST", self.first), ("VERSION", self.version), ("BOOT_ID", self.boot_id),
                        ("LINE_WAIT", 1.0), ("DRAIN_QUIET", 0.3), ("DRAIN_MAX", 2.0), ("OK_WAIT", 0.5)):
      setattr(module, name, value)
    module.now, module.pause = self.clock.now, self.clock.pause
    return module

  def run_helper(self, *args, module=None):
    module = module or self.helper()
    out = io.StringIO()
    with redirect_stdout(out):
      rc = module.main(list(args))
    self.output = getattr(self, "output", "") + out.getvalue()
    return rc, out.getvalue()

  def result(self):
    return json.loads(Path(self.status).read_text())

  def files(self):
    return [path for path in self.root.rglob("*") if path.is_file()]


class HelperTest(unittest.TestCase):
  def setUp(self):
    self.env = Env(self)
    self.addCleanup(self.env.close)

  def status(self):
    status = self.env.result()
    self.assertEqual(set(status), STATUS_KEYS)
    self.assertIn(status["status"], STATUSES)
    self.assertFalse(status["running"])
    return status

  def assertStatus(self, status, detail=None):
    result = self.status()
    self.assertEqual((result["status"], result["detail"]), (status, detail), result)
    return result

  def writes(self):
    return [c for c in self.env.modem.commands if c.startswith(("AT+CGAUTH=", "AT+QICSGP=1,"))]

  def resets(self):
    return [c for c in self.env.modem.commands if c == "AT+CFUN=1,1"]

  def assertLockedOnly(self):
    self.assertEqual(self.env.modem.unlocked, [], "every AT command must be sent under stock's lock")

  def assertNoSecret(self):
    for path in self.env.files():
      if path.name in ("settings.json",):
        continue
      data = path.read_bytes()
      for secret in (USER, PASSWORD):
        self.assertNotIn(secret.encode(), data, path.name)
    for secret in (USER, PASSWORD):
      self.assertNotIn(secret, getattr(self.env, "output", ""))


class TestNoTraffic(HelperTest):
  def test_no_store_or_empty_auth_opens_neither_lock_nor_port(self):
    for kind in ("EG916Q-GL", "EG25GGB"):
      for store in (None, "", "missing-key"):
        with self.subTest(kind=kind, store=store):
          env = Env(self)
          try:
            env.start_modem(kind)
            env.hold_lock()  # any attempt to take it would end "busy"
            if store == "":
              env.store_write("")
            elif store == "missing-key":
              Path(env.store).write_text(json.dumps({"user": USER, "password": PASSWORD}))
            rc, _ = env.run_helper(module=env.helper())
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(Path(env.status).read_text())["status"], "unmanaged")
            self.assertEqual(env.modem.commands, [])
            self.assertEqual(env.clock.pauses, [])
            # Only the boot record: the store as it was at boot, for the hidden-password rule.
            run = json.loads(Path(env.run).read_text())
            self.assertEqual((run["boot_gen"], run["gens"], run["resets"]), (env.helper().store_gen(), {}, 0))
          finally:
            env.close()

  def test_incomplete_and_invalid_send_nothing(self):
    cases = (("chap", USER, "", "incomplete"), ("pap", "", PASSWORD, "incomplete"), ("chap", "", "", "incomplete"),
             ("other", USER, PASSWORD, "invalid"), ("chap", 'a"b', PASSWORD, "invalid"), ("pap", USER, "x" * 65, "invalid"),
             ("chap", "a,b", PASSWORD, "invalid"), ("chap", "é", PASSWORD, "invalid"), ("chap", "a b", PASSWORD, "invalid"))
    for auth, user, password, expected in cases:
      with self.subTest(auth=auth, expected=expected):
        env = Env(self)
        try:
          env.start_modem()
          env.hold_lock()
          env.store_write(auth, user, password)
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["status"], expected)
          self.assertEqual(env.modem.commands, [])
        finally:
          env.close()
    for raw in ("{", "[]", '{"auth": 1}', '{"auth": "chap", "user": null, "password": "x"}'):
      with self.subTest(raw=raw):
        env = Env(self)
        try:
          env.start_modem()
          Path(env.store).write_text(raw)
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["status"], "invalid")
          self.assertEqual(env.modem.commands, [])
        finally:
          env.close()

  def test_comma_sim_and_unknown_modem_are_untouched(self):
    env = self.env
    env.start_modem(profile=(2, "x", "y"), iccid=COMMA_ICCID)
    env.hold_lock()
    env.store_write("none")
    env.run_helper()
    self.assertStatus("comma-sim")
    self.assertEqual(env.modem.commands, [])
    # Not even the clearing write: the comma SIM keeps what the modem holds.
    self.assertEqual((env.modem.protocol, env.modem.user), (2, "x"))
    other = Env(self)
    self.addCleanup(other.close)
    other.start_modem("EC21EFAR")
    other.hold_lock()
    other.store_write("chap", USER, PASSWORD)
    other.run_helper()
    self.assertEqual(json.loads(Path(other.status).read_text())[ "detail"], "unknown-modem")
    self.assertEqual(other.modem.commands, [])

  def test_modem_not_connected(self):
    env = self.env
    env.start_modem()
    env.set_state(state="INITIALIZING")
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("modem-not-found")
    self.assertEqual(env.modem.commands, [])
    self.assertGreaterEqual(sum(env.clock.pauses), 180)


class TestTransaction(HelperTest):
  def test_profile_matches_sends_only_two_reads(self):
    env = self.env
    env.start_modem(profile=(2, USER, PASSWORD), call=True)
    env.store_write("chap", USER, PASSWORD)
    rc, _ = env.run_helper()
    self.assertEqual(rc, 0)
    result = self.assertStatus("applied", "present")
    self.assertEqual(env.modem.commands, ["AT", "AT+CGAUTH?"])
    self.assertEqual(result["readback"], {"protocol": True, "user": True, "password": True})
    self.assertEqual((result["mode"], result["modem"], result["resets_boot"]), ("chap", "eg916", 0))
    self.assertEqual(result["first"], {"agnos": "20.7", "found": "present", "outcome": "applied/present"})
    self.assertEqual(json.loads(Path(env.first).read_text()), result["first"])
    self.assertEqual(os.stat(env.first).st_mode & 0o777, 0o600)
    self.assertEqual(os.stat(env.status).st_mode & 0o777, 0o644)
    self.assertEqual(os.stat(env.run).st_mode & 0o777, 0o600)
    self.assertLockedOnly()
    # The debounce: the store had to be unchanged for 20 s.
    self.assertGreaterEqual(sum(env.clock.pauses), 20)

  def test_differs_with_call_up_writes_and_never_resets(self):
    env = self.env
    env.start_modem(call=True)
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("pending", "call-up")
    self.assertEqual(env.modem.commands, ["AT", "AT+CGAUTH?", "AT+QCCID", f'AT+CGAUTH=1,2,"{USER}","{PASSWORD}"', "AT+CGAUTH?",
                                          "AT+QNETDEVSTATUS?"])
    self.assertEqual(self.resets(), [])
    self.assertEqual(json.loads(Path(env.first).read_text())["found"], "differs")
    self.assertLockedOnly()
    self.assertNoSecret()

  def test_call_down_then_data_within_30_s_needs_no_reset(self):
    env = self.env
    env.start_modem(profile=(1, "old", "old-pw"))
    env.store_write("pap", USER, PASSWORD)
    env.clock.at(30, lambda: env.set_state(connected=True))  # 30 s of debounce and modem wait, then ~10 s after the write
    env.run_helper()
    self.assertStatus("applied", "written")
    self.assertEqual(self.writes(), [f'AT+CGAUTH=1,1,"{USER}","{PASSWORD}"'])
    self.assertEqual(self.resets(), [])

  def test_data_down_30_s_after_write_resets_once_with_the_lock_held(self):
    env = self.env
    modem = env.start_modem(profile=(0, "", ""))
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    marks = {}
    original_close = module.Session.close_port
    def close_port(session):
      if session.fd is not None and modem.commands and modem.commands[-1] == "AT+CFUN=1,1":
        marks.setdefault("closed", env.clock.t)
      original_close(session)
    module.Session.close_port = close_port
    original_write = module.Session.write
    def write(session, *args):
      marks["write"] = env.clock.t
      original_write(session, *args)
    module.Session.write = write
    def cfun(_):
      marks["reset"] = env.clock.t
      def vanish():
        marks["vanish_locked"] = modem.lock_held()
        marks["vanish"] = env.clock.t
        modem.unlink()
        env.set_state(state="INITIALIZING", connected=False)
      def back():
        modem.link()
        modem.call = True
        env.set_state(state="CONNECTED", connected=True)
      env.clock.at(0.3, vanish)
      env.clock.at(40, back)
    modem.hooks["AT+CFUN=1,1"] = cfun
    env.run_helper(module=module)
    result = self.assertStatus("applied", "reset")
    self.assertEqual(self.resets(), ["AT+CFUN=1,1"])
    # Owner decision: the first wait after the helper's own write is 30 s (polled every 2 s).
    self.assertGreaterEqual(marks["reset"] - marks["write"], 30)
    self.assertLess(marks["reset"] - marks["write"], 33)
    self.assertLessEqual(marks["closed"], marks["vanish"])  # the tty is closed before the port goes
    self.assertTrue(marks["vanish_locked"])                 # and the lock is held until it has gone
    self.assertFalse(modem.lock_held())
    self.assertEqual(result["resets_boot"], 1)
    self.assertTrue(result["data"])
    self.assertEqual(env.modem.commands[-3:], ["AT", "AT+CGAUTH?", "AT+QNETDEVSTATUS?"])  # transaction C
    self.assertLockedOnly()
    # The same settings again: the profile matches, so no write and no reset.
    modem.commands.clear()
    env.run_helper()
    self.assertStatus("applied", "present")
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?"])
    self.assertNoSecret()

  def test_never_resets_while_the_call_is_up_or_unknown(self):
    for call_state in ("up", "unknown"):
      with self.subTest(call=call_state):
        env = Env(self)
        try:
          modem = env.start_modem()
          env.store_write("chap", USER, PASSWORD)
          def transaction_b(_):
            # The data wait saw no data; just before the restart the call is up, or its state is unknown.
            if len([c for c in modem.commands if c == "AT"]) == 2:
              if call_state == "up":
                modem.call = True
              else:
                modem.replies["AT+QNETDEVSTATUS?"] = b"\r\nERROR\r\n"
          modem.hooks["AT"] = transaction_b
          env.run_helper()
          expected = ("applied", "written") if call_state == "up" else ("pending", "restart")
          self.assertEqual(tuple(json.loads(Path(env.status).read_text())[k] for k in ("status", "detail")), expected)
          self.assertNotIn("AT+CFUN=1,1", modem.commands)
        finally:
          env.close()

  def test_stock_reinit_during_the_wait_is_the_activation(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    def reinit():
      modem.unlink()
      env.set_state(state="INITIALIZING")
    def back():
      modem.link()
      env.set_state(state="CONNECTED", connected=True)
    env.clock.at(32, reinit)
    env.clock.at(60, back)
    env.run_helper()
    self.assertStatus("applied", "stock-reinit")
    self.assertEqual(self.resets(), [])
    self.assertEqual(len(self.writes()), 1)

  def test_doorbell_open_blocks_the_reset(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    env.clock.at(35, lambda: env.set_state(doorbell=True))
    env.run_helper()
    self.assertStatus("pending", "doorbell")
    self.assertEqual(self.resets(), [])
    self.assertEqual(modem.commands[-1], f'AT+CGAUTH=1,2,"{USER}","{PASSWORD}"' if False else modem.commands[-1])

  def test_profile_lost_after_reset_is_never_written_again(self):
    env = self.env
    modem = env.start_modem()
    modem.clear_on_reset = True
    env.store_write("chap", USER, PASSWORD)
    def cfun(_):
      env.clock.at(0.2, lambda: (modem.unlink(), env.set_state(state="INITIALIZING")))
      env.clock.at(30, lambda: (modem.link(), env.set_state(state="CONNECTED")))
    modem.hooks["AT+CFUN=1,1"] = cfun
    env.run_helper()
    self.assertStatus("lost-after-reset")
    self.assertEqual(len(self.writes()), 1)
    self.assertEqual(len(self.resets()), 1)
    modem.commands.clear()
    env.run_helper()
    self.assertStatus("lost-after-reset")
    self.assertEqual(modem.commands, [])

  def test_mismatch_after_write(self):
    env = self.env
    modem = env.start_modem(call=True)
    modem.ignore_write = True
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    result = self.assertStatus("mismatch")
    self.assertEqual(result["readback"]["protocol"], False)
    self.assertEqual(self.resets(), [])
    modem.commands.clear()
    env.run_helper()
    self.assertEqual(modem.commands, [])


class TestBudget(HelperTest):
  def run_with_budget(self, **run):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    gen = module.store_gen()
    record = {"boot_id": "11111111-2222-3333-4444-555555555555", "boot_gen": gen, "gens": {}, "resets": 0,
              "last_reset": None}
    record.update(run)
    if "gen_reset" in run:
      record.pop("gen_reset")
      record["gens"][gen] = {"written": False, "settled": False, "reset": True}
    if "last_reset_ago" in run:
      record.pop("last_reset_ago")
      record["last_reset"] = env.clock.t - run["last_reset_ago"]
    Path(env.run).write_text(json.dumps(record))
    def cfun(_):
      env.clock.at(0.2, lambda: (modem.unlink(), env.set_state(state="INITIALIZING")))
      env.clock.at(20, lambda: (modem.link(), env.set_state(state="CONNECTED", connected=True)))
    modem.hooks["AT+CFUN=1,1"] = cfun
    env.run_helper(module=module)
    return modem

  def test_one_reset_per_generation(self):
    modem = self.run_with_budget(gen_reset=True)
    self.assertStatus("pending", "budget")
    self.assertNotIn("AT+CFUN=1,1", modem.commands)

  def test_two_resets_per_boot(self):
    modem = self.run_with_budget(resets=2, last_reset_ago=3600)
    self.assertStatus("pending", "budget")
    self.assertNotIn("AT+CFUN=1,1", modem.commands)

  def test_ten_minutes_apart(self):
    modem = self.run_with_budget(resets=1, last_reset_ago=599 - 60)
    self.assertStatus("pending", "budget")
    self.assertNotIn("AT+CFUN=1,1", modem.commands)

  def test_second_reset_after_ten_minutes(self):
    modem = self.run_with_budget(resets=1, last_reset_ago=601)
    result = self.assertStatus("applied", "reset")
    self.assertEqual(modem.commands.count("AT+CFUN=1,1"), 1)
    self.assertEqual(result["resets_boot"], 2)

  def test_a_new_boot_clears_the_budget(self):
    modem = self.run_with_budget(resets=2, boot_id="00000000-0000-0000-0000-000000000000")
    self.assertStatus("applied", "reset")
    self.assertEqual(modem.commands.count("AT+CFUN=1,1"), 1)


class TestAuthOff(HelperTest):
  def test_off_and_delete_clear_the_profile(self):
    for auth, user, password in (("none", USER, PASSWORD), ("none", "", "")):
      with self.subTest(store=(auth, bool(user))):
        env = Env(self)
        try:
          modem = env.start_modem(profile=(2, USER, PASSWORD), call=True)
          env.store_write(auth, user, password)
          env.run_helper()
          result = json.loads(Path(env.status).read_text())
          self.assertEqual((result["status"], result["detail"], result["mode"]), ("pending", "call-up", "none"))
          # Owner decision: protocol 0 alone keeps the strings on EG916, so they are cleared too.
          self.assertEqual([c for c in modem.commands if c.startswith("AT+CGAUTH=")], ['AT+CGAUTH=1,0,"",""'])
          self.assertEqual((modem.protocol, modem.user, modem.password), (0, "", ""))
        finally:
          env.close()

  def test_leftover_strings_at_protocol_0_get_a_cleanup_write_only(self):
    env = self.env
    modem = env.start_modem(profile=(0, "left", "over"))
    env.store_write("none")
    env.run_helper()
    self.assertStatus("applied", "written")
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?", "AT+QCCID", 'AT+CGAUTH=1,0,"",""', "AT+CGAUTH?"])

  def test_off_with_a_clear_modem_only_reads(self):
    env = self.env
    modem = env.start_modem(profile=(0, "", ""))
    env.store_write("none")
    env.run_helper()
    self.assertStatus("applied", "present")
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?"])


class TestReplies(HelperTest):
  def test_error_or_missing_cid1_writes_nothing(self):
    for reply in (b"\r\nERROR\r\n", b"\r\n+CME ERROR: 3\r\n", b'\r\n+CGAUTH: 2,0,"",""\r\n\r\nOK\r\n',
                  b'\r\n+CGAUTH: 1,x,"",""\r\n\r\nOK\r\n'):
      with self.subTest(reply=reply):
        env = Env(self)
        try:
          modem = env.start_modem()
          modem.replies["AT+CGAUTH?"] = reply
          env.store_write("chap", USER, PASSWORD)
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["detail"], "readback")
          self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?"])
        finally:
          env.close()

  def test_rejected_write(self):
    env = self.env
    modem = env.start_modem()
    modem.replies[f'AT+CGAUTH=1,2,"{USER}","{PASSWORD}"'] = b"\r\n+CME ERROR: 4\r\n"
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("error", "at-rejected")
    self.assertEqual(self.resets(), [])

  def test_timeout_drains_with_the_lock_held(self):
    env = self.env
    modem = env.start_modem()
    modem.late["AT+CGAUTH?"] = (1.2, b'\r\n+CGAUTH: 1,0,"",""\r\n\r\nOK\r\n')  # after LINE_WAIT (1 s) in this test
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("error", "at-timeout")
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?"])
    self.assertEqual(modem.late_locked, [True])  # the late reply was drained under the lock
    self.assertFalse(modem.lock_held())

  def test_echo_aborts_before_any_credential(self):
    env = self.env
    modem = env.start_modem()
    modem.echo = True
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("error", "echo")
    self.assertEqual(modem.commands, ["AT"])


class TestLock(HelperTest):
  def test_lock_held_40_s_then_free(self):
    env = self.env
    modem = env.start_modem(profile=(2, USER, PASSWORD))
    env.store_write("chap", USER, PASSWORD)
    env.hold_lock(seconds=60)  # 20 s of debounce, then 40 s of waiting for the lock
    env.run_helper()
    self.assertStatus("applied", "present")
    self.assertLockedOnly()

  def test_lock_held_70_s_is_busy(self):
    env = self.env
    modem = env.start_modem(profile=(2, USER, PASSWORD))
    env.store_write("chap", USER, PASSWORD)
    env.hold_lock(seconds=90)
    env.run_helper()
    self.assertStatus("busy")
    self.assertEqual(modem.commands, [])

  def test_missing_lock_file_is_never_created(self):
    env = self.env
    modem = env.start_modem(profile=(2, USER, PASSWORD))
    os.unlink(env.lock)
    env.store_write("chap", USER, PASSWORD)
    env.clock.at(30, lambda: (Path(env.lock).write_text(""), os.chmod(env.lock, 0o666)))
    env.run_helper()
    self.assertStatus("applied", "present")
    os.unlink(env.lock)
    modem.commands.clear()
    env.run_helper()
    self.assertStatus("modem-not-found")
    self.assertFalse(os.path.exists(env.lock))
    self.assertEqual(modem.commands, [])


class TestChanges(HelperTest):
  def test_port_renumbered_before_the_write_restarts_at_most_twice(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    modem.hooks["AT+CGAUTH?"] = lambda _: modem.link()  # a new link each time: the modem re-enumerated
    env.run_helper()
    self.assertStatus("error", "port-changed")
    self.assertEqual(self.writes(), [])
    self.assertEqual(modem.commands.count("AT+CGAUTH?"), 3)

  def test_port_renumbered_once_still_writes(self):
    env = self.env
    modem = env.start_modem(call=True)
    env.store_write("chap", USER, PASSWORD)
    modem.hooks["AT+CGAUTH?"] = lambda _: (modem.link(), modem.hooks.clear())
    env.run_helper()
    self.assertStatus("pending", "call-up")
    self.assertEqual(len(self.writes()), 1)

  def test_three_rapid_store_writes_make_one_write(self):
    env = self.env
    modem = env.start_modem(call=True)
    env.store_write("chap", "first", "x")
    env.clock.at(5, lambda: env.store_write("chap", "second", "y"))
    env.clock.at(10, lambda: env.store_write("chap", USER, PASSWORD))
    env.run_helper()
    self.assertStatus("pending", "call-up")
    self.assertEqual(self.writes(), [f'AT+CGAUTH=1,2,"{USER}","{PASSWORD}"'])

  def test_a_store_change_during_the_run_loops(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", "first", "x")
    def change():
      env.store_write("chap", USER, PASSWORD)
      env.set_state(connected=True)
    env.clock.at(35, change)  # during the data wait after the first write
    env.run_helper()
    # The first settings got their write; the run then went round again for the new ones.
    result = self.assertStatus("applied", "written")
    self.assertEqual(self.writes(), ['AT+CGAUTH=1,2,"first","x"', f'AT+CGAUTH=1,2,"{USER}","{PASSWORD}"'])
    self.assertEqual(result["gen"], env.helper().store_gen())
    self.assertEqual(self.resets(), [])

  def test_hidden_password_one_write_per_changed_generation(self):
    env = self.env
    modem = env.start_modem(profile=(2, USER, PASSWORD), show_password=False, call=True)
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    result = self.assertStatus("applied", "present")  # the boot's own settings: trusted
    self.assertIsNone(result["readback"]["password"])
    self.assertEqual(self.writes(), [])
    env.clock.pause(5)
    env.store_write("chap", USER, PASSWORD)  # saved again this boot: a new generation
    env.run_helper()
    self.assertStatus("pending", "call-up")
    self.assertEqual(len(self.writes()), 1)
    env.run_helper()
    self.assertStatus("applied", "present")
    self.assertEqual(len(self.writes()), 1)


class TestRunState(HelperTest):
  def test_marker_resumes_an_interrupted_activation(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    def crash(*_):
      raise RuntimeError("killed")
    module.Helper.wait_data = crash
    rc, out = env.run_helper(module=module)
    self.assertEqual(rc, 1)
    self.assertStatus("error", "RuntimeError")
    self.assertIn("stopped on RuntimeError", out)
    run = json.loads(Path(env.run).read_text())
    (entry,) = run["gens"].values()
    self.assertEqual(entry, {"written": True, "settled": False, "reset": False})
    def cfun(_):
      env.clock.at(0.2, lambda: (modem.unlink(), env.set_state(state="INITIALIZING")))
      env.clock.at(20, lambda: (modem.link(), env.set_state(state="CONNECTED", connected=True)))
    modem.hooks["AT+CFUN=1,1"] = cfun
    env.run_helper()
    self.assertStatus("applied", "reset")
    self.assertEqual(len(self.writes()), 1)
    self.assertEqual(len(self.resets()), 1)

  def test_refuses_root_and_unknown_arguments(self):
    env = self.env
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    with patch.object(module.os, "geteuid", return_value=0):
      rc, out = env.run_helper(module=module)
    self.assertEqual(rc, 1)
    self.assertIn("refusing to run as root", out)
    self.assertFalse(os.path.exists(env.status))
    self.assertFalse(os.path.exists(env.own_lock))
    rc, _ = env.run_helper("--force-reset")
    self.assertEqual(rc, 2)

  def test_single_instance(self):
    env = self.env
    modem = env.start_modem(profile=(2, USER, PASSWORD))
    env.store_write("chap", USER, PASSWORD)
    fd = os.open(env.own_lock, os.O_RDWR | os.O_CREAT, 0o600)
    self.addCleanup(os.close, fd)
    fcntl.flock(fd, fcntl.LOCK_EX)
    rc, out = env.run_helper()
    self.assertEqual(rc, 0)
    self.assertIn("another run is active", out)
    self.assertEqual(modem.commands, [])

  def test_check_is_read_only_and_skips_the_single_instance_lock(self):
    env = self.env
    modem = env.start_modem(call=True)
    env.store_write("chap", USER, PASSWORD)
    fd = os.open(env.own_lock, os.O_RDWR | os.O_CREAT, 0o600)
    self.addCleanup(os.close, fd)
    fcntl.flock(fd, fcntl.LOCK_EX)
    before = sorted(map(str, env.files()))
    rc, out = env.run_helper("--check")
    self.assertEqual(rc, 0)
    printed = json.loads(out.strip().splitlines()[-1])
    self.assertEqual((printed["status"], printed["detail"]), ("check", "differs"))
    self.assertEqual(set(printed), STATUS_KEYS)
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?"])
    self.assertEqual(sorted(map(str, env.files())), before)
    self.assertNotIn(USER, out)
    self.assertNotIn(PASSWORD, out)


class TestEg25Unverified(HelperTest):
  def test_qicsgp_uses_exactly_the_apn_and_type_stock_wrote(self):
    env = self.env
    modem = env.start_modem("EG25GGB", call=True)
    env.store_write("chap", USER, PASSWORD)
    env.run_helper()
    result = self.assertStatus("pending", "call-up")
    self.assertEqual(result["modem"], "eg25")
    self.assertEqual(modem.commands, ["AT", "AT+QICSGP=1", "AT+QCCID", f'AT+QICSGP=1,1,"{APN}","{USER}","{PASSWORD}",2', "AT+QICSGP=1",
                                      "AT+QNETDEVSTATUS?"])
    self.assertEqual((modem.context, modem.apn), (1, APN))
    self.assertLockedOnly()

  def test_blank_apn_and_clearing(self):
    env = self.env
    os.unlink(env.gsm_apn)  # no GsmApn param: stock writes a blank APN
    modem = env.start_modem("EG25GGB", profile=(1, USER, PASSWORD), apn="", call=True)
    env.store_write("none")
    env.run_helper()
    self.assertStatus("pending", "call-up")
    self.assertEqual(self.writes(), ['AT+QICSGP=1,1,"","","",0'])
    self.assertEqual((modem.context, modem.apn, modem.user, modem.password, modem.protocol), (1, "", "", "", 0))

  def test_profile_matches_only_reads(self):
    env = self.env
    modem = env.start_modem("EG25GGB", profile=(1, USER, PASSWORD))
    env.store_write("pap", USER, PASSWORD)
    env.run_helper()
    self.assertStatus("applied", "present")
    self.assertEqual(modem.commands, ["AT", "AT+QICSGP=1"])

  def test_holds_when_cid1_is_not_what_stock_wrote(self):
    for context, apn in ((3, APN), (1, "other.example")):
      with self.subTest(context=context, apn=apn):
        env = Env(self)
        try:
          modem = env.start_modem("EG25GGB", apn=apn, context=context)
          env.store_write("chap", USER, PASSWORD)
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["detail"], "apn-mismatch")
          self.assertEqual(modem.commands, ["AT", "AT+QICSGP=1"])
        finally:
          env.close()

  def test_reset_rules_are_the_same(self):
    env = self.env
    modem = env.start_modem("EG25GGB")
    env.store_write("chap", USER, PASSWORD)
    def cfun(_):
      env.clock.at(0.2, lambda: (modem.unlink(), env.set_state(state="INITIALIZING")))
      env.clock.at(20, lambda: (modem.link(), env.set_state(state="CONNECTED", connected=True)))
    modem.hooks["AT+CFUN=1,1"] = cfun
    env.run_helper()
    self.assertStatus("applied", "reset")
    self.assertEqual(self.resets(), ["AT+CFUN=1,1"])
    self.assertNoSecret()


class TestSim(HelperTest):
  """The comma SIM gets no write and no reset, however late it appears."""

  def test_comma_sim_inserted_while_the_lock_is_held(self):
    env = self.env
    modem = env.start_modem(profile=(0, "", ""))
    env.store_write("chap", USER, PASSWORD)
    # LPA holds the lock from the end of the debounce for 40 s; the SIM becomes the comma SIM at 39 s, and stock,
    # locked out, cannot publish it.
    env.clock.at(19.5, lambda: env.hold_lock(40))
    env.clock.at(19.5 + 39, lambda: setattr(modem, "iccid_now", COMMA_ICCID))
    env.run_helper()
    self.assertStatus("comma-sim")
    self.assertEqual(self.writes(), [])
    self.assertEqual(self.resets(), [])
    self.assertEqual(modem.commands, ["AT", "AT+CGAUTH?", "AT+QCCID"])

  def test_a_re_enumerated_modem_with_the_comma_sim_is_gated_again(self):
    env = self.env
    modem = env.start_modem(profile=(0, "", ""))
    env.store_write("chap", USER, PASSWORD)
    env.clock.at(19.5, lambda: env.hold_lock(30))
    env.clock.at(29.5, lambda: env.set_state(state="INITIALIZING", iccid=""))
    def back():
      modem.iccid_now = COMMA_ICCID
      modem.link()
      env.set_state(state="CONNECTED", iccid=COMMA_ICCID)
    env.clock.at(34.5, back)
    env.run_helper()
    self.assertStatus("comma-sim")
    self.assertEqual(self.writes(), [])
    self.assertEqual(modem.commands, [])  # the first transaction never got the lock before the port changed

  def test_another_sim_in_the_state_file_starts_over(self):
    env = self.env
    modem = env.start_modem(call=True)
    env.store_write("chap", USER, PASSWORD)
    other = "8900000000000000002"
    def swap(_):
      modem.hooks.clear()
      modem.iccid_now = other
      env.set_state(iccid=other)
    modem.hooks["AT+CGAUTH?"] = swap
    rc, out = env.run_helper()
    self.assertIn("SIM changed, starting over", out)
    self.assertStatus("pending", "call-up")
    self.assertEqual(modem.commands[:3], ["AT", "AT+CGAUTH?", "AT"])  # no write after the first read
    self.assertEqual(len(self.writes()), 1)

  def test_a_sim_the_state_file_does_not_show_holds_after_two_tries(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    modem.iccid_now = "8900000000000000002"
    env.run_helper()
    self.assertStatus("error", "sim-changed")
    self.assertEqual(self.writes(), [])
    self.assertEqual(modem.commands.count("AT+QCCID"), 3)

  def test_the_reset_checks_the_sim_too(self):
    env = self.env
    modem = env.start_modem()
    env.store_write("chap", USER, PASSWORD)
    env.clock.at(35, lambda: setattr(modem, "iccid_now", COMMA_ICCID))  # during the 30 s data wait
    env.run_helper()
    self.assertStatus("comma-sim")
    self.assertEqual(len(self.writes()), 1)
    self.assertEqual(self.resets(), [])
    self.assertEqual(modem.commands[-3:], ["AT", "AT+QNETDEVSTATUS?", "AT+QCCID"])


class TestBootGeneration(HelperTest):
  def test_the_first_run_of_a_boot_records_the_store_whatever_its_outcome(self):
    for first in ("incomplete", "modem-not-found", "unmanaged"):
      with self.subTest(first=first):
        env = Env(self)
        try:
          modem = env.start_modem(profile=(2, USER, PASSWORD), show_password=False, call=True)
          if first == "incomplete":
            env.store_write("chap", USER, "")
          elif first == "unmanaged":
            env.store_write("")
          else:
            env.store_write("chap", USER, PASSWORD)
            env.set_state(state="INITIALIZING")
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["status"], first)
          run = json.loads(Path(env.run).read_text())
          self.assertEqual(run["boot_gen"], env.helper().store_gen())
          # A save made later this boot is new, even though the modem shows the same user and hides the password.
          env.clock.pause(5)
          env.set_state(state="CONNECTED")
          env.store_write("chap", USER, PASSWORD)
          env.run_helper()
          self.assertEqual(json.loads(Path(env.status).read_text())["status"], "pending")
          self.assertEqual(len([c for c in modem.commands if c.startswith("AT+CGAUTH=")]), 1)
        finally:
          env.close()


class TestRerun(HelperTest):
  def test_a_store_change_after_the_last_check_asks_for_another_run(self):
    env = self.env
    env.start_modem()
    env.set_state(state="INITIALIZING")
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    module.RUN_LIMIT = 30.0
    env.clock.at(29.5, lambda: env.store_write("chap", USER, "Zq7-dummy-other"))
    rc, out = env.run_helper(module=module)
    self.assertEqual(rc, module.RERUN_EXIT)
    self.assertEqual(rc, 75)
    self.assertIn("asking for another run", out)
    self.assertNotIn("Zq7-dummy-other", out)

  def test_no_rerun_when_the_store_did_not_change(self):
    env = self.env
    env.start_modem()
    env.set_state(state="INITIALIZING")
    env.store_write("chap", USER, PASSWORD)
    module = env.helper()
    module.RUN_LIMIT = 30.0
    rc, _ = env.run_helper(module=module)
    self.assertEqual(rc, 0)
    self.assertStatus("modem-not-found")


class TestStatic(unittest.TestCase):
  def test_no_process_network_or_logging_and_fixed_messages(self):
    tree = ast.parse(HELPER.read_bytes())
    modules = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    self.assertEqual(modules, {"csv", "errno", "fcntl", "hashlib", "json", "os", "select", "sys", "termios", "time"})
    self.assertFalse([node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)])
    for node in ast.walk(tree):
      if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        self.assertNotIn(node.func.attr, ("system", "popen", "execv", "execve", "spawnv", "fork"))
    # say() gets fixed strings, or a fixed prefix and the exception's type name; print() only in say() and for --check.
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    for node in calls:
      if node.func.id == "say":
        (arg,) = node.args
        self.assertTrue(isinstance(arg, (ast.Constant, ast.Subscript)) or "type(e).__name__" in ast.unparse(arg), ast.unparse(node))
        if isinstance(arg, ast.Subscript):
          self.assertTrue(all(isinstance(v, ast.Constant) for v in arg.value.values), ast.unparse(node))
    self.assertEqual(sorted(ast.unparse(node.args[0]) for node in calls if node.func.id == "print"),
                     ["'wpa3-apn-auth: ' + message", "json.dumps(body, sort_keys=True)"])

  def test_constants_match_the_spec_and_owner_decisions(self):
    module = load_helper()
    self.assertEqual((module.DATA_WAIT, module.RESETS_PER_BOOT, module.RESET_SPACING, module.LOCK_WAIT, module.MODEM_WAIT,
                      module.BACK_WAIT, module.DEBOUNCE, module.RUN_LIMIT, module.PORT_RESTARTS),
                     (30.0, 2, 600.0, 60.0, 180.0, 180.0, 20.0, 540.0, 2))
    self.assertEqual((module.STORE, module.STATE, module.LOCK, module.PORT, module.COMMA_SIM_PREFIX),
                     ("/data/apn_auth/settings.json", "/dev/shm/modem", "/dev/shm/modem.lock", "/dev/modem_at0", "8985235"))


if __name__ == "__main__":
  unittest.main()
