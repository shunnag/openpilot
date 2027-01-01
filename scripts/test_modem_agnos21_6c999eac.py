#!/usr/bin/env python3
"""AGNOS 21 (runit) as comma released it (agnos-builder b96a418af, system d47194b1...): the fork's modem.py override
re-authored on stock 6c999eac..., userspace/modem/agnos-21-c0cc69819/modem.py = follow/reference/agnos21-c0cc69819/modem.py
+ modem.patch, and the variant of the candidate pin that carries it, follow/candidates/agnos-21-runit-apn.json (not live,
not device-tested). The 20.x modem behaviour tests run on it. The review basis is what the fork touches per function
and how its changed lines differ from the change on the first AGNOS 21 stock (userspace/modem/agnos-21/, which stays as
it is for the fixture pin of that image). All identities and credentials below are made up."""
import ast
from collections import Counter
import glob
import hashlib
import json
import os
from pathlib import Path
import pty
import py_compile
import re
import runpy
import select
import subprocess
import tempfile
import threading
import tty
import unittest
from unittest.mock import Mock, patch

import compose
import follow_state as fs
# Modules, not TestCase classes: a TestCase class in this module's namespace would run again here.
import test_agnos21_c0cc69819 as c0cc
import test_agnos21_final as final
import test_agnos21_hold as hold
import test_agnos21_runit as runit
import test_modem_agnos20 as modem20
import test_modem_agnos21 as modem21
import test_ui_networkd as ui_networkd
from test_modem_agnos20 import _changed, _functions, _self_calls, _touched

ROOT = compose.ROOT
STOCK_SHA256 = "6c999eace4b192cb513d57f9086755a0db44afbfc241761d0bb90619f2930ef4"
STOCK = ROOT / "follow/reference/agnos21-c0cc69819/modem.py"
MODEM = ROOT / "userspace/modem/agnos-21-c0cc69819/modem.py"
MODEM_PATCH = ROOT / "userspace/modem/agnos-21-c0cc69819/modem.patch"
MODEM_SHA256 = "6f995add8d201fae59c8457825918ece73bc98ef77ca4eccb41773e6c07cee93"
APN_CANDIDATE = ROOT / "follow/candidates/agnos-21-runit-apn.json"
APN_UI_PATCH = ROOT / "patches/apn-auth-nightly-agnos20-nb.patch"
# pppd options that would log or keep the PAP/CHAP secret or name
PPPD_FORBIDDEN = ("debug", "dump", "show-password", "logfile", "record")
# Stock functions the fork changes, and the functions it adds. The rest of stock is byte-identical.
STOCK_TOUCHED = ["Modem.__init__", "Modem._at", "Modem._do_connecting", "Modem._do_disconnecting", "Modem._do_searching",
                 "Modem._handle_pppd_exit", "Modem._initialize", "Modem._poll", "Modem._publish_state", "Modem._setup_changed",
                 "Modem.run", "PPPSession.__init__", "PPPSession.kill", "PPPSession.start"]
FORK_FUNCTIONS = ["Modem._arm_auth_reattach", "Modem._cops_mode", "Modem._diag_auth", "Modem._diag_auth_changed",
                  "Modem._diag_ceer", "Modem._diag_identity", "Modem._diag_reattach", "Modem._diag_set", "Modem._event",
                  "Modem._read_auth", "Modem._read_auth_profile", "Modem._read_dial_apn", "Modem._reattach",
                  "Modem._select_auth_command", "Modem._write_auth", "PPPSession._remove_auth_file", "_cleanup_pppd_auth",
                  "_quotable", "_read_auth_store", "_resolve_auth"]
# The fork's changed lines (zero-context diff against its stock) compared with those of userspace/modem/agnos-21/modem.py
# against stock 0e1746c2, as multisets. ADDED: only here; REMOVED: only there. Why, in modem.patch's header.
ADDED = [
  '+',
  '+            return text',
  '+            return text[:60]',
  '+        self._ppp._remove_auth_file()  # ppp0 has its address, so pppd is past authentication',
  '+      # only the cause _diag_ceer accepts: other lines of the reply can be anything, credentials included',
  '+      # the APN is a field of the same command: a quote or comma in it would shift the credentials into other fields',
  '+      cause = self._diag_ceer(self._at("AT+CEER"))',
  '+      if s.get("connected") is True:',
  '+      logging.info(f"last network cause (AT+CEER, may be stale): {cause or \'(no cause code)\'}")',
  '+      logging.warning("APN auth not written: the APN has a character AT+QICSGP cannot carry")',
  '+      return',
  '+      self._diag_auth(readback={"ok": False, "protocol_ok": None, "user_ok": None, "password_ok": None})',
  '+      self._event("auth warning")',
  '+    elif _quotable(self._apn):',
  '+    if not _quotable(value):',
  '+    return None',
  "+    self._ppp._remove_auth_file()  # a retry's start() writes a new one",
  '+  return all(0x21 <= ord(c) <= 0x7e and c not in \'"\\\\,\' for c in value)',
  '+# Printable ASCII without \'"\', \'\\\' and \',\': one field in a quoted AT string, one word in pppd\'s options file.',
  '+def _quotable(value: str) -> bool:',
  '+import tempfile',
]
REMOVED = [
  '+      ceer = self._at("AT+CEER")',
  '+      logging.info(f"last network cause (AT+CEER, may be stale): {ceer}")',
  '+      return State.DISCONNECTING',
  '+      self._diag_ceer(ceer)',
  '+      self._diag_set("", roaming_allowed=new_roaming)',
  '+    # roaming was just synced; INITIALIZING writes the new APN and auth',
  '+    if any(not 0x21 <= ord(c) <= 0x7e or c in \'"\\\\,\' for c in value):',
  '+    if self._params_changed():',
]
# Stock 0e1746c2 had these, 6c999eac has not (agnos-builder #803, #800). A fork line left on one fails only at run time.
GONE = ("_sim_change", "_check_iccid", "_searching_idle", "_params_changed", "self.running", "_peer", "NamedTemporaryFile",
        "import signal", "def stop(", "def main(")
# The pattern of the start sweep, the prefix of mkstemp, and the finish wrapper's rm (launcher-modem-runit.patch)
SWEEP = "/dev/shm/modem_pppd_auth_*"
FINISH_RM = '+  rm -f "$6"/modem_pppd_auth_* || echo "WPA3: cannot remove the PPP auth files"\n'
FAKE_USER, FAKE_PASSWORD = "fake-user-6c99", "fake-password-6c99"
# The Wi-Fi-first tree's paths (test_agnos21_final); the variant adds wpa3/modem.py and the APN UI patch's files
WIFI_FIRST_PATHS = {"launch_chffrplus.sh", "launch_env.sh", "openpilot/system/updated/updated.py", compose.MANIFEST,
                    compose.STOCK_MANIFEST, final.WIFI, compose.UI_AGNOS_NETWORKD_TEST, compose.NETWORKD_OVERRIDE_PATH,
                    *compose.SUPPLICANT_FILES}
G9_APN = ("G9: OK: AGNOS 21 APN UI, stdlib modem override wpa3/modem.py " + MODEM_SHA256[:9] + " = reviewed stock "
          + STOCK_SHA256[:9] + " + modem.patch, and launcher-modem-runit.patch verified\n")
G10_APN = final.G10_FINAL.replace("launcher-wpa3-runit.patch for runit", "launcher-wpa3-runit.patch, launcher-modem-runit.patch for runit")
G5_APN = re.compile(r"G5: OK: UI patch ui-wpa3-agnos-networkd\.patch applies cleanly\n"
                    r"G5: OK: tethering patch not needed \(AGNOS networkd and its iptables rules add the NAT\)\n"
                    r"G5: OK: APN patch (apn-auth-nightly-agnos20(?:-nb)?\.patch) applies cleanly\n")


class Stop(BaseException):
  """Ends Modem.run() from the patched time.sleep: run() catches every Exception inside its loop."""


def apn_candidate():
  return json.loads(APN_CANDIDATE.read_text())["21"]


