#!/usr/bin/env python3
"""AGNOS 21 (runit), Phase B1: the fork's copy of /usr/comma/networkd.py (the reviewed stock plus
userspace/networkd/agnos-21/networkd.patch), the UI marker form stacked on the networkd UI form, the runit launcher form
and the first candidate pin (f46029dac's image; scripts/fixtures/agnos-21-runit-61269e0a.json since the AGNOS 21 release
candidate replaced it in follow/candidates/), composed end to end on a tree with upstream ea07984c1's launcher files."""
from collections import Counter
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import py_compile
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compose
import follow_publish
import follow_state as fs
import test_agnos20_follow as follow20
import test_agnos21_hold as hold
import test_ui_networkd as ui_networkd

ROOT = compose.ROOT
CANDIDATE = ROOT / "scripts/fixtures/agnos-21-runit-61269e0a.json"  # the first candidate (f46029dac's image), kept as a fixture
OVERRIDE = ROOT / "userspace/networkd/agnos-21/networkd.py"
OVERRIDE_PATCH = ROOT / "userspace/networkd/agnos-21/networkd.patch"
REFERENCE = ROOT / "follow/reference/agnos21/networkd.py"
OVERRIDE_SHA256 = "807c411d2d75458af3cbe3746213c5bfdf668d743d60ddda9add8fb6a0287a2f"
# launch_chffrplus.sh, launch_env.sh and openpilot/system/updated/updated.py of upstream ea07984c1 (AGNOS 21), verbatim.
EA = ROOT / "scripts/fixtures/openpilot-ea07984c1"
EA_BLOBS = {"launch_chffrplus.sh": "feb3b628b6f07db2242ccc3e577a72f9fea68331",
            "launch_env.sh": "d6bd4d702624195be844cf334b14df4ed63c95e5",
            "openpilot/system/updated/updated.py": "1bf35161ed7c357859503dee1ebd07ac009b1342"}
SHELL_TEST = ROOT / "scripts/test_wpa3_networkd_override.sh"
MODEM_SHELL_TEST = ROOT / "scripts/test_wpa3_modem_override_runit.sh"
MODEM_OVERRIDE = ROOT / "userspace/modem/agnos-21/modem.py"
MODEM_OVERRIDE_SHA256 = "ff4c9fc4cd6d77b28d7a6e4f91eb542f0d7804e7f35d8042e2c9d01e8f6ca233"
WIFI = "openpilot/system/ui/lib/wifi_manager.py"
# Everything the AGNOS patch adds beyond the networkd.py part of ui-wpa3-networkd.patch: the runit changes to the carried
# logic (a fallback marker the launcher reads, and the marker in the state networkd sends).
RUNIT_ADDED = [
  'SUPPLICANT_FALLBACK = "/run/wpa3/supplicant_fallback"  # ours went back to stock in this boot: the launcher binds it no more until the next',
  '',
  '',
  'def mark_supplicant_fallback(digest: str):',
  '  try:',
  '    os.makedirs(os.path.dirname(SUPPLICANT_FALLBACK), mode=0o755, exist_ok=True)',
  '    Path(SUPPLICANT_FALLBACK).write_text(f"{digest}\\n")',
  '  except OSError as e:',
  '    log.warning("couldn\'t mark the wpa_supplicant fallback: %r", e)  # then a launcher run in this boot may bind it again',
  '        mark_supplicant_fallback(digest)',
  '    state["wpa3_sae"] = True  # the WPA3 fork\'s networkd: its launcher checks that this one runs, and its UI offers WPA3-only networks only then',
]
G10_RUNIT = ("G10: OK: AGNOS 21 image runs runit (probe v3); launcher-wpa3-runit.patch for runit; SAE change in "
             "wpa3/networkd.py 807c411d2 = reviewed stock 52422cbb4 + networkd.patch, launcher row for it, "
             "ui-wpa3-networkd-marker.patch stacked\n")
# --apn auto with the candidate's modem override adds the runit modem launcher form
G10_RUNIT_MODEM = G10_RUNIT.replace("launcher-wpa3-runit.patch for runit", "launcher-wpa3-runit.patch, launcher-modem-runit.patch for runit")
G9_RUNIT_MODEM = ("G9: OK: AGNOS 21 APN UI, stdlib modem override wpa3/modem.py ff4c9fc4c = reviewed stock 0e1746c26 + "
                  "modem.patch, and launcher-modem-runit.patch verified\n")


def candidate():
  return json.loads(CANDIDATE.read_text())["21"]


def patch_lines(path, target):
  """The added and removed lines of one file in a patch."""
  added, removed, current = [], [], None
  for line in path.read_text().splitlines():
    if line.startswith("diff --git "):
      current = line.split(" b/")[-1]
    elif current == target and not line.startswith(("+++", "---")) and line[:1] in "+-":
      (added if line[0] == "+" else removed).append(line[1:])
  return added, removed


def load_override():
  spec = importlib.util.spec_from_file_location("agnos21_networkd", OVERRIDE)
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


