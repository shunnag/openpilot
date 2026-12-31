#!/usr/bin/env python3
"""AGNOS 21 (runit), Phase B2: the fork's modem.py override (APN authentication) on stock 21's /usr/comma/modem.py, the
reviewed stock + userspace/modem/agnos-21/modem.patch, and the state reader of launcher-modem-runit.patch."""
import ast
import hashlib
import json
from pathlib import Path
import py_compile
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import compose
import test_agnos21_runit as runit
# Import the module for its TestCase classes: a TestCase class in this module's namespace would run again here.
import test_modem_agnos20 as modem20
from test_modem_agnos20 import MODEM_206, STOCK_206_REFERENCE, STOCK_206_SHA256, _changed, _functions, _self_calls, _touched

ROOT = compose.ROOT
STOCK_21_SHA256 = "0e1746c266dfecc893e43d01e3aefe7adc9d15ff62b841da8e6d8f3b7f27173b"
STOCK_21_REFERENCE = ROOT / "follow/reference/agnos21/modem.py"
MODEM_21 = ROOT / "userspace/modem/agnos-21/modem.py"
MODEM_21_PATCH = ROOT / "userspace/modem/agnos-21/modem.patch"
MODEM_21_SHA256 = "ff4c9fc4cd6d77b28d7a6e4f91eb542f0d7804e7f35d8042e2c9d01e8f6ca233"
# What 20.6's stock had and 21's has not (agnos-builder f46029dac): systemd-resolved, ModemManager, systemctl.
DROPPED = ("resolvectl", "maybe_install_dns", "_has_modem_manager", "ModemManager", "systemctl", "usepeerdns")


def imports(text):
  return sorted(re.findall(r"^(?:import|from) [^\n]+", text, re.M))