def status_lines():
  """status_lines() of the APN UI's status page (selfdrive/ui/lib/modem_status.py, a new file of the nb form), with its
  one openpilot import left out: the page reads the override's state and diag through it."""
  text = APN_UI_PATCH.read_text()
  section = text.split("+++ b/openpilot/selfdrive/ui/lib/modem_status.py\n", 1)[1].split("\ndiff --git ", 1)[0]
  source = "\n".join(line[1:] for line in section.splitlines()[1:] if line.startswith("+"))
  source = source.replace("from openpilot.common.hardware.comma import apn_auth_store\n", "apn_auth_store = None\n", 1)
  namespace = {}
  exec(compile(source, "modem_status.py", "exec"), namespace)
  return namespace["status_lines"]


class FakeATPort:
  """The modem's side of a pty for the override's real Modem._at (AT_PORT is its slave): each command gets its reply
  lines, then OK. The replies are made up."""

  def __init__(self, replies):
    self.replies, self.commands = replies, []
    self.master, self.slave = pty.openpty()
    tty.setraw(self.slave)
    self.path = os.ttyname(self.slave)
    self.running = True
    self.thread = threading.Thread(target=self.loop, daemon=True)
    self.thread.start()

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
        command = raw.decode()
        self.commands.append(command)
        answer = b"".join(b"\r\n" + line.encode() + b"\r\n" for line in self.replies.get(command, []))
        os.write(self.master, answer + b"\r\nOK\r\n")

  def close(self):
    self.running = False
    self.thread.join(5)
    os.close(self.master)
    os.close(self.slave)


class TestOverride(unittest.TestCase):
  def test_files_are_the_pinned_ones(self):
    for path, digest in ((STOCK, STOCK_SHA256), (MODEM, MODEM_SHA256)):
      self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, path)
    # The stock reference is the released image's /usr/comma/modem.py (v3 probe of d47194b1), the same as e78b911a's
    for probe in (final.PROBE, c0cc.NEW_FIXTURE):
      self.assertEqual(json.loads(probe.read_text())["stock_modem_sha256"], STOCK_SHA256, probe)
    self.assertEqual(Path(compose.stock_reference("modem.py", STOCK_SHA256)).resolve(), STOCK.resolve())
    self.assertEqual(apn_candidate()["modem"], {
      "path": str(MODEM.relative_to(ROOT)), "sha256": MODEM_SHA256, "stock_sha256": STOCK_SHA256,
      "patch": str(MODEM_PATCH.relative_to(ROOT)), "service_line_sha256": hold.line_sha256("modem")})

  def test_the_fork_change_differs_from_the_first_21_change_only_as_listed(self):
    old = Counter(_changed(modem21.STOCK_21_REFERENCE.read_text(), modem21.MODEM_21.read_text()))
    new = Counter(_changed(STOCK.read_text(), MODEM.read_text()))
    self.assertEqual(sorted((new - old).elements()), ADDED)
    self.assertEqual(sorted((old - new).elements()), REMOVED)
    # and that one is the fork's 20.6 change
    self.assertEqual(old, Counter(_changed(modem20.STOCK_206_REFERENCE.read_text(), modem20.MODEM_206.read_text())))
    for landmark in ('+      self._at("AT+COPS=0")', "+def _read_auth_store() -> tuple[str, str, str]:", "+def _cleanup_pppd_auth():",
                     "-  def _at(self, cmd):", "+  def _at(self, cmd, shown=None):", "+import tempfile",
                     compose.MODEM_FORK_MARKER.replace("    ", "+    ", 1)):
      self.assertIn(landmark, new)

  def test_what_the_fork_touches(self):
    stock_source, stock = _functions(STOCK)
    source, override = _functions(MODEM)
    touched = _touched(MODEM, STOCK)
    self.assertEqual([name for name in touched if name in stock], STOCK_TOUCHED)
    self.assertEqual([name for name in touched if name not in stock], FORK_FUNCTIONS)
    self.assertLessEqual(set(stock), set(override))
    # The stock functions the fork touched on the first 21 stock, with _setup_changed for _params_changed (#800)
    old_stock = _functions(modem21.STOCK_21_REFERENCE)[1]
    old = [name for name in _touched(modem21.MODEM_21, modem21.STOCK_21_REFERENCE) if name in old_stock]
    self.assertEqual(sorted(name.replace("Modem._params_changed", "Modem._setup_changed") for name in old), STOCK_TOUCHED)
    # The store check of the old _params_changed stands in _setup_changed, before the GsmApn check
    setup = ast.get_source_segment(source, override["Modem._setup_changed"])
    self.assertLess(setup.index("new_store = _read_auth_store()"), setup.index('new_apn = self._read_param("GsmApn")'))
    self.assertTrue(setup.rstrip().endswith("return auth_changed"))

  def test_gone_with_stock_and_not_re_added(self):
    text, stock = MODEM.read_text(), STOCK.read_text()
    for name in GONE:
      self.assertIn(name, modem21.STOCK_21_REFERENCE.read_text(), name)
      self.assertNotIn(name, stock, name)
      self.assertNotIn(name, text, name)
    # stock's entry point, unchanged: no signal handler, no stop(), no main()
    self.assertTrue(stock.endswith('if __name__ == "__main__":\n  Modem().run()\n'))
    self.assertTrue(text.endswith('if __name__ == "__main__":\n  Modem().run()\n'))
    self.assertNotRegex(text, r"\bsignal\.|SIGTERM|SIGINT")

  def test_kill_is_stocks_with_the_forks_removal_first(self):
    stock = _functions(STOCK)[1]
    override = _functions(MODEM)[1]
    body = [ast.unparse(node) for node in override["PPPSession.kill"].body]
    self.assertEqual(body, ["self._remove_auth_file()"] + [ast.unparse(node) for node in stock["PPPSession.kill"].body])
    self.assertEqual(body[1:], ["subprocess.run(['sudo', 'killall', '-9', 'pppd', 'chat'], capture_output=True)", "self.cleanup_routes()"])

  def test_the_options_file_has_three_cleanups(self):
    source, override = _functions(MODEM)
    # 1. the sweep at start, before the first publish, of exactly the files of the mkstemp prefix
    self.assertEqual([ast.unparse(node) for node in override["Modem.run"].body[:3]],
                     ["logging.info('starting')", "_cleanup_pppd_auth()", "self._publish_state(state=State.INITIALIZING.value)"])
    self.assertIn(f"glob.glob({SWEEP!r})", ast.unparse(override["_cleanup_pppd_auth"]))
    self.assertIn("tempfile.mkstemp(dir='/dev/shm', prefix='modem_pppd_auth_')", ast.unparse(override["PPPSession.start"]))
    # 2. the removal in start() and kill(), and once ppp0 has its address or pppd has exited
    for name in ("PPPSession.start", "PPPSession.kill"):
      self.assertIn("_remove_auth_file", _self_calls(override[name]), name)
    for name in ("Modem._poll", "Modem._handle_pppd_exit"):
      self.assertIn("self._ppp._remove_auth_file()", ast.unparse(override[name]), name)
    self.assertEqual(source.count("_remove_auth_file()"), 5)
    # 3. the launcher's finish wrapper after every exit of modem.py
    self.assertEqual(compose.MODEM_RUNIT_LAUNCHER_PATCH.read_text().count(FINISH_RM), 1)

  def test_pppd_command_is_stocks_and_the_options_file_replaces_its_tail(self):
    commands = []
    for path in (STOCK, MODEM):
      tree = ast.parse(path.read_text())
      node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "PPPD_CMD")
      commands.append(eval(compile(ast.Expression(node.value), str(path), "eval"), {"PPP_PORT": "PORT", "DIAL_CID": 1}))
    self.assertEqual(commands[0], commands[1])
    self.assertEqual(commands[1][-4:], ["user", '""', "password", '""'])
    for option in PPPD_FORBIDDEN:
      self.assertNotIn(option, commands[1])
    text = MODEM.read_text()
    self.assertEqual(text.count("PPPD_CMD[:-4]"), 1)
    self.assertIn('cmd = PPPD_CMD[:-4] + ["file", self._auth_path]', text)
    self.assertIn("""f.write(f'user "{auth[1]}"\\npassword "{auth[2]}"\\n')""", text)

  def test_commands_with_credentials_are_redacted(self):
    source, override = _functions(MODEM)
    at = ast.get_source_segment(source, override["Modem._at"])
    self.assertIn('logging.info(f"AT {shown if shown is not None else cmd} failed: {type(e).__name__ if shown is not None else e}")', at)
    # The write and the read-back are the only fork calls that carry or return credentials, and each names what to show
    for name in ("Modem._write_auth", "Modem._read_auth_profile"):
      calls = [node for node in ast.walk(override[name]) if isinstance(node, ast.Call) and ast.unparse(node.func) == "self._at"]
      self.assertTrue(calls, name)
      self.assertTrue(all(any(keyword.arg == "shown" for keyword in call.keywords) for call in calls), name)
    readers = sorted(name for name, node in override.items() if re.search(r"\b(user|password)\b", ast.unparse(node))
                     and "self._at" in ast.unparse(node) and not name.startswith("Modem._diag"))
    self.assertEqual(readers, ["Modem._read_auth_profile", "Modem._write_auth"])

  def test_imports_are_stocks_and_the_forks_and_it_compiles(self):
    text, stock = MODEM.read_text(), STOCK.read_text()
    fork = sorted(set(modem21.imports(text)) - set(modem21.imports(stock)))
    self.assertEqual(fork, ["from collections import deque", "import csv", "import re", "import tempfile"])
    self.assertEqual(modem21.imports(text), sorted(modem21.imports(stock) + fork))
    names = set()
    for node in ast.walk(ast.parse(text)):
      if isinstance(node, ast.Import):
        names |= {alias.name for alias in node.names}
      elif isinstance(node, ast.ImportFrom):
        names.add(node.module)
    self.assertLessEqual(names, compose.MODEM_RUNIT_ALLOWED_IMPORTS)
    with tempfile.TemporaryDirectory() as directory:
      py_compile.compile(str(MODEM), cfile=str(Path(directory) / "modem.pyc"), doraise=True)
    # python3.12 as on the device, whatever runs this suite
    result = subprocess.run(["python3.12", "-I", "-B", "-c", "import sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec')",
                             str(MODEM)], capture_output=True, text=True)
    self.assertEqual(result.returncode, 0, result.stderr)

  def test_no_at_command_while_the_at_lock_is_held(self):
    source, functions = _functions(MODEM)
    for name in ("Modem._at", "Modem._sync_ports"):
      self.assertEqual(_self_calls(functions[name]), [], name)
    holders = sorted(name for name, node in functions.items() if "AT_LOCK" in ast.unparse(node))
    self.assertEqual(holders, ["Modem._at", "Modem._sync_ports"])
    self.assertEqual(source.count("fcntl.flock("), 4)
    self.assertNotIn("threading", source)

  def test_the_marker_is_in_every_publish(self):
    source, functions = _functions(MODEM)
    self.assertEqual(source.splitlines().count(compose.MODEM_FORK_MARKER), 1)
    publish = ast.get_source_segment(source, functions["Modem._publish_state"])
    self.assertIn(compose.MODEM_FORK_MARKER.strip(), publish)
    # still stock's write: the fixed .new name, then os.replace
    self.assertTrue(publish.endswith('    with open(STATE_PATH + ".new", "w") as f:\n      json.dump(self.S, f, indent=2)\n'
                                     '    os.replace(f.name, STATE_PATH)'))