class TestNetworkdOverride(unittest.TestCase):
  def test_candidate_pin_matches_the_probed_image(self):
    pin = candidate()
    compose.validate_pin("21", pin)
    record = hold.fixture_record()
    self.assertEqual(hashlib.sha256(REFERENCE.read_bytes()).hexdigest(), hold.NETWORKD_STOCK)
    self.assertEqual(pin["networkd"], {"path": "userspace/networkd/agnos-21/networkd.py", "sha256": OVERRIDE_SHA256,
                                       "stock_sha256": record["stock_networkd_sha256"],
                                       "patch": "userspace/networkd/agnos-21/networkd.patch",
                                       "service_line_sha256": hold.line_sha256("networkd")})
    self.assertEqual(pin["modem"], {"path": "userspace/modem/agnos-21/modem.py", "sha256": MODEM_OVERRIDE_SHA256,
                                    "stock_sha256": record["stock_modem_sha256"],
                                    "patch": "userspace/modem/agnos-21/modem.patch",
                                    "service_line_sha256": hold.line_sha256("modem")})
    self.assertEqual(compose.modem_source(pin), MODEM_OVERRIDE.read_bytes())
    self.assertEqual((pin["init"], pin["service_frame_sha256"]), (record["init"], record["service_frame_sha256"]))
    self.assertEqual(pin["derived_from"]["system_hash_raw"], json.loads(hold.FIXTURE.read_text())["hash_raw"])
    # The follow state takes it beside the reviewed pins, with the probe of its system image.
    state = fs.load()
    state["manual"]["21"] = pin
    state["system_probe"][pin["derived_from"]["system_hash_raw"]] = record
    fs.validate(state)
    fs.check_activation_probe("21", pin, "21", pin["derived_from"]["system_hash_raw"], state)

  def test_override_is_the_reviewed_stock_plus_the_patch(self):
    networkd = candidate()["networkd"]
    data = OVERRIDE.read_bytes()
    self.assertEqual(hashlib.sha256(data).hexdigest(), OVERRIDE_SHA256)
    self.assertEqual(compose.networkd_patched(networkd), data)
    self.assertEqual(compose.networkd_source(candidate()), data)
    self.assertEqual({line.split(" b/")[-1] for line in OVERRIDE_PATCH.read_text().splitlines() if line.startswith("diff --git ")},
                     {compose.NETWORKD_PATCH_TARGET})

  def test_the_carried_hunks_change_only_where_runit_needs_it(self):
    carried, carried_removed = patch_lines(compose.UI_NETWORKD_PATCH, compose.NETWORKD_PATH)
    added, removed = patch_lines(OVERRIDE_PATCH, compose.NETWORKD_PATCH_TARGET)
    self.assertEqual(Counter(removed), Counter(carried_removed))
    self.assertEqual(Counter(carried) - Counter(added), Counter())
    self.assertEqual(Counter(added) - Counter(carried), Counter(RUNIT_ADDED))

  def test_override_compiles_and_imports_the_stdlib_only(self):
    with tempfile.TemporaryDirectory() as directory:
      py_compile.compile(str(OVERRIDE), cfile=str(Path(directory) / "networkd.pyc"), doraise=True)
    # The same import set as the stock copy.
    imports = lambda data: sorted(re.findall(r"^(?:import|from) [^\n]+", data, re.M))
    self.assertEqual(imports(OVERRIDE.read_text()), imports(REFERENCE.read_text()))

  def test_networkd_source_refuses(self):
    pin = candidate()
    data = OVERRIDE.read_bytes()
    for networkd, reason in ((None, "needs a networkd override"),
                             ({"override": "none", "stock_sha256": hold.NETWORKD_STOCK}, "needs a networkd override"),
                             ({**pin["networkd"], "sha256": "0" * 64}, "SHA-256 differs from pin"),
                             ({**pin["networkd"], "stock_sha256": "e" * 64}, "no reviewed stock networkd.py"),
                             ({**pin["networkd"], "path": "userspace/networkd/agnos-21/missing.py"}, "missing.py")):
      broken = {key: value for key, value in pin.items() if key != "networkd"}
      if networkd is not None:
        broken["networkd"] = networkd
      with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
        compose.networkd_source(broken)
    (ROOT / ".tmp").mkdir(exist_ok=True)
    marker = compose.NETWORKD_FORK_MARKER.encode()
    line = next(l for l in data.splitlines(keepends=True) if l.startswith(marker))
    for body, reason in ((data.replace(b"import os\n", b"import os\nimport requests\n", 1), "outside stdlib allowlist: requests"),
                         (data.replace(line, b""), re.escape('lacks state["wpa3_sae"] = True')),
                         (data.replace(line, marker + b"  # x\n" + line), None),
                         (data.replace(b'"key_mgmt": "SAE"', b'"key_mgmt": "WPA-PSK"'), 'lacks "key_mgmt": "SAE"')):
      with self.subTest(reason=reason), tempfile.NamedTemporaryFile(dir=ROOT / ".tmp", suffix=".py") as handle:
        handle.write(body)
        handle.flush()
        changed = {**pin, "networkd": {**pin["networkd"], "path": str(Path(handle.name).relative_to(ROOT)),
                                       "sha256": hashlib.sha256(body).hexdigest()}}
        with self.assertRaisesRegex(ValueError, "is not the reviewed stock 52422cbb4 \\+ networkd.patch"):
          compose.networkd_source(changed)
        with patch("compose.networkd_patched", return_value=body):
          if reason is None:
            self.assertEqual(compose.networkd_source(changed), body)
          else:
            with self.assertRaisesRegex(ValueError, reason):
              compose.networkd_source(changed)

  def test_marks_its_state_and_the_supplicant_fallback(self):
    module = load_override()
    networkd = module.Networkd.__new__(module.Networkd)
    sent = []

    class Client:
      send = staticmethod(sent.append)

    networkd.__dict__.update(ssid="home", ip="", metered=False, networks=[], saved=set(), wrong_password=None, hotspot=None,
                             hotspot_password="", clients={Client(): SimpleNamespace(seen=0, sent=None)})
    networkd.publish()
    self.assertIs(json.loads(sent[0])["wpa3_sae"], True)
    with tempfile.TemporaryDirectory() as directory:
      fallback = Path(directory) / "wpa3/supplicant_fallback"
      with patch.object(module, "SUPPLICANT_FALLBACK", str(fallback)):
        module.mark_supplicant_fallback("a" * 64)
      self.assertEqual(fallback.read_text(), "a" * 64 + "\n")
      self.assertEqual(oct(fallback.parent.stat().st_mode & 0o777), oct(0o755 & ~current_umask()))
      # A failed write is logged, never raised: networkd keeps running on the stock binary.
      blocked = Path(directory) / "file"
      blocked.write_text("")
      with patch.object(module, "SUPPLICANT_FALLBACK", str(blocked / "x/supplicant_fallback")), \
           self.assertLogs(module.log, "WARNING") as logs:
        module.mark_supplicant_fallback("b" * 64)
      self.assertIn("couldn't mark the wpa_supplicant fallback", logs.output[0])