class TestModemPort21(unittest.TestCase):
  """The AGNOS 21 override is the 20.6 override plus exactly the stock 20.6 -> 21 change, and stock 21 plus exactly the
  fork's 20.6 change: content identities, not a merge replay."""
  modem_file = MODEM_21
  setUp = modem20.TestModemAuth.setUp
  test_reader_and_validation_match_store = modem20.TestModemAuth.test_reader_and_validation_match_store
  test_secret_never_reaches_argv_log_or_status = modem20.TestModemAuth.test_secret_never_reaches_argv_log_or_status
  test_every_at_command_follows_port_sync = modem20.TestModemPort205.test_every_at_command_follows_port_sync
  test_auth_marker_is_published_before_port_sync = modem20.TestModemPort205.test_auth_marker_is_published_before_port_sync
  test_fork_at_commands_wait_while_initializing_and_not_after = \
    modem20.TestModemPort206.test_fork_at_commands_wait_while_initializing_and_not_after

  def test_files_are_the_pinned_ones(self):
    pins = json.loads((ROOT / "agnos/pins.json").read_text())
    for path, digest in ((STOCK_21_REFERENCE, STOCK_21_SHA256), (MODEM_21, MODEM_21_SHA256),
                         (STOCK_206_REFERENCE, STOCK_206_SHA256), (MODEM_206, pins["20.6"]["modem"]["sha256"])):
      self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, path)
    # The stock reference is the image's /usr/comma/modem.py (the system_probe.py v3 record of system-61269e0a)
    self.assertEqual(json.loads((ROOT / "scripts/fixtures/agnos21-system-probe-v3.json").read_text())["stock_modem_sha256"],
                     STOCK_21_SHA256)
    modem = runit.candidate()["modem"]
    self.assertEqual((modem["path"], modem["sha256"], modem["stock_sha256"], modem["patch"]),
                     (str(MODEM_21.relative_to(ROOT)), MODEM_21_SHA256, STOCK_21_SHA256, str(MODEM_21_PATCH.relative_to(ROOT))))

  def test_fork_delta_and_stock_update_are_both_unchanged(self):
    stock_206, stock_21 = STOCK_206_REFERENCE.read_text(), STOCK_21_REFERENCE.read_text()
    override_206, override_21 = MODEM_206.read_text(), MODEM_21.read_text()
    # The fork's own changes on top of stock are exactly those of the 20.6 override.
    fork_delta = _changed(stock_206, override_206)
    for landmark in ('+      self._at("AT+COPS=0")', "+def _read_auth_store() -> tuple[str, str, str]:", "+def _cleanup_pppd_auth():",
                     compose.MODEM_FORK_MARKER.replace("    ", "+    ", 1)):
      self.assertIn(landmark, fork_delta)
    self.assertEqual(_changed(stock_21, override_21), fork_delta)
    # And the override moved by exactly the stock 20.6 -> 21 change (agnos-builder f46029dac: no systemd-resolved,
    # ModemManager or usepeerdns; DNS for networkd in /dev/shm/modem.dns).
    stock_update = _changed(stock_206, stock_21)
    for landmark in ("+from pathlib import Path", '+DNS_PATH = Path("/dev/shm/modem.dns")', "+    DNS_PATH.unlink(missing_ok=True)",
                     '-    subprocess.run(["sudo", "resolvectl", "revert", "ppp0"], capture_output=True)'):
      self.assertIn(landmark, stock_update)
    self.assertEqual(_changed(override_206, override_21), stock_update)
    # Per function: the fork touches the same functions, and the 20.6 -> 21 override change is confined to stock's.
    self.assertEqual(_touched(MODEM_21, STOCK_21_REFERENCE), _touched(MODEM_206, STOCK_206_REFERENCE))
    self.assertEqual(_touched(MODEM_21, MODEM_206), _touched(STOCK_21_REFERENCE, STOCK_206_REFERENCE))
    self.assertEqual(_touched(STOCK_21_REFERENCE, STOCK_206_REFERENCE),
                     ["Modem._poll_iface", "Modem.run", "Modem.stop", "PPPSession.cleanup_routes", "PPPSession.install_dns"])

  def test_what_20_6_stock_had_and_21_has_not_is_gone(self):
    text = MODEM_21.read_text()
    for word in DROPPED:
      self.assertIn(word, STOCK_206_REFERENCE.read_text(), word)
      self.assertNotIn(word, text, word)
    self.assertIn("self._ppp.install_dns(self._read_cellular_dns())", text)

  def test_stop_and_the_sigterm_handler_are_stock_21s(self):
    stock_source, stock = _functions(STOCK_21_REFERENCE)
    source, override = _functions(MODEM_21)
    for name in ("Modem.stop", "main"):
      self.assertEqual(ast.get_source_segment(source, override[name]), ast.get_source_segment(stock_source, stock[name]), name)
    handler = next(node for node in ast.walk(override["main"]) if isinstance(node, ast.FunctionDef) and node.name == "_sig")
    self.assertEqual([ast.unparse(node) for node in handler.body], ["m.running = False"])
    # stop() ends pppd through PPPSession.kill, which removes the auth file in the override
    self.assertIn("self._ppp.kill()", ast.get_source_segment(source, override["Modem.stop"]))
    self.assertIn("_remove_auth_file", _self_calls(override["PPPSession.kill"]))

  def test_pppd_command_keeps_the_tail_the_auth_file_replaces(self):
    for path in (STOCK_21_REFERENCE, MODEM_21):
      tree = ast.parse(path.read_text())
      node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "PPPD_CMD")
      command = eval(compile(ast.Expression(node.value), str(path), "eval"), {"PPP_PORT": "PORT", "DIAL_CID": 1})
      self.assertEqual(command[-4:], ["user", '""', "password", '""'], path)
      self.assertNotIn("usepeerdns", command)
    self.assertIn('cmd = PPPD_CMD[:-4] + ["file", self._auth_path]', MODEM_21.read_text())

  def test_imports_are_stock_21s_and_the_forks_and_it_compiles(self):
    fork_imports = sorted(set(imports(MODEM_206.read_text())) - set(imports(STOCK_206_REFERENCE.read_text())))
    self.assertEqual(fork_imports, ["from collections import deque", "import csv", "import re"])
    self.assertEqual(imports(MODEM_21.read_text()), sorted(imports(STOCK_21_REFERENCE.read_text()) + fork_imports))
    with tempfile.TemporaryDirectory() as directory:
      py_compile.compile(str(MODEM_21), cfile=str(Path(directory) / "modem.pyc"), doraise=True)
    # python3.12 as on the device, whatever runs this suite
    for python in ("python3.12",):
      result = subprocess.run([python, "-I", "-B", "-c", "import sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec')",
                               str(MODEM_21)], capture_output=True, text=True)
      self.assertEqual(result.returncode, 0, result.stderr)

  def test_no_at_command_while_the_at_lock_is_held(self):
    source, functions = _functions(MODEM_21)
    for name in ("Modem._at", "Modem._sync_ports"):
      self.assertEqual(_self_calls(functions[name]), [], name)
    holders = sorted(name for name, node in functions.items() if "AT_LOCK" in ast.unparse(node))
    self.assertEqual(holders, ["Modem._at", "Modem._sync_ports"])
    self.assertEqual(source.count("fcntl.flock("), 4)
    self.assertNotIn("threading", source)