class TestBehaviour(unittest.TestCase):
  """The 20.x behaviour tests (APN store reader, secret boundary over argv, log, state and the failure log, AT after the
  port sync, the AT-lock wait) and the cases of this port."""
  modem_file = MODEM
  setUp = modem20.TestModemAuth.setUp
  test_reader_and_validation_match_store = modem20.TestModemAuth.test_reader_and_validation_match_store
  test_secret_never_reaches_argv_log_or_status = modem20.TestModemAuth.test_secret_never_reaches_argv_log_or_status
  test_every_at_command_follows_port_sync = modem20.TestModemPort205.test_every_at_command_follows_port_sync
  test_fork_at_commands_wait_while_initializing_and_not_after = \
    modem20.TestModemPort206.test_fork_at_commands_wait_while_initializing_and_not_after

  def test_at_waits_only_while_initializing_and_sync_ports_never_waits(self):
    """test_modem_agnos20's test of this name, on this stock: _at waits for the AT lock only while INITIALIZING runs
    _initialize, _sync_ports never waits, and the wrapper resets the flag in finally"""
    stock_source, stock = _functions(STOCK)
    source, override = _functions(MODEM)
    segment = ast.get_source_segment
    for name in ("Modem._sync_ports", "Modem._do_initializing"):
      self.assertEqual(segment(source, override[name]), segment(stock_source, stock[name]), name)
    self.assertNotIn("_initializing", segment(source, override["Modem._sync_ports"]))
    at = segment(source, override["Modem._at"])
    self.assertEqual([line.strip() for line in at.splitlines() if "fcntl.flock(" in line],
                     ["fcntl.flock(fd, fcntl.LOCK_EX if self._initializing else fcntl.LOCK_EX | fcntl.LOCK_NB)",
                      "fcntl.flock(fd, fcntl.LOCK_UN)"])
    modem = self.module["Modem"]()
    self.globals["AT_LOCK"] = str(self.work / "lock")
    lock, State = self.globals["fcntl"], self.module["State"]
    flags = []

    def flock(fd, flag):
      flags.append(flag)
      if flag != lock.LOCK_UN:
        raise BlockingIOError  # never reaches a serial port
    with patch.object(lock, "flock", side_effect=flock):
      self.assertEqual(modem._at("AT"), [])
      modem._initializing = True
      self.assertEqual(modem._at("AT"), [])
      with patch.object(self.globals["glob"], "glob", return_value=["/dev/ttyUSB2", "/dev/ttyUSB3"]), patch("subprocess.run"):
        self.assertFalse(modem._sync_ports())
    self.assertEqual(flags, [lock.LOCK_EX | lock.LOCK_NB, lock.LOCK_EX, lock.LOCK_EX | lock.LOCK_NB])
    modem._initializing = False
    seen = []
    with patch.object(self.globals["glob"], "glob", return_value=["/dev/ttyUSB3"]):
      modem._initialize = Mock(side_effect=lambda: seen.append(modem._initializing) or State.SEARCHING)
      self.assertEqual(modem._do_initializing(), State.SEARCHING)
      modem._initialize = Mock(side_effect=RuntimeError("modem gone"))
      with self.assertRaises(RuntimeError):
        modem._do_initializing()
    self.assertEqual(seen, [True])
    self.assertFalse(modem._initializing)

  def test_diagnostics_take_only_primitives_and_allowed_events(self):
    modem = self.module["Modem"]()
    status = self.work / "modem"
    self.globals["STATE_PATH"] = str(status)
    # Not primitives, not JSON (NaN), a tuple: nothing is written
    for values in ({"store": {"auth": "chap"}, "other": object()}, {"value": float("nan")}, {"value": (1, 2)}):
      modem._diag_set("auth", **values)
    self.assertNotIn("diag", modem.S)
    modem._diag_set("ppp", fails=1, ip_present=True)
    self.assertEqual(modem.S["diag"]["ppp"], {"fails": 1, "ip_present": True})
    # Events outside the allow-list are dropped, whatever they carry
    for text in (f"auth applied CGAUTH {FAKE_PASSWORD}", FAKE_USER, f"CEER 5,29 {FAKE_PASSWORD}", "state X->Y", "PPP fail 4/3 exit=1",
                 f'CEER "{FAKE_USER}",1'):
      modem._event(text)
    self.assertNotIn("events", modem.S["diag"])
    allowed = ["auth applied QICSGP", "CEER 5,29", "state SEARCHING->CONNECTING", "PPP fail 1/3 exit=-15", "auth warning"]
    for text in allowed:
      modem._event(text)
    self.assertEqual([event.split(" ", 1)[1] for event in modem.S["diag"]["events"]], allowed)
    state = status.read_text()
    self.assertNotIn(FAKE_PASSWORD, state)
    self.assertNotIn(FAKE_USER, state)

  def in_work(self):
    """tempfile.mkstemp into the test's directory: there is no /dev/shm on every host that runs this"""
    real = tempfile.mkstemp
    return patch("tempfile.mkstemp", side_effect=lambda *args, **kwargs: real(*args, **{**kwargs, "dir": self.work}))

  def run_by_argv(self, address):
    """subprocess.run by argv: "ip -4 addr show ppp0" shows address() (an RFC 5737 pair, or None), "ip rule del" fails so
    that cleanup_routes' loop ends, everything else succeeds"""
    def run(cmd, *args, **kwargs):
      result = Mock(returncode=0, stdout="", stderr="")
      if cmd[:5] == ["ip", "-4", "addr", "show", "ppp0"] and address():
        result.stdout = "    inet {} peer {}/32 scope global ppp0\n".format(*address())
      elif cmd[:4] == ["sudo", "ip", "rule", "del"]:
        result.returncode = 1
      return result
    return run

  def dial(self, module, auth):
    """PPPSession.start(auth) of module: pppd's argv, the options file, the log and Popen's keyword arguments"""
    with self.in_work(), patch("subprocess.Popen") as popen, self.assertLogs(level="INFO") as logs:
      session = module["PPPSession"]()
      session.start(auth)
    return popen.call_args.args[0], session._auth_path, "\n".join(logs.output), popen.call_args.kwargs

  def test_auth_marker_is_published_before_port_sync(self):
    modem = self.module["Modem"]()
    status = self.work / "modem"
    self.globals["STATE_PATH"] = str(status)
    seen = []

    def sync():
      seen.append(json.loads(status.read_text()))
      return False
    modem._sync_ports = sync
    loops = []

    def sleep(_):
      loops.append(1)
      raise Stop
    with patch("subprocess.run"), patch("time.sleep", side_effect=sleep), \
         patch.object(self.globals["glob"], "glob", side_effect=lambda pattern: ["/dev/ttyUSB3"] if "ttyUSB" in pattern else []), \
         self.assertRaises(Stop):
      modem.run()
    self.assertEqual((len(loops), len(seen)), (1, 1))
    self.assertEqual((seen[0]["state"], seen[0]["fork_apn_auth"]), ("INITIALIZING", "none"))
    self.assertEqual(sorted(path.name for path in self.work.iterdir() if path.name.startswith("modem")), ["modem"])

  def test_pap_and_chap_dial_with_the_options_file(self):
    command = self.globals["PPPD_CMD"]
    for protocol in (1, 2):
      with self.subTest(protocol=protocol):
        before = dict(os.environ)
        with patch.dict(os.environ):  # restored afterwards, whatever start() did to it
          argv, path, logs, kwargs = self.dial(self.module, (protocol, FAKE_USER, FAKE_PASSWORD))
          after = dict(os.environ)
        self.assertEqual(argv, command[:-4] + ["file", path])
        self.assertTrue(Path(path).name.startswith("modem_pppd_auth_"))
        self.assertEqual(Path(path).read_text(), f'user "{FAKE_USER}"\npassword "{FAKE_PASSWORD}"\n')
        self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(kwargs), {"stdout", "stderr"})  # no env=: nothing in pppd's environment
        self.assertNotIn("env", kwargs)
        # nor in modem.py's own environment, which pppd inherits
        self.assertEqual(after, before)
        for secret in (FAKE_USER, FAKE_PASSWORD):
          self.assertEqual([key for key, value in after.items() if secret in key + value], [], secret)
        self.assertNotIn("failed to create PPP auth file", logs)
        self.assertNotIn(FAKE_PASSWORD, repr(argv) + logs)
        Path(path).unlink()
    for auth in (None, (0, "", "")):  # none and unmanaged dial as stock does
      self.assertEqual(self.dial(self.module, auth)[:2], (command, None))
    # The guard bites: without "import tempfile" (stock dropped it in #803) the module still compiles and runs, and
    # start() falls back to stock's empty user and password; only pppd's argv shows it
    text = MODEM.read_text()
    self.assertEqual(text.count("\nimport tempfile\n"), 1)
    stripped = self.work / "without_tempfile.py"
    stripped.write_text(text.replace("\nimport tempfile\n", "\n", 1))
    argv, path, logs, _ = self.dial(runpy.run_path(str(stripped), run_name="modem_test"), (2, FAKE_USER, FAKE_PASSWORD))
    self.assertEqual((argv, path), (command, None))
    self.assertIn("failed to create PPP auth file; using default options", logs)

  def test_without_the_options_file_it_dials_with_stocks_empty_credentials(self):
    session = self.module["PPPSession"]()
    with patch("tempfile.mkstemp", side_effect=OSError(FAKE_PASSWORD)), patch("subprocess.Popen") as popen, \
         self.assertLogs(level="INFO") as logs:
      session.start((1, FAKE_USER, FAKE_PASSWORD))
    self.assertEqual(popen.call_args.args[0], self.globals["PPPD_CMD"])
    self.assertIsNone(session._auth_path)
    self.assertNotIn(FAKE_PASSWORD, repr(logs.output))
    # A write that fails after mkstemp: the file goes too
    with self.in_work(), patch.object(self.globals["os"], "fdopen", side_effect=OSError(FAKE_PASSWORD)), \
         patch("subprocess.Popen") as popen, self.assertLogs(level="INFO") as logs:
      session.start((2, FAKE_USER, FAKE_PASSWORD))
    self.assertEqual(popen.call_args.args[0], self.globals["PPPD_CMD"])
    self.assertEqual((session._auth_path, sorted(self.work.glob("modem_pppd_auth_*"))), (None, []))
    self.assertNotIn(FAKE_PASSWORD, repr(logs.output))

  def test_only_the_parsed_ceer_cause_reaches_the_log(self):
    modem = self.module["Modem"]()
    status = self.work / "modem"
    self.globals["STATE_PATH"] = str(status)
    # A line that is not the +CEER answer (one left over from an earlier command) can carry the credentials
    foreign = f'+CGAUTH: 1,2,"{FAKE_USER}","{FAKE_PASSWORD}"'
    for reply, cause in (([foreign, "+CEER: 5,29"], "5,29"), (['+CEER: "EMM",15', foreign], '"EMM",15'),
                         ([foreign], "(no cause code)"), ([f'+CEER: "{FAKE_USER}","{FAKE_PASSWORD}"'], "(no cause code)"),
                         ([f"+CEER: 5,29 {FAKE_PASSWORD}"], "(no cause code)"), (["+CEER: No report", foreign], "No report"),
                         ([], "(no cause code)")):
      with self.subTest(reply=reply):
        modem.S["registration"] = "home"
        modem._at = Mock(return_value=reply)
        with self.assertLogs(level="INFO") as logs:
          modem._publish_state(registration="denied")
        modem._at.assert_called_once_with("AT+CEER")
        self.assertIn(f"last network cause (AT+CEER, may be stale): {cause}", "\n".join(logs.output))
        state = status.read_text()
        for text in (repr(logs.output), state):
          self.assertNotIn(FAKE_PASSWORD, text)
          self.assertNotIn(FAKE_USER, text)
        if cause == "5,29":
          self.assertEqual(json.loads(state)["diag"]["ceer"]["text"], "5,29")
          self.assertTrue(json.loads(state)["diag"]["events"][-1].endswith(" CEER 5,29"))
    # Only a change to denied, searching or not registered reads it
    modem._at = Mock(return_value=[foreign])
    modem._publish_state(registration="denied")
    modem._publish_state(registration="home")
    modem._at.assert_not_called()

  def test_the_options_file_goes_once_ppp0_has_its_address(self):
    modem = self.module["Modem"]()
    self.globals.update(STATE_PATH=str(self.work / "modem"), DNS_PATH=self.work / "modem.dns")
    modem._at = Mock(return_value=[])
    modem._poll_signal = Mock(return_value={"signal_strength": 20, "signal_quality": 64})
    address = [None]
    with self.in_work(), patch("subprocess.Popen"), patch("subprocess.run", side_effect=self.run_by_argv(lambda: address[0])), \
         self.assertLogs(level="INFO"):
      modem._ppp.start((2, FAKE_USER, FAKE_PASSWORD))
      path = Path(modem._ppp._auth_path)
      modem._poll()  # no ppp0 yet: pppd may not have read its options
      self.assertTrue(path.exists())
      modem.S.update(connected=False, ip_address="192.0.2.10")  # an address of the session before a retry
      modem._poll()
      self.assertTrue(path.exists())
      modem.S["connected"] = True
      modem._poll()  # {"connected": False}: still no address
      self.assertTrue(path.exists())
      address[0] = ("192.0.2.10", "192.0.2.1")
      modem._poll()
      self.assertFalse(path.exists())
      self.assertIsNone(modem._ppp._auth_path)
      state = json.loads((self.work / "modem").read_text())
      self.assertEqual((state["connected"], state["ip_address"], state["diag"]["ppp"]["ip_present"]), (True, "192.0.2.10", True))
      modem._poll()  # nothing left to remove
    self.assertEqual(sorted(self.work.glob("modem_pppd_auth_*")), [])

  def test_the_options_file_goes_when_pppd_has_exited(self):
    modem = self.module["Modem"]()
    State = self.module["State"]
    self.globals["STATE_PATH"] = str(self.work / "modem")
    modem._auth = (1, FAKE_USER, FAKE_PASSWORD)
    modem._ppp.reset_data_port = Mock()
    with self.in_work(), patch("subprocess.Popen") as popen, patch("subprocess.run", side_effect=self.run_by_argv(lambda: None)), \
         self.assertLogs(level="INFO"):
      popen.return_value.returncode = 19
      modem._ppp.start(modem._auth)
      path = Path(modem._ppp._auth_path)
      for _ in range(2):  # a retry: the old file goes, the new pppd gets a new one
        self.assertEqual(modem._handle_pppd_exit(), State.CONNECTED)
        self.assertFalse(path.exists())
        path = Path(modem._ppp._auth_path)
        self.assertEqual(popen.call_args.args[0][-2:], ["file", str(path)])
      self.assertEqual(modem._handle_pppd_exit(), State.DISCONNECTING)
      self.assertFalse(path.exists())
      self.assertIsNone(modem._ppp._auth_path)
    self.assertEqual(sorted(self.work.glob("modem_pppd_auth_*")), [])
    self.assertEqual(json.loads((self.work / "modem").read_text())["diag"]["ppp"]["last_exit"], 19)

  def test_qicsgp_is_sent_only_with_an_apn_that_cannot_move_the_credentials(self):
    modem = self.module["Modem"]()
    status = self.work / "modem"
    self.globals["STATE_PATH"] = str(status)
    modem._read_auth_profile = Mock(return_value=None)
    good = ("", "fake.apn.example")
    bad = ('fake"apn', "fake,apn", "fake\\apn", "fake apn", "fake\napn", "fake\x7fapn", "fake\xe9apn")
    for command, apn in [("QICSGP", apn) for apn in good + bad] + [("CGAUTH", apn) for apn in bad[:2]]:
      for auth in ((2, FAKE_USER, FAKE_PASSWORD), (0, "", "")):  # with "off" (protocol 0) too
        with self.subTest(command=command, apn=apn, protocol=auth[0]):
          modem._auth_command, modem._apn, modem._auth = command, apn, auth
          modem._at = Mock(return_value=[])
          modem._read_auth_profile.reset_mock()
          with self.assertLogs(level="INFO") as logs:
            modem._write_auth()
          sent = [call.args[0] for call in modem._at.call_args_list]
          log = "\n".join(logs.output)
          if command == "CGAUTH":
            expected = 'AT+CGAUTH=1,0,"",""' if auth[0] == 0 else f'AT+CGAUTH=1,2,"{FAKE_USER}","{FAKE_PASSWORD}"'
          elif apn in good:
            expected = f'AT+QICSGP=1,1,"{apn}","{auth[1]}","{auth[2]}",{auth[0]}'
          else:
            expected = None
          if expected is not None:
            self.assertEqual(sent, [expected])
            self.assertEqual(modem._at.call_args.kwargs["shown"], f"AT+{command}=1,<redacted>")
            modem._read_auth_profile.assert_called_once_with()
            self.assertNotIn("APN auth not written", log)
          else:
            # nothing written, a warning without the value, the readback marked failed and an event
            self.assertEqual(sent, [])
            modem._read_auth_profile.assert_not_called()
            self.assertIn("APN auth not written: the APN has a character AT+QICSGP cannot carry", log)
            self.assertNotIn(apn, log)
            diag = json.loads(status.read_text())["diag"]
            self.assertIs(diag["auth"]["readback"]["ok"], False)
            self.assertTrue(diag["events"][-1].endswith(" auth warning"))
          self.assertNotIn(FAKE_PASSWORD, log)
          self.assertNotIn(FAKE_PASSWORD, status.read_text() if status.exists() else "")

  def test_off_clears_the_modem_profile(self):
    self.store.write_text(json.dumps({"auth": "none", "user": "", "password": ""}))
    modem = self.module["Modem"]()
    modem._auth = modem._read_auth(self.auth_reader())
    self.assertEqual(modem._auth, (0, "", ""))
    modem._auth_command = "CGAUTH"
    modem._at = Mock(return_value=[])
    modem._read_auth_profile = Mock(return_value=(0, "", ""))
    modem._publish_state = Mock()
    with self.assertLogs(level="INFO"):
      modem._write_auth()
    self.assertEqual([call.args[0] for call in modem._at.call_args_list], ['AT+CGAUTH=1,0,"",""'])

  def test_a_rejected_user_or_password_dials_as_stock_and_is_named_nowhere(self):
    """_resolve_auth's rule for both fields (M4), through _read_auth and PPPSession.start: a store whose user or password
    the rule rejects gives no auth, so pppd gets stock's argv and no options file is written. The warning is one of the
    fixed texts, and the value is in neither the log, _auth_warning nor the state file."""
    status = self.work / "modem"
    self.globals["STATE_PATH"] = str(status)
    command = self.globals["PPPD_CMD"]

    def through(store):
      """the store as INITIALIZING reads it, then the dial, the auth diag and a publish: (modem, pppd's argv, log)"""
      self.store.write_text(json.dumps(store))
      status.unlink(missing_ok=True)
      modem = self.module["Modem"]()  # a fresh one: _read_auth logs a warning only when it changes
      with self.in_work(), patch("subprocess.Popen") as popen, self.assertLogs(level="INFO") as logs:
        modem._auth_store = self.auth_reader()
        modem._auth = modem._read_auth(modem._auth_store)
        modem._ppp.start(modem._auth)
        modem._diag_auth()
        modem._publish_state()
      return modem, popen.call_args.args[0], logs

    # The control: 64 bytes of each pass, and pppd gets the options file
    user, password = (FAKE_USER + "-").ljust(64, "u"), (FAKE_PASSWORD + "-").ljust(64, "p")
    modem, argv, _ = through({"auth": "pap", "user": user, "password": password})
    self.assertEqual(modem._auth, (1, user, password))
    self.assertEqual(argv, command[:-4] + ["file", modem._ppp._auth_path])
    Path(modem._ppp._auth_path).unlink()
    # Each rejected value starts with its field's fake value, a plain marker that shows a leak whatever escaping the log
    # or the JSON applies to the rejected character
    cases = []
    for field, fake in (("user", FAKE_USER), ("password", FAKE_PASSWORD)):
      for char in ('"', "\\", ",", " ", "\n", "\xe4", "\x7f"):
        cases.append((field, f"{fake}{char}-x", f"{field} rejected (unsupported character)"))
      cases.append((field, (fake + "-").ljust(65, "x"), f"{field} rejected (more than 64 bytes)"))  # ASCII: 65 bytes
    for index, (field, value, warning) in enumerate(cases):
      with self.subTest(field=field, value=value):
        store = {"auth": ("pap", "chap")[index % 2], "user": FAKE_USER, "password": FAKE_PASSWORD, field: value}
        modem, argv, logs = through(store)
        self.assertEqual(modem._auth_store[1 if field == "user" else 2], value)  # the reader gave the value as written
        self.assertIsNone(modem._auth)
        self.assertEqual(argv, command)
        self.assertIsNone(modem._ppp._auth_path)
        self.assertEqual(sorted(self.work.glob("modem_pppd_auth_*")), [])
        self.assertEqual(modem._auth_warning, warning)
        self.assertEqual([record.getMessage() for record in logs.records], [warning, "PPP dialing CID 1"])
        self.assertTrue(status.exists())
        text = status.read_text()
        state = json.loads(text)
        self.assertEqual(state["fork_apn_auth"], "none")
        self.assertEqual({key: state["diag"]["auth"][key] for key in ("mode", "cmd", "warning")}, {"mode": "invalid", "cmd": "-", "warning": warning})
        self.assertTrue(state["diag"]["events"][-1].endswith(" auth warning"))
        for exposed in ("\n".join(logs.output), modem._auth_warning, text):
          for secret in (value, FAKE_USER, FAKE_PASSWORD):
            self.assertNotIn(secret, exposed)

  def test_a_read_back_with_the_credentials_or_a_malformed_one_logs_and_publishes_only_booleans(self):
    """The real _write_auth and _read_auth_profile over the real _at, on a pty that answers as the modem (M1, M2): the
    read-back shows the user and password, or is a malformed line that carries them. Only the fixed result line is
    logged, and the state file has only booleans and fixed texts."""
    status = self.work / "modem"
    self.globals.update(STATE_PATH=str(status), AT_LOCK=str(self.work / "lock"))
    apn = "fake.apn.example"
    credentials = f'"{FAKE_USER}","{FAKE_PASSWORD}"'
    matched = {"ok": True, "protocol_ok": True, "user_ok": True, "password_ok": True}
    failed = {"ok": False, "protocol_ok": None, "user_ok": None, "password_ok": None}
    shown = "readback protocol ok=True, user ok=True, password ok=True"
    prefix = {"CGAUTH": "+CGAUTH: 1,", "QICSGP": "+QICSGP:"}
    cases = [
      ("CGAUTH", f"+CGAUTH: 1,2,{credentials}", shown, matched),
      ("QICSGP", f'+QICSGP: 1,"{apn}",{credentials},2', shown, matched),
    ]
    # Each keeps the prefix, so the parser takes it and fails in its except branch; the ones with a fake value where the
    # protocol goes make int() name that value
    malformed = {
      "CGAUTH": [f'+CGAUTH: 1,2,"{FAKE_USER}","{FAKE_PASSWORD}',  # unbalanced quote
                 f'+CGAUTH: 1,2,"{FAKE_USER},"{FAKE_PASSWORD}"',  # a quote where a comma goes
                 f'+CGAUTH: 1,"{FAKE_USER}:{FAKE_PASSWORD}"',  # too few fields: the credentials where the protocol goes
                 f'+CGAUTH: 1,"{FAKE_PASSWORD}","{FAKE_USER}",2',  # non-integer protocol
                 f"+CGAUTH: 1,2,{credentials} {FAKE_PASSWORD}"],  # stray text
      "QICSGP": [f'+QICSGP: 1,"{apn}","{FAKE_USER}","{FAKE_PASSWORD},2',  # unbalanced quote
                 f'+QICSGP: 1,"{apn}",{credentials}',  # too few fields
                 f'+QICSGP: 1,"{apn}","{FAKE_USER}",2,"{FAKE_PASSWORD}"',  # non-integer protocol
                 f'+QICSGP: 1,"{apn}",{credentials},2 {FAKE_PASSWORD}',  # stray text
                 f'+QICSGP: 1,"{apn}",{credentials}x,2'],  # stray text after a quoted field
    }
    cases += [(command, line, "readback failed", failed) for command, lines in malformed.items() for line in lines]
    # A line of another context is not the read-back, whatever it carries
    cases.append(("CGAUTH", f"+CGAUTH: 2,2,{credentials}", "readback failed", failed))
    for command, line, result, readback in cases:
      with self.subTest(command=command, line=line):
        if readback is failed and not line.startswith("+CGAUTH: 2,"):
          self.assertTrue(line.startswith(prefix[command]))
        modem = self.module["Modem"]()
        modem._auth_command, modem._apn = command, apn
        modem._auth_store, modem._auth = ("chap", FAKE_USER, FAKE_PASSWORD), (2, FAKE_USER, FAKE_PASSWORD)
        read = "AT+CGAUTH?" if command == "CGAUTH" else "AT+QICSGP=1"
        status.unlink(missing_ok=True)
        port = FakeATPort({read: [line]})
        try:
          self.globals["AT_PORT"] = port.path
          with self.assertLogs(level="INFO") as logs:
            modem._write_auth()
        finally:
          port.close()
        written = f"AT+CGAUTH=1,2,{credentials}" if command == "CGAUTH" else f'AT+QICSGP=1,1,"{apn}",{credentials},2'
        self.assertEqual(port.commands, [written, read])
        self.assertEqual([record.getMessage() for record in logs.records], [f"APN auth via {command}: protocol=chap, {result}"])
        text = status.read_text()
        diag = json.loads(text)["diag"]
        self.assertEqual({key: value for key, value in diag["auth"].items() if key != "at"},
                         {"mode": "chap", "cmd": command, "warning": "", "user_len": len(FAKE_USER), "user_has_at": False,
                          "password_set": True, "readback": readback})
        self.assertEqual([event.split(" ", 1)[1] for event in diag["events"]],
                         [f"auth applied {command}", "auth readback " + ("ok" if readback["ok"] else "failed")])
        for exposed in ("\n".join(logs.output), text):
          for secret in (FAKE_USER, FAKE_PASSWORD):
            self.assertNotIn(secret, exposed)

  def test_a_walk_through_run(self):
    """run() with a scripted modem: INITIALIZING, SEARCHING (denied: the CEER cause, two re-attaches), CONNECTING,
    CONNECTED with CHAP (ppp0 gets its address and the options file goes), the store changes to PAP, DISCONNECTING,
    INITIALIZING, SEARCHING, CONNECTING, CONNECTED with PAP. A smoke test of the wiring, not of a modem."""
    g = self.globals
    status, port = self.work / "modem", self.work / "at0"
    port.write_text("")
    g.update(STATE_PATH=str(status), DNS_PATH=self.work / "modem.dns", AT_PORT=str(port))
    stale = self.work / "modem_pppd_auth_from_an_earlier_process"
    stale.write_text("left over\n")
    self.store.write_text(json.dumps({"auth": "chap", "user": FAKE_USER, "password": FAKE_PASSWORD}))
    modem = self.module["Modem"]()
    reg = ["3"]
    replies = {"AT+CGMI": ["Quectel"], "AT+CGSN": ["000000000000001"], "AT+QCCID": ["+QCCID: 8900000000000000001"],
               "AT+CIMI": ["001010000000001"], "AT+GMR": ["EG916QTESTFW"], "AT+COPS?": ["+COPS: 0"],
               "AT+CGAUTH=?": ["+CGAUTH: (1-15),(0-2),,"], "AT+CGAUTH?": ['+CGAUTH: 1,0,"",""'],
               "AT+CGDCONT?": ['+CGDCONT: 1,"IP","","0.0.0.0",0,0'], "AT+CSQ": ["+CSQ: 20,99"]}
    sent = []

    def at(cmd, shown=None):
      sent.append(shown or cmd)
      if cmd in ("AT+CREG?", "AT+CGREG?"):
        return [f"{cmd[2:-1]}: 0,{reg[0]}"]
      if cmd == "AT+CEER":
        return [f'+CGAUTH: 1,2,"{FAKE_USER}","{FAKE_PASSWORD}"', "+CEER: 5,33"]
      return replies.get(cmd, [])
    modem._at = Mock(side_effect=at)

    def sync():
      modem._at_inode = port.stat().st_ino
      return True
    modem._sync_ports = sync
    modem._read_param = Mock(return_value="")
    modem._ppp.reset_data_port = Mock()
    address, trace, files = [None], [], {}
    real_glob = glob.glob

    def globbing(pattern):
      if "ttyUSB" in pattern:
        return ["/dev/ttyUSB2", "/dev/ttyUSB3"]
      return real_glob(str(self.work / "modem_pppd_auth_*")) if pattern == SWEEP else []

    def sleep(_):
      trace.append(json.loads(status.read_text())["state"])
      files[len(trace)] = sorted(path.name for path in self.work.glob("modem_pppd_auth_*"))
      if len(trace) == 3:
        reg[0] = "1"  # registered after the re-attaches
      elif len(trace) == 5:
        address[0] = ("192.0.2.10", "192.0.2.1")
      elif len(trace) == 8:
        self.store.write_text(json.dumps({"auth": "pap", "user": FAKE_USER + "-2", "password": FAKE_PASSWORD + "-2"}))
      elif len(trace) == 9:
        address[0] = None
      elif len(trace) >= 14:
        raise Stop
    with self.in_work(), patch("subprocess.run", side_effect=self.run_by_argv(lambda: address[0])), \
         patch("subprocess.Popen") as popen, patch("time.sleep", side_effect=sleep), \
         patch.object(g["glob"], "glob", side_effect=globbing), self.assertLogs(level="INFO") as logs, self.assertRaises(Stop):
      popen.return_value.poll.return_value = None
      modem.run()
    log = "\n".join(logs.output)
    self.assertNotIn("error in", log)
    self.assertNotIn("Traceback", log)
    self.assertFalse(stale.exists())  # the start sweep
    self.assertEqual(trace, ["SEARCHING"] * 3 + ["CONNECTING"] + ["CONNECTED"] * 4 + ["DISCONNECTING", "INITIALIZING", "SEARCHING",
                                                                                   "CONNECTING", "CONNECTED", "CONNECTED"])
    self.assertEqual(sent.count("AT+COPS=2"), 2)
    self.assertIn("last network cause (AT+CEER, may be stale): 5,33", log)
    self.assertIn("APN auth settings changed", log)
    self.assertNotIn("failed to create PPP auth file", log)
    argvs = [call.args[0] for call in popen.call_args_list]
    self.assertEqual([argv[-2] for argv in argvs], ["file", "file"])
    # the CHAP file existed while pppd came up and went once ppp0 had its address; the PAP pppd has none yet, so its stays
    self.assertEqual((files[4], len(files[5]), files[6], len(files[13]), len(files[14])), ([], 1, [], 1, 1))
    self.assertEqual(Path(argvs[1][-1]).read_text(), f'user "{FAKE_USER}-2"\npassword "{FAKE_PASSWORD}-2"\n')
    state = json.loads(status.read_text())
    self.assertEqual((state["state"], state["fork_apn_auth"]), ("CONNECTED", "pap"))
    exposed = log + json.dumps(state) + repr(argvs) + repr(sent)
    for secret in (FAKE_USER, FAKE_PASSWORD):
      self.assertNotIn(secret, exposed)
    # The APN UI's status page reads this state: its rows fill from the diag, with no credential in them
    rows = dict(status_lines()(state, ("pap", FAKE_USER + "-2", FAKE_PASSWORD + "-2"), {}))
    self.assertEqual(rows["State"], "CONNECTED")
    self.assertTrue(rows["Auth"].startswith("pap CGAUTH / readback failed"), rows["Auth"])
    self.assertTrue(rows["CEER (last)"].startswith("5,33 (at "), rows["CEER (last)"])
    self.assertTrue(rows["Re-registrations"].startswith("left 0, count 2, denied"), rows["Re-registrations"])
    self.assertEqual((rows["MCC-MNC"], rows["Modem fw"], rows["SIM"]), ("00101", "EG916QTESTFW", "present yes, comma SIM no"))
    self.assertNotIn(FAKE_PASSWORD, repr(rows))
    self.assertNotIn(FAKE_USER, repr(rows))
    with patch("subprocess.run", side_effect=self.run_by_argv(lambda: None)):
      modem._ppp.kill()
    self.assertEqual(sorted(self.work.glob("modem_pppd_auth_*")), [])