def current_umask():
  mask = os.umask(0)
  os.umask(mask)
  return mask


class TestUiMarker(unittest.TestCase):
  """The networkd UI form alone offers WPA3-only networks under any networkd. Under stock /usr/comma/networkd.py (WPA-PSK
  only) that is wrong, so on runit the marker form is stacked: WPA3-only networks only while the fork's networkd runs."""

  def tree(self, directory, ui_patches, networkd=None, test_from_marker=False):
    root = Path(directory)
    for path, name in ((compose.NETWORKD_PATH, "networkd.py"), (WIFI, "wifi_manager.py")):
      (root / path).parent.mkdir(parents=True, exist_ok=True)
      (root / path).write_bytes((ui_networkd.FIXTURE / name).read_bytes())
    (root / "openpilot/__init__.py").write_text("")
    git = lambda *args: subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=root, check=True, capture_output=True)
    git("init", "-q")
    for ui_patch in ui_patches:
      git("apply", str(ui_patch))
    if test_from_marker:
      git("apply", f"--include={ui_networkd.NETWORKD_TEST}", str(compose.UI_NETWORKD_MARKER_PATCH))
    if networkd is not None:
      (root / compose.NETWORKD_PATH).write_bytes(networkd)
    return root

  def run_tests(self, root, *names):
    names = names or (ui_networkd.NETWORKD_TEST.removesuffix(".py").replace("/", "."),)
    return subprocess.run([sys.executable, "-B", "-m", "unittest", *names], cwd=root, text=True, capture_output=True,
                          env={key: value for key, value in os.environ.items() if not key.startswith("PYTHON")})

  def test_the_openpilot_networkd_tests_pass_on_the_agnos_copy(self):
    stacked = (compose.UI_NETWORKD_PATCH, compose.UI_NETWORKD_MARKER_PATCH)
    for networkd in (None, OVERRIDE.read_bytes()):
      with self.subTest(agnos=networkd is not None), tempfile.TemporaryDirectory() as directory:
        result = self.run_tests(self.tree(directory, stacked, networkd))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stderr, r"Ran [0-9]+ tests in .*\n\nOK")

  def test_without_the_marker_form_stock_networkd_gets_wpa3_only_networks(self):
    name = "openpilot.system.tests.test_networkd_wpa3.TestSaeCapability.test_only_while_the_forks_networkd_runs"
    with tempfile.TemporaryDirectory() as directory:
      root = self.tree(directory, (compose.UI_NETWORKD_PATCH,), test_from_marker=True)
      result = self.run_tests(root, name)
      self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
      self.assertIn("FAILED (failures=", result.stderr)
    with tempfile.TemporaryDirectory() as directory:
      root = self.tree(directory, (compose.UI_NETWORKD_PATCH, compose.UI_NETWORKD_MARKER_PATCH))
      result = self.run_tests(root, name)
      self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

  def test_marker_form_paths_and_author(self):
    data = compose.UI_NETWORKD_MARKER_PATCH.read_bytes()
    self.assertTrue(data.startswith(b"From "))
    self.assertIn(b"\nFrom: shunnag <5158650+shunnag@users.noreply.github.com>\n", data)
    self.assertEqual(ui_networkd.patch_paths(data), {WIFI, ui_networkd.NETWORKD_TEST})