class TestModemPatch(unittest.TestCase):
  def test_the_override_is_the_reviewed_stock_plus_the_patch(self):
    modem = runit.candidate()["modem"]
    data = MODEM_21.read_bytes()
    self.assertEqual(compose.modem_patched(modem), data)
    self.assertEqual(compose.modem_source(runit.candidate()), data)
    text = MODEM_21_PATCH.read_text()
    self.assertEqual({line.split(" b/")[-1] for line in text.splitlines() if line.startswith("diff --git ")}, {compose.MODEM_PATCH_TARGET})
    self.assertEqual(text.count("\n@@ "), 17)  # the 17 hunks of the 20.6 change
    # The regenerate command in its header gives the patch body
    body = subprocess.run(["diff", "-u", "--label", "a/" + compose.MODEM_PATCH_TARGET, "--label", "b/" + compose.MODEM_PATCH_TARGET,
                           str(STOCK_21_REFERENCE), str(MODEM_21)], capture_output=True, text=True).stdout
    self.assertTrue(text.endswith("diff --git a/{0} b/{0}\n".format(compose.MODEM_PATCH_TARGET) + body))

  def test_modem_source_refuses(self):
    pin = runit.candidate()
    data = MODEM_21.read_bytes()
    with self.assertRaisesRegex(ValueError, "SHA-256 differs from pin"):
      compose.modem_source({**pin, "modem": {**pin["modem"], "sha256": "0" * 64}})
    with self.assertRaisesRegex(ValueError, "no reviewed stock modem.py with SHA-256 eeee"):
      compose.modem_source({**pin, "modem": {**pin["modem"], "stock_sha256": "e" * 64}})
    with self.assertRaisesRegex(ValueError, "missing modem.patch"):
      compose.modem_source({**pin, "modem": {key: value for key, value in pin["modem"].items() if key != "patch"}})
    # On systemd the same file is refused: no "patch" key there, and pathlib is only in the runit allowlist
    systemd = {**pin, "init": "systemd", "modem": {**{k: v for k, v in pin["modem"].items() if k not in ("patch", "service_line_sha256")},
                                                    "service_sha256": "1" * 64}}
    with self.assertRaisesRegex(ValueError, "modem import outside stdlib allowlist: pathlib"):
      compose.modem_source(systemd)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    marker = (compose.MODEM_FORK_MARKER + "\n").encode()
    for body, reason in ((data.replace(b"import os\n", b"import os\nimport requests\n", 1), "outside stdlib allowlist: requests"),
                         (data.replace(marker, b""), "lacks the fork_apn_auth marker line"),
                         (data.replace(marker, marker.replace(b"    ", b"     ", 1)), "lacks the fork_apn_auth marker line")):
      with self.subTest(reason=reason), tempfile.NamedTemporaryFile(dir=ROOT / ".tmp", suffix=".py") as handle:
        handle.write(body)
        handle.flush()
        changed = {**pin, "modem": {**pin["modem"], "path": str(Path(handle.name).relative_to(ROOT)),
                                    "sha256": hashlib.sha256(body).hexdigest()}}
        with self.assertRaisesRegex(ValueError, "is not the reviewed stock 0e1746c26 \\+ modem.patch"):
          compose.modem_source(changed)
        with patch("compose.modem_patched", return_value=body), self.assertRaisesRegex(ValueError, reason):
          compose.modem_source(changed)


def marker_reader():
  """The python reader of launcher-modem-runit.patch, as the launcher runs it (python -I -c CODE PATH WINDOW)."""
  text = compose.MODEM_RUNIT_LAUNCHER_PATCH.read_text()
  first, *rest = re.search(r"^\+  local marker_check='(.*?)'\n", text, re.M | re.S)[1].split("\n")
  return "\n".join([first] + [line.removeprefix("+") for line in rest])


class TestLauncherStateReader(unittest.TestCase):
  def read(self, path, window, writer=None):
    start = time.monotonic()
    process = subprocess.Popen([sys.executable, "-I", "-c", marker_reader(), str(path), str(window)])
    if writer:
      writer()
    return process.wait(timeout=30), time.monotonic() - start

  def test_exit_codes(self):
    with tempfile.TemporaryDirectory() as directory:
      state = Path(directory) / "modem"
      self.assertEqual(self.read(state, 0.5)[0], 2)  # no state at all
      state.write_text("{not json")
      self.assertEqual(self.read(state, 0.5)[0], 2)
      state.write_text(json.dumps({"state": "INITIALIZING"}))  # stock's state: no marker
      self.assertEqual(self.read(state, 0.5)[0], 1)
      state.write_text(json.dumps({"state": "INITIALIZING", "fork_apn_auth": "maybe"}))
      self.assertEqual(self.read(state, 0.5)[0], 1)
      for auth in ("none", "pap", "chap"):
        state.write_text(json.dumps({"state": "INITIALIZING", "fork_apn_auth": auth}))
        rc, took = self.read(state, 20)
        self.assertEqual(rc, 0)
        self.assertLess(took, 5)  # at once, not at the end of the window
      # A stale stock state, then the override's first publish (os.replace) within the window
      state.write_text(json.dumps({"state": "CONNECTED"}))

      def publish():
        time.sleep(0.6)
        new = Path(directory) / "new"
        new.write_text(json.dumps({"state": "INITIALIZING", "fork_apn_auth": "none"}))
        new.replace(state)
      rc, took = self.read(state, 20, publish)
      self.assertEqual(rc, 0)
      self.assertLess(took, 10)


if __name__ == "__main__":
  unittest.main()