class TestPatch(unittest.TestCase):
  def test_the_override_is_the_reviewed_stock_plus_the_patch(self):
    pin = apn_candidate()
    data = MODEM.read_bytes()
    self.assertEqual(compose.modem_patched(pin["modem"]), data)
    self.assertEqual(compose.modem_source(pin), data)
    text = MODEM_PATCH.read_text()
    self.assertEqual({line.split(" b/")[-1] for line in text.splitlines() if line.startswith("diff --git ")}, {compose.MODEM_PATCH_TARGET})
    self.assertEqual(text.count("\n@@ "), 15)
    # The regenerate command in its header gives the patch body
    body = subprocess.run(["diff", "-u", "--label", "a/" + compose.MODEM_PATCH_TARGET, "--label", "b/" + compose.MODEM_PATCH_TARGET,
                           str(STOCK), str(MODEM)], capture_output=True, text=True).stdout
    self.assertTrue(text.endswith("diff --git a/{0} b/{0}\n".format(compose.MODEM_PATCH_TARGET) + body))
    header = text.split("\ndiff --git ", 1)[0]
    self.assertIn(STOCK_SHA256, header)
    self.assertIn("follow/reference/agnos21-c0cc69819/modem.py userspace/modem/agnos-21-c0cc69819/modem.py", header)
    self.assertIn(" in 15 hunks", header)
    # The first 21 override's claims do not hold for this one
    for claim in ("17 hunks", "no line added", "TERM", "handler"):
      self.assertNotIn(claim, header)

  def test_modem_source_refuses(self):
    pin = apn_candidate()
    data = MODEM.read_bytes()
    with self.assertRaisesRegex(ValueError, "SHA-256 differs from pin"):
      compose.modem_source({**pin, "modem": {**pin["modem"], "sha256": "0" * 64}})
    # The first 21 override with this pin's stock, and this override with that stock
    old = {**pin["modem"], "path": str(modem21.MODEM_21.relative_to(ROOT)), "sha256": modem21.MODEM_21_SHA256}
    with self.assertRaisesRegex(ValueError, "is not the reviewed stock 6c999eace \\+ modem.patch"):
      compose.modem_source({**pin, "modem": old})
    with self.assertRaises((ValueError, subprocess.CalledProcessError)):  # the patch does not apply to that stock
      compose.modem_source({**pin, "modem": {**pin["modem"], "stock_sha256": modem21.STOCK_21_SHA256}})
    (ROOT / ".tmp").mkdir(exist_ok=True)
    marker = (compose.MODEM_FORK_MARKER + "\n").encode()
    for body, reason in ((data.replace(b"import os\n", b"import os\nimport requests\n", 1), "outside stdlib allowlist: requests"),
                         (data.replace(marker, b""), "lacks the fork_apn_auth marker line"),
                         (data.replace(b"import tempfile\n", b"", 1), None)):
      with self.subTest(reason=reason), tempfile.NamedTemporaryFile(dir=ROOT / ".tmp", suffix=".py") as handle:
        handle.write(body)
        handle.flush()
        changed = {**pin, "modem": {**pin["modem"], "path": str(Path(handle.name).relative_to(ROOT)),
                                    "sha256": hashlib.sha256(body).hexdigest()}}
        with self.assertRaisesRegex(ValueError, "is not the reviewed stock 6c999eace \\+ modem.patch"):
          compose.modem_source(changed)
        if reason:
          with patch("compose.modem_patched", return_value=body), self.assertRaisesRegex(ValueError, reason):
            compose.modem_source(changed)