# The real override, with only the system stubbed (paths, wlan0 as the one interface, its flags, chown) and its two slow
# calls: "wpa_supplicant -B" that fails after 3 s (slow-start), or a control socket that takes its whole 5 s timeout
# (hanging-ctrl). Each step then blocks that long before publish(), and a new client is served one step after it was
# accepted. argv: the override, a scratch directory, the mode.
SLOW_NETWORKD = '''
import importlib.util, pathlib, shutil, socket, sys, time
override, tmp, mode = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
try:
  socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET).close()
except OSError:  # macOS has no AF_UNIX SOCK_SEQPACKET: the same server over a stream socket, as the reader uses here
  socket.SOCK_SEQPACKET = socket.SOCK_STREAM
spec = importlib.util.spec_from_file_location("networkd", override)
nd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nd)
nd.RUN = tmp / "run"
nd.SOCKET, nd.RESOLV_CONF = nd.RUN / "socket", nd.RUN / "resolv.conf"
nd.CELLULAR_DNS, nd.NETPLAN, nd.NETPLAN_KEYFILES = tmp / "modem.dns", tmp / "netplan", tmp / "nm"
nd.KEYFILE_DIR, nd.CTRL_PATH = str(tmp / "keyfiles"), str(tmp / "ctrl")
nd.SUPPLICANT_FAILED, nd.SUPPLICANT_FALLBACK, nd.MOUNTINFO = str(tmp / "failed"), str(tmp / "fallback"), str(tmp / "mountinfo")
pathlib.Path(nd.MOUNTINFO).write_text("")
shutil.chown = lambda *args, **kwargs: None
socket.if_nameindex = lambda: [(3, "wlan0")]
class SysPath(type(pathlib.Path())):
  def read_text(self, *args, **kwargs):
    return "0x1003\\n" if str(self) == "/sys/class/net/wlan0/flags" else super().read_text(*args, **kwargs)
nd.Path = SysPath
def run(*cmd, may_fail=False):
  if cmd[0] == "wpa_supplicant":
    if mode == "slow-start":
      time.sleep(3)
      return False
    return True
  return cmd[0] != "pgrep"  # nothing else blocks, and no wpa_supplicant stays
nd.run = run
class WpaCtrl:
  def __init__(self):
    if mode == "hanging-ctrl":
      time.sleep(5)
      raise TimeoutError("timed out")  # recv after settimeout(5)
    raise FileNotFoundError(nd.CTRL_PATH)  # it did not start
nd.WpaCtrl = WpaCtrl
nd.main()
'''