class TestApnCandidate(unittest.TestCase):
  def test_it_is_the_candidate_with_the_modem_override(self):
    pin, base = apn_candidate(), final.candidate()
    compose.validate_pin("21", pin)
    self.assertEqual({**pin, "modem": None}, {**base, "modem": None})
    self.assertEqual(set(pin["modem"]), compose.MODEM_RUNIT_KEYS)
    self.assertFalse(compose.modem_override_none(pin))
    # The Wi-Fi-first candidate is unchanged: no modem override
    self.assertEqual(base["modem"], {"override": "none", "stock_sha256": STOCK_SHA256, "service_line_sha256": hold.line_sha256("modem")})
    self.assertEqual({key: pin["modem"][key] for key in ("stock_sha256", "service_line_sha256")},
                     {key: base["modem"][key] for key in ("stock_sha256", "service_line_sha256")})
    record = final.record()
    self.assertEqual(pin["modem"]["stock_sha256"], record["stock_modem_sha256"])
    state = fs.load()
    state["manual"]["21"] = pin
    state["system_probe"][final.SYSTEM_HASH_RAW] = record
    fs.validate(state)
    fs.check_activation_probe("21", pin, "21", final.SYSTEM_HASH_RAW, state)
    fs.check_modem_probe(pin["modem"], final.SYSTEM_HASH_RAW, state, "runit", pin["service_frame_sha256"])
    # Not live
    live = json.loads((ROOT / "agnos/pins.json").read_text())
    self.assertNotIn("21", live)
    self.assertNotIn(MODEM_SHA256, json.dumps(live))
    self.assertNotIn("21", fs.load()["manual"])
    self.assertEqual(APN_CANDIDATE.read_text(), json.dumps({"21": pin}, indent=2) + "\n")


class TestApnCandidatePipeline(unittest.TestCase):
  """The variant as the manual 21 pin on comma nightly's tree (test_agnos21_final's fixture), with the new probe."""
  setUpClass = classmethod(hold.TestAgnos21Hold.setUpClass.__func__)
  cli = classmethod(hold.TestAgnos21Hold.cli.__func__)
  variant_many = hold.TestAgnos21Hold.variant_many
  apn_upstream = hold.TestAgnos21Hold.apn_upstream
  modern_fixture = hold.TestAgnos21Hold.modern_fixture
  setUp = hold.TestAgnos21Hold.setUp
  set_base_stock = hold.TestAgnos21Hold.set_base_stock
  follow_upstream = hold.TestAgnos21Hold.follow_upstream
  fetch = hold.TestAgnos21Hold.fetch
  resolve_cli = hold.TestAgnos21Hold.resolve_cli
  gates_cli = hold.TestAgnos21Hold.gates_cli
  networkd_variant = ui_networkd.NetworkdHelpers.networkd_variant
  manual_21 = c0cc.TestNewBasisPipeline.manual_21
  final_upstream = final.TestFinalPipeline.final_upstream

  def test_the_variant_composes_with_every_gate_ok_in_every_mode(self):
    upstream = self.final_upstream()
    self.manual_21(apn_candidate())
    selected = set()
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
        result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, "--tether", "apply", "--apn", "auto",
                                pin_file=pin_file)
        self.assertIn("G3: OK: agnos.py blob matches and launcher patch launcher-wpa3-runit.patch applies\n", result.stdout)
        selected.add(G5_APN.search(result.stdout)[1])
        self.assertIn(G9_APN, result.stdout)
        self.assertIn(G10_APN, result.stdout)
        self.assertNotIn("FAIL", result.stdout + result.stderr)
    self.assertEqual(len(selected), 1)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    flags = {"tether": "apply", "apn": "auto"}
    commit, inputs = compose.compose(self.repo, upstream, resolved, **flags)
    self.assertEqual(compose.compose(self.repo, upstream, resolved, **flags), (commit, inputs))
    self.assertEqual(inputs, compose.compose_inputs(self.repo, upstream, resolved, **flags))
    compose.check_runit_bundle(self.repo, commit, resolved)
    compose.check_modem_bundle(self.repo, commit, resolved, required=True)
    self.assertEqual(compose.git(self.repo, "ls-tree", commit, "--", compose.MODEM_PATH).split()[0], b"100644")
    self.assertEqual(compose.blob(self.repo, commit, compose.MODEM_PATH), MODEM.read_bytes())
    launch_env, launcher = (compose.blob(self.repo, commit, path) for path in ("launch_env.sh", "launch_chffrplus.sh"))
    self.assertEqual(compose.modem_runit_values(launch_env), (STOCK_SHA256, hold.line_sha256("modem"), MODEM_SHA256))
    self.assertNotIn(b"WPA3_MODEM_SERVICE_SHA256", launch_env)
    self.assertNotIn(b"__WPA3_", launch_env + launcher)
    self.assertLess(launcher.index(b"\n  wpa3_networkd_override\n"), launcher.index(b"\n  wpa3_modem_override\n"))
    self.assertLess(launcher.index(b"\n  wpa3_modem_override\n"), launcher.index(b"# Check if AGNOS update is required"))
    message = compose.git(self.repo, "log", "-1", "--format=%B", commit).decode()
    (apn_patch,) = selected
    for line in ("WPA3-AGNOS: agnos-21-wpa3.9", "WPA3-Launcher-Patch: launcher-wpa3-runit.patch",
                 "WPA3-Tethering-Patch: not needed (AGNOS networkd and its iptables rules add the NAT)",
                 f"WPA3-APN-Patch: {apn_patch} applied"):
      self.assertIn(line + "\n", message)
    apn_files = {line.split(" b/")[-1] for line in (ROOT / "patches" / apn_patch).read_text().splitlines() if line.startswith("diff --git ")}
    changed = {path for path in compose.git(self.repo, "diff-tree", "--no-commit-id", "-r", "--name-only", upstream, commit).decode().split()
               if not path.startswith(".github/workflows/")}
    self.assertEqual(changed, WIFI_FIRST_PATHS | {compose.MODEM_PATH} | apn_files)

    # The bundle check tells this override from the first 21 one and from stock
    def changed_tree(files):
      with compose.temporary_index(self.repo, commit) as (env, _):
        for path, (data, mode) in files.items():
          compose.put_blob(self.repo, env, path, data, mode=mode)
        return compose.git(self.repo, "write-tree", env=env).decode().strip()
    for files, reason in (({compose.MODEM_PATH: (modem21.MODEM_21.read_bytes(), "100644")}, "requires the pinned modem override"),
                          ({compose.MODEM_PATH: (STOCK.read_bytes(), "100644")}, "requires the pinned modem override"),
                          ({"launch_env.sh": (launch_env.replace(MODEM_SHA256.encode(), modem21.MODEM_21_SHA256.encode()), "100755")},
                           "composed runit modem launch values differ from pin")):
      with self.subTest(reason=reason, files=sorted(files)), self.assertRaisesRegex(ValueError, reason):
        compose.check_modem_bundle(self.repo, changed_tree(files), resolved, required=True)

    # Both launcher shell tests pass on the launcher as composed
    with tempfile.TemporaryDirectory() as directory:
      path = Path(directory) / "launch_chffrplus.sh"
      path.write_bytes(launcher)
      for test, passed in ((runit.SHELL_TEST, "PASS: wpa3_networkd_override\n"), (runit.MODEM_SHELL_TEST, "PASS: wpa3_modem_override (runit)\n")):
        work = Path(directory) / test.stem
        work.mkdir()
        result = subprocess.run(["bash", str(test), str(path), str(work)], text=True, capture_output=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(passed, result.stdout)

    # --apn off on the same pin ships none of it
    off, _ = compose.compose(self.repo, upstream, resolved, tether="apply")
    self.assertFalse(compose.git(self.repo, "ls-tree", off, "--", compose.MODEM_PATH))
    self.assertNotIn(b"WPA3_MODEM_", compose.blob(self.repo, off, "launch_env.sh"))
    self.assertNotIn(b"function wpa3_modem_override", compose.blob(self.repo, off, "launch_chffrplus.sh"))


if __name__ == "__main__":
  unittest.main()