class TestLauncherMarkerCheck(unittest.TestCase):
  """The launcher's reader of the state networkd sends on /run/networkd/socket (python3 -I -c CODE SOCKET WINDOW): one
  connection until the first message or the end of the window; again only when refused, missing or closed."""

  @classmethod
  def setUpClass(cls):
    text = "\n".join(line[1:] for line in compose.LAUNCHER_RUNIT_PATCH.read_text().splitlines() if line.startswith("+"))
    cls.snippet = re.search(r"local marker_check='([^']*)'", text)[1]
    try:
      socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET).close()
      cls.kind = socket.SOCK_SEQPACKET
    except OSError:  # macOS has no AF_UNIX SOCK_SEQPACKET: the same check over a stream socket
      cls.kind = socket.SOCK_STREAM
      cls.snippet = cls.snippet.replace("socket.SOCK_SEQPACKET", "socket.SOCK_STREAM")

  def read(self, path, window):
    start = time.monotonic()
    result = subprocess.run([sys.executable, "-I", "-c", self.snippet, path, str(window)], capture_output=True,
                            timeout=window + 20)
    return result.returncode, time.monotonic() - start

  def check(self, answers, window=3, listen_after=0.0):
    """A server that answers its connections in turn: each answer is (delay, payload or None to hang up without one).
    The reader's exit code, its time and how many connections the server took."""
    accepted, done = [], threading.Event()
    with tempfile.TemporaryDirectory(prefix="m") as directory:
      path = os.path.join(directory, "s")
      server = socket.socket(socket.AF_UNIX, self.kind)

      def serve():
        if done.wait(listen_after):
          return
        server.bind(path)
        server.listen(1)
        for delay, payload in answers:
          try:
            client, _ = server.accept()
            accepted.append(client)
            if done.wait(delay):
              return
            if payload is None:
              client.close()
              continue
            client.send(payload)
            client.recv(1)  # until the reader hangs up
          except OSError:  # the test is over
            return

      thread = threading.Thread(target=serve, daemon=True)
      thread.start()
      try:
        code, elapsed = self.read(path, window)
      finally:
        done.set()
        server.close()
        thread.join(5)
        for client in accepted:
          client.close()
    return code, elapsed, len(accepted)

  def test_only_the_forks_state_passes(self):
    fork = json.dumps({"ssid": "x", "wpa3_sae": True, "seen": 0}).encode()
    self.assertEqual(self.check([(0, fork)])[0], 0)
    for state in ({"ssid": "x"}, {"wpa3_sae": False}, {"wpa3_sae": "true"}, {"wpa3_sae": 1}, {"wpa3_sae": None}, [True]):
      with self.subTest(state=state):
        self.assertEqual(self.check([(0, json.dumps(state).encode())])[0], 1)
    self.assertEqual(self.check([(0, b"not json")])[0], 1)

  def test_a_silent_networkd_times_out(self):
    code, elapsed, connections = self.check([(30, b"{}")], window=2)
    self.assertEqual((code, connections), (2, 1))
    self.assertGreaterEqual(elapsed, 1.9)
    with tempfile.TemporaryDirectory(prefix="m") as directory:  # no socket at all
      code, elapsed = self.read(os.path.join(directory, "s"), 2)
    self.assertEqual(code, 2)
    self.assertGreaterEqual(elapsed, 1.9)

  def test_one_connection_waits_for_a_slow_step(self):
    # networkd answers 4.5 s after it took the connection (more than B1's 3 s per try): one connection, the fork's state
    fork = json.dumps({"wpa3_sae": True}).encode()
    code, elapsed, connections = self.check([(4.5, fork)], window=8)
    self.assertEqual((code, connections), (0, 1))
    self.assertGreaterEqual(elapsed, 4.4)

  def test_it_connects_again_when_refused_missing_or_closed(self):
    # no socket for 1 s, then a networkd that hangs up without a state (it went away), then one that answers
    fork = json.dumps({"wpa3_sae": True}).encode()
    code, _, connections = self.check([(0.3, None), (0.3, fork)], window=8, listen_after=1.0)
    self.assertEqual((code, connections), (0, 2))

  def test_the_real_override_answers_within_the_window_while_wifi_is_slow(self):
    # The review's case: each step of the real override blocks on wpa_supplicant for 3 s or 5 s. Started at the
    # restart, the launcher's reader sees the fork's state well within its 20 s.
    for mode, slow in (("slow-start", 3), ("hanging-ctrl", 5)):
      with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="n") as directory:
        networkd = subprocess.Popen([sys.executable, "-I", "-B", "-c", SLOW_NETWORKD, str(OVERRIDE), directory, mode],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
          code, elapsed = self.read(os.path.join(directory, "run/socket"), 20)
        finally:
          networkd.kill()
          _, stderr = networkd.communicate()
        self.assertEqual(code, 0, stderr)
        self.assertLess(elapsed, 20)
        self.assertGreater(elapsed, 2 * slow)  # two blocked steps: it really was that slow
        self.assertIn("wpa_supplicant: ", stderr)  # its own warning for each failed start


class TestAutoPinInit(unittest.TestCase):
  def test_auto_pins_name_init_after_208_and_runit_holds(self):
    state = fs.load()
    v2 = state["system_probe"][state["manual"]["20.8"]["derived_from"]["system_hash_raw"]]
    systemd = {**v2, **follow20.SYSTEMD_V3}
    for version in ("20.8", "20.1", "19.10"):
      for record in (None, v2, systemd, hold.fixture_record()):
        self.assertIsNone(follow_publish.auto_pin_init(version, record))
    self.assertEqual(follow_publish.auto_pin_init("21", systemd), "systemd")
    for record, reason in ((None, "no system_probe.py v3 record"), (v2, "no system_probe.py v3 record"),
                           (hold.fixture_record(), "AGNOS 21 runs runit: an automatic pin cannot carry the networkd "
                                                   "override; a manual pin is needed"),
                           ({**systemd, "init": "unknown"}, "AGNOS 21 runs unknown: an automatic pin is only for systemd")):
      with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
        follow_publish.auto_pin_init("21", record)

  def test_an_automatic_runit_pin_is_never_valid(self):
    with self.assertRaisesRegex(ValueError, "an automatic pin cannot be for runit"):
      compose.validate_pin("21", {**candidate(), "auto": {}})


class TestRunitCompose(unittest.TestCase):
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

  def runit_upstream(self):
    """An AGNOS 21 fixture: the 20.8 manifest with the 21 system, ea07984c1's launcher files and #39719's networkd UI."""
    upstream = self.follow_upstream("21", self.base, "20.8")
    with compose.temporary_index(self.repo, upstream) as (env, _):
      for path in EA_BLOBS:  # all three are 100755 upstream
        compose.put_blob(self.repo, env, path, (EA / Path(path).name).read_bytes(), mode="100755")
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
      upstream = compose.git(self.repo, "commit-tree", tree, data=b"AGNOS 21 launcher\n", env=self.identity).decode().strip()
    return self.networkd_variant(upstream)

  def manual_21(self, **changes):
    """The candidate pin with the fixture's stock provenance, as a manual pin with the 21 probe in the follow state."""
    pin = candidate()
    pin["derived_from"].update(boot_hash_raw=hashlib.sha256(self.base).hexdigest(), boot_url=follow20.upstream_url("21"),
                               system_hash_raw=self.system_hash, agnos_py_blob=self.agnos_py)
    pin.update(changes)
    pin = {key: value for key, value in pin.items() if value is not None}
    self.state["manual"]["21"] = pin
    self.state["system_probe"][self.system_hash] = hold.fixture_record()
    return pin

  def test_fixture_is_upstream(self):
    for path, oid in EA_BLOBS.items():
      self.assertEqual(compose.git(self.repo, "hash-object", str(EA / Path(path).name)).decode().strip(), oid, path)

  def test_launcher_form_is_chosen_by_init(self):
    upstream = self.runit_upstream()
    self.assertEqual(compose.select_launcher_patch(self.repo, upstream, "runit"), compose.LAUNCHER_RUNIT_PATCH)
    # The systemd form fits ea07984c1 too: only the pin's init system decides.
    self.assertEqual(compose.select_launcher_patch(self.repo, upstream).name, "launcher-wpa3-noperm.patch")
    with self.assertRaisesRegex(ValueError, "no launcher patch applies: launcher-wpa3-runit.patch"):
      compose.select_launcher_patch(self.repo, self.modern_upstream, "runit")

  def test_candidate_pin_composes_with_every_gate_ok_in_every_mode(self):
    upstream = self.runit_upstream()
    self.manual_21()
    # --apn auto, and the defaults. --tether apply holds on this pin, whatever the tree: a runit image runs the pin's
    # networkd, and this override adds its own iptables rules instead of the reviewed AGNOS NAT lines.
    g9 = {"auto": G9_RUNIT_MODEM, "off": "G9: OK: no unbundled AGNOS-20 APN UI\n"}
    g10 = {"auto": G10_RUNIT_MODEM, "off": G10_RUNIT}
    for mode in fs.MODES:
      with self.subTest(mode=mode, tether="apply"):
        rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
        result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, "--tether", "apply", "--apn", "auto",
                                pin_file=pin_file, check=False)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("G5: FAIL: the pinned AGNOS networkd override's hotspot NAT is not the reviewed one", result.stdout + result.stderr)
      for apn, flags in (("auto", ("--apn", "auto")), ("off", ())):
        with self.subTest(mode=mode, apn=apn):
          rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
          self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
          result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, *flags, pin_file=pin_file)
          self.assertIn("G3: OK: agnos.py blob matches and launcher patch launcher-wpa3-runit.patch applies\n", result.stdout)
          self.assertIn("G5: OK: UI patch ui-wpa3-networkd.patch with ui-wpa3-networkd-marker.patch applies cleanly\n", result.stdout)
          self.assertIn(g9[apn], result.stdout)
          self.assertIn(g10[apn], result.stdout)
          self.assertNotIn("FAIL", result.stdout + result.stderr)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    commit_auto, inputs_auto = compose.compose(self.repo, upstream, resolved, apn="auto")
    self.assertEqual(inputs_auto, compose.compose_inputs(self.repo, upstream, resolved, apn="auto"))
    compose.check_runit_bundle(self.repo, commit_auto, resolved)
    compose.check_modem_bundle(self.repo, commit_auto, resolved, required=True)
    # The modem override as the pin says, its launcher values, and the launcher passes both shell tests as composed
    self.assertEqual(compose.git(self.repo, "ls-tree", commit_auto, "--", compose.MODEM_PATH).split()[0], b"100644")
    self.assertEqual(compose.blob(self.repo, commit_auto, compose.MODEM_PATH), MODEM_OVERRIDE.read_bytes())
    modem = resolved["pin"]["modem"]
    self.assertEqual(compose.modem_runit_values(compose.blob(self.repo, commit_auto, "launch_env.sh")),
                     (modem["stock_sha256"], modem["service_line_sha256"], modem["sha256"]))
    launcher_auto = compose.blob(self.repo, commit_auto, "launch_chffrplus.sh")
    self.assertIn(b"\n  wpa3_networkd_override\n", launcher_auto)
    self.assertLess(launcher_auto.index(b"\n  wpa3_modem_override\n"), launcher_auto.index(b"# Check if AGNOS update is required"))
    self.assertNotIn(b"WPA3_MODEM_SERVICE_SHA256", compose.blob(self.repo, commit_auto, "launch_env.sh"))
    message = compose.git(self.repo, "log", "-1", "--format=%B", commit_auto).decode()
    self.assertRegex(message, r"WPA3-APN-Patch: apn-auth-nightly-agnos20(-nb)?\.patch applied\n")
    with tempfile.TemporaryDirectory() as directory:
      launcher = Path(directory) / "launch_chffrplus.sh"
      launcher.write_bytes(launcher_auto)
      for test, passed in ((SHELL_TEST, "PASS: wpa3_networkd_override\n"), (MODEM_SHELL_TEST, "PASS: wpa3_modem_override (runit)\n")):
        work = Path(directory) / test.stem
        work.mkdir()
        result = subprocess.run(["bash", str(test), str(launcher), str(work)], text=True, capture_output=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(passed, result.stdout)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    commit, inputs = compose.compose(self.repo, upstream, resolved)
    self.assertEqual(compose.compose(self.repo, upstream, resolved), (commit, inputs))
    self.assertEqual(inputs, compose.compose_inputs(self.repo, upstream, resolved))
    pin = resolved["pin"]
    self.assertEqual(compose.git(self.repo, "ls-tree", commit, "--", compose.NETWORKD_OVERRIDE_PATH).split()[0], b"100644")
    self.assertEqual(compose.blob(self.repo, commit, compose.NETWORKD_OVERRIDE_PATH), OVERRIDE.read_bytes())
    launch_env = compose.blob(self.repo, commit, "launch_env.sh")
    self.assertEqual(compose.runit_values(launch_env),
                     ("runit", f"{hold.NETWORKD_STOCK}:wpa3/networkd.py:{OVERRIDE_SHA256}:{hold.line_sha256('networkd')}",
                      pin["wpa_supplicant"]["sha256"]))
    self.assertNotIn(b"WPA3_MODEM_", launch_env)
    self.assertFalse(compose.git(self.repo, "ls-tree", commit, "--", compose.MODEM_PATH))
    self.assertIn(b'state.get("wpa3_sae") is True', compose.blob(self.repo, commit, WIFI))
    message = compose.git(self.repo, "log", "-1", "--format=%B", commit).decode()
    self.assertIn("WPA3-Launcher-Patch: launcher-wpa3-runit.patch\n", message)
    compose.check_runit_bundle(self.repo, commit, resolved)
    # The launcher as composed passes the launcher's own shell test.
    with tempfile.TemporaryDirectory() as directory:
      launcher = Path(directory) / "launch_chffrplus.sh"
      launcher.write_bytes(compose.blob(self.repo, commit, "launch_chffrplus.sh"))
      (Path(directory) / "work").mkdir()
      result = subprocess.run(["bash", str(SHELL_TEST), str(launcher), str(Path(directory) / "work")],
                              text=True, capture_output=True, timeout=300)
      self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
      self.assertIn("PASS: wpa3_networkd_override\n", result.stdout)
    self.composed = (upstream, commit, resolved)

  def test_no_degraded_build(self):
    upstream = self.runit_upstream()
    for networkd in ("absent", {"override": "none", "stock_sha256": hold.NETWORKD_STOCK}):
      self.manual_21(networkd=None if networkd == "absent" else networkd)
      for mode in fs.MODES:
        with self.subTest(networkd=networkd, mode=mode):
          rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
          self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
          result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, pin_file=pin_file, check=False)
          self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
          self.assertTrue(result.stderr.startswith("G10: FAIL: pin agnos-20.8-wpa3.8 is for runit but ships no networkd "
                                                   "override"), result.stderr)
          self.assertNotIn("G10: OK", result.stdout)
      with self.subTest(networkd=networkd, step="compose"), self.assertRaisesRegex(ValueError, "needs a networkd override"):
        compose.compose(self.repo, upstream, compose.load_pin(self.repo, upstream, pin_file))

  def test_check_runit_bundle_refuses_other_trees(self):
    upstream = self.runit_upstream()
    self.manual_21()
    _, _, stderr, pin_file = self.resolve_cli("off", upstream)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    commit, _ = compose.compose(self.repo, upstream, resolved)

    def changed(**files):
      with compose.temporary_index(self.repo, commit) as (env, _):
        for path, value in files.items():
          path = path.replace("__", "/").replace("_dot_", ".")
          if value is None:
            compose.git(self.repo, "update-index", "--index-info", data=b"0 " + b"0" * 40 + b"\t" + path.encode() + b"\n", env=env)
          else:
            data, mode = value if isinstance(value, tuple) else (value, "100644")
            compose.put_blob(self.repo, env, path, data, mode=mode)
        return compose.git(self.repo, "write-tree", env=env).decode().strip()

    override = OVERRIDE.read_bytes()
    launch_env = compose.blob(self.repo, commit, "launch_env.sh")
    launcher = compose.blob(self.repo, commit, "launch_chffrplus.sh")
    wifi = compose.blob(self.repo, commit, WIFI)
    row = compose.runit_values(launch_env)[1]
    cases = (
      ({"wpa3__networkd_dot_py": REFERENCE.read_bytes()}, "must be the pinned networkd override with mode 100644"),
      ({"wpa3__networkd_dot_py": (override, "100755")}, "must be the pinned networkd override with mode 100644"),
      ({"wpa3__networkd_dot_py": None}, "must be the pinned networkd override"),
      ({"launch_env_dot_sh": launch_env.replace(row.encode(), b"")}, "composed runit launch values differ from pin"),
      ({"launch_env_dot_sh": launch_env.replace(b'WPA3_INIT="runit"', b'WPA3_INIT=""')}, "launch values differ"),
      ({"launch_env_dot_sh": launch_env + b'export WPA3_INIT="runit"\n'}, "exactly one literal WPA3_INIT"),
      ({"launch_chffrplus_dot_sh": (launcher.replace(b"\n  wpa3_networkd_override\n", b"\n"), "100755")},
       "needs launcher-wpa3-runit.patch"),
      ({"launch_chffrplus_dot_sh": (launcher + b"function wpa3_supplicant_override {\n  true\n}\n", "100755")},
       "without the systemd supplicant override"),
      ({"launch_chffrplus_dot_sh": (launcher.replace(b"wpa3_networkd_status", b"wpa3_status_of_networkd"), "100755")},
       "needs launcher-wpa3-runit.patch as composed"),
      ({"openpilot__system__ui__lib__wifi_manager_dot_py": wifi.replace(b'state.get("wpa3_sae") is True and ', b"")},
       "needs ui-wpa3-networkd-marker.patch as composed"),
    )
    for files, reason in cases:
      with self.subTest(reason=reason, files=sorted(files)), self.assertRaisesRegex(ValueError, reason):
        compose.check_runit_bundle(self.repo, changed(**files), resolved)
    # A tree for systemd carries none of it.
    systemd = {"mode": "pinned", "version": "20.8", "pin": self.real_208}
    compose.check_runit_bundle(self.repo, self.modern_upstream, systemd)
    for files, reason in (({}, "wpa3/networkd.py ships only with a runit pin"),
                          ({"wpa3__networkd_dot_py": None}, "launcher-wpa3-runit.patch ships only with a runit pin"),
                          ({"wpa3__networkd_dot_py": None, "launch_chffrplus_dot_sh": (b"#!/bin/bash\n", "100755")},
                           "launch_env.sh carries runit launcher values")):
      with self.subTest(systemd=reason), self.assertRaisesRegex(ValueError, reason):
        compose.check_runit_bundle(self.repo, changed(**files), systemd)

  def test_runit_modem_bundle_and_a_pin_without_one(self):
    upstream = self.runit_upstream()
    flags = ("--apn", "auto")  # --tether apply holds on this pin's networkd override
    # A runit pin that records no modem override still passes as before: stock modem.py, no APN-auth UI, no wpa3/modem.py
    # and no modem launcher
    self.manual_21(modem={"override": "none", "stock_sha256": hold.MODEM_STOCK, "service_line_sha256": hold.line_sha256("modem")})
    rc, stdout, stderr, pin_file = self.resolve_cli("off", upstream)
    self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
    result = self.gates_cli(upstream, "--skip-download", "--follow-mode", "off", *flags, pin_file=pin_file)
    self.assertIn("G9: OK: AGNOS 21 pins no modem override: no APN-auth UI, wpa3/modem.py or modem launcher "
                  "(launcher-modem-runit.patch ships only with one)\n", result.stdout)
    self.assertIn(G10_RUNIT, result.stdout)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    commit, _ = compose.compose(self.repo, upstream, resolved, apn="auto")
    self.assertNotIn(b"function wpa3_modem_override", compose.blob(self.repo, commit, "launch_chffrplus.sh"))
    self.assertNotIn(b"WPA3_MODEM_", compose.blob(self.repo, commit, "launch_env.sh"))
    for path in (compose.MODEM_PATH, "openpilot/common/hardware/comma/apn_auth_store.py"):
      self.assertFalse(compose.git(self.repo, "ls-tree", commit, "--", path), path)
    self.assertIn("WPA3-APN-Patch: off (AGNOS 21 pins no modem override)\n",
                  compose.git(self.repo, "log", "-1", "--format=%B", commit).decode())

    # With the override, every part of the bundle is checked
    self.manual_21()
    _, _, stderr, pin_file = self.resolve_cli("off", upstream)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    commit, _ = compose.compose(self.repo, upstream, resolved, apn="auto")

    def changed(files, base=commit):
      with compose.temporary_index(self.repo, base) as (env, _):
        for path, (data, mode) in files.items():
          compose.put_blob(self.repo, env, path, data, mode=mode)
        return compose.git(self.repo, "write-tree", env=env).decode().strip()

    override = MODEM_OVERRIDE.read_bytes()
    launch_env = compose.blob(self.repo, commit, "launch_env.sh")
    launcher = compose.blob(self.repo, commit, "launch_chffrplus.sh")
    systemd_function = b"function wpa3_modem_override {\n  true\n}\n"
    tampered = launcher.replace(b"wpa3_modem_status", b"wpa3_status_of_modem")
    for files, error, reason in (
      ({compose.MODEM_PATH: ((ROOT / "follow/reference/agnos21/modem.py").read_bytes(), "100644")},
       ValueError, "requires the pinned modem override"),
      ({compose.MODEM_PATH: (override, "100755")}, ValueError, "mode 100644"),
      ({"launch_env.sh": (launch_env.replace(hold.MODEM_STOCK.encode(), b"0" * 64), "100755")}, ValueError,
       "composed runit modem launch values differ from pin"),
      ({"launch_env.sh": (launch_env + f'export WPA3_MODEM_SHA256="{MODEM_OVERRIDE_SHA256}"\n'.encode(), "100755")},
       ValueError, "exactly one literal WPA3_MODEM_SHA256"),
      ({"launch_chffrplus.sh": (launcher.replace(b"\n  wpa3_modem_override\n", b"\n"), "100755")}, ValueError,
       "requires launcher-modem-runit.patch"),
      ({"launch_chffrplus.sh": (launcher + systemd_function, "100755")}, ValueError, "requires launcher-modem-runit.patch"),
      ({"launch_chffrplus.sh": (tampered, "100755")}, subprocess.CalledProcessError, ""),
    ):
      with self.subTest(reason=reason or "tampered launcher", files=sorted(files)), self.assertRaisesRegex(error, reason):
        compose.check_modem_bundle(self.repo, changed(files), resolved, required=True)
    # check_runit_bundle takes the modem form off before its own check: only the composed one comes off
    compose.check_runit_bundle(self.repo, commit, resolved)
    with self.assertRaisesRegex(ValueError, "modem launcher must be launcher-modem-runit.patch as composed"):
      compose.check_runit_bundle(self.repo, changed({"launch_chffrplus.sh": (tampered, "100755")}), resolved)
    # A systemd tree never carries the runit modem launcher's values
    systemd = {"mode": "pinned", "version": "20.8", "pin": self.real_208}
    systemd_env = compose.blob(self.repo, self.modern_upstream, "launch_env.sh")
    with self.assertRaisesRegex(ValueError, "launcher-modem-runit.patch ships only with a runit pin"):
      compose.check_runit_bundle(self.repo, changed({"launch_env.sh": (
        systemd_env + b'export WPA3_MODEM_SERVICE_LINE_SHA256=""\n', "100755")}, base=self.modern_upstream), systemd)


if __name__ == "__main__":
  unittest.main()
