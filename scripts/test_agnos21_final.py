#!/usr/bin/env python3
"""AGNOS 21 as released to comma's nightly and nightly-chestnut (2026-12-31): system d47194b1... (agnos-builder b96a418af),
comma boot debb1525..., openpilot 271fb794f / 9b82c6cd6, where #39739 moved networkd into AGNOS. The new basis (probe,
services.sh, rules.v4, launcher files, WifiManager), the UI form for trees without openpilot/system/networkd.py, the
tethering decision from the pinned AGNOS networkd override, the candidate pin (follow/candidates/agnos-21-runit.json,
with the WPA3 boot built 2027-01-01; not released, not device-tested and not live) and its test-only twin with a fixture
boot, composed end to end. The placeholder boot it had before stays covered through placeholder_pin()."""
from copy import deepcopy
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import compose
import follow_state as fs
import pins
import system_probe
import test_agnos20_follow as follow20
import test_agnos21_c0cc69819 as c0cc
import test_agnos21_hold as hold
import test_agnos21_runit as runit
import test_ui_networkd as ui_networkd

ROOT = compose.ROOT
PROBE = ROOT / "scripts/fixtures/agnos21-system-probe-v3-d47194b1.json"
SERVICES_SH = ROOT / "scripts/fixtures/agnos-builder-b96a418af/services.sh"
RULES_V4 = ROOT / "scripts/fixtures/agnos-builder-b96a418af/rules.v4"
OPENPILOT = {"271fb794f": ROOT / "scripts/fixtures/openpilot-271fb794f", "9b82c6cd6": ROOT / "scripts/fixtures/openpilot-9b82c6cd6"}
OP = OPENPILOT["271fb794f"]
CANDIDATE = ROOT / "follow/candidates/agnos-21-runit.json"
FIXTURE_BOOT_PIN = ROOT / "scripts/fixtures/agnos-21-wpa3.9-fixture-boot.json"
# The candidate's WPA3 boot, built 2027-01-01 from agnos-kernel-sdm845 32f54e70 + 0001/0002 with tag wpa3.sae=9: the raw
# image's SHA-256 and size, and bootimg.ondevice_hash of it. Not released as agnos-21-wpa3.9 yet, not device-tested.
WPA3_BOOT_HASH_RAW = "ce99f5aadc8c8830ee258da5302ef953c6adc4998a0631f8973fb695ffd4ca46"
WPA3_BOOT_SIZE = 41211904
WPA3_BOOT_ONDEVICE = "b0da07bafdb9579e0b86ac4419ff0df0f6eeaef8b9e0f51416eab3199577552b"
SYSTEM_HASH = "c6845c51d6f2eb8e7394b0457ac00cbff1a176eb5fd1b5e1477844f58a2950db"
SYSTEM_HASH_RAW = "d47194b1834241cb82fdec6c01cf785f7090652995fd30e3ed1c4f352e2abe88"
BOOT_HASH_RAW = "debb1525cd39f241e3c8565af04a548bec9d0fea0026e8a1d2f87f651e5cab80"
SERVICES_SH_SHA256 = "dcb0bf4b5853f5b4387d45e3573662f6fb05a21e9c938824001d3fd2bc90e225"
# agnos.py at 271fb794f and 9b82c6cd6, and the blob of open #39779 reviewed with it
# (reviewed 2026-12-31; summary in follow/PUBLISHING.md)
AGNOS_PY_BLOB = "49dde6cc39e443d63183e540a405e787e09c6798"
AGNOS_PY_REVIEWED = ["8e6ec11970320359a0c2de1902114ad5a4b3d053"]
# git blob ids at agnos-builder b96a418af81f4d75adbbac1969e4a161a45feb37 (GitHub contents API, 12/31; the image's /BUILD
# names that commit): userspace/root/usr/comma/{networkd.py,modem.py,services.sh} and userspace/root/etc/iptables/rules.v4
BUILDER_BLOBS = {c0cc.NEW_REFERENCE: "18513d7468a03490fe88a6eb0f1ab752bccd3526",
                 c0cc.NEW_MODEM_REFERENCE: "aae4416ac01cda6bfa9a9c48aa64ccb86da4bc59",
                 SERVICES_SH: "16bdc8b9fd073dbb04e6050ff50b6419aa8a9e4e", RULES_V4: "067b233fe87f07191724a897c272a3193154dfea"}
WIFI = "openpilot/system/ui/lib/wifi_manager.py"
# git ls-tree at both commits (12/31): the same blobs; no openpilot/system/networkd.py and no openpilot/system/ui/__init__.py
OPENPILOT_BLOBS = {"launch_chffrplus.sh": "feb3b628b6f07db2242ccc3e577a72f9fea68331",
                   "launch_env.sh": "d6bd4d702624195be844cf334b14df4ed63c95e5",
                   "openpilot/system/updated/updated.py": "1bf35161ed7c357859503dee1ebd07ac009b1342",
                   WIFI: "87ead24b4683d5157d88e6fe7c40fcb2f95306ab",
                   "openpilot/common/hardware/comma/agnos.json": "d59af7d6fc9ef59588ef0028d12732252c8b1b42"}
EMPTY_PACKAGES = ("openpilot/__init__.py", "openpilot/system/__init__.py", "openpilot/system/tests/__init__.py",
                  "openpilot/system/ui/lib/__init__.py")  # each the empty blob e69de29b at both commits
G5_FINAL = ("G5: OK: UI patch ui-wpa3-agnos-networkd.patch applies cleanly\n"
            "G5: OK: tethering patch not needed (AGNOS networkd and its iptables rules add the NAT)\n"
            "G5: SKIP: APN-auth UI left out: AGNOS 21 pins no modem override\n")
G10_FINAL = c0cc.G10_NEW.replace("ui-wpa3-networkd-marker.patch stacked", "ui-wpa3-agnos-networkd.patch")
MASQUERADE = "-A POSTROUTING ! -o wlan0 -s 192.168.43.0/24 ! -d 192.168.43.0/24 -j MASQUERADE"
FORWARD = ("-A FORWARD -o wlan0 -m conntrack ! --ctstate RELATED,ESTABLISHED -j DROP",
           "-A FORWARD ! -s 192.168.43.0/24 -i wlan0 -j DROP")


def record():
  """The new probe as follow state keeps it: keyed by the raw system hash, without the hashes."""
  return {key: value for key, value in json.loads(PROBE.read_text()).items() if key not in ("hash", "hash_raw")}


def candidate():
  return json.loads(CANDIDATE.read_text())["21"]


def fixture_boot_pin():
  return json.loads(FIXTURE_BOOT_PIN.read_text())["21"]


def placeholder_pin():
  """The candidate as it was before its WPA3 boot was built: every boot hash compose.PLACEHOLDER_SHA256. pins.py and
  compose.load_pin still hold such a pin, and the hold tests use this one."""
  pin = candidate()
  pin["boot"] = {"name": "boot", "url": "https://github.com/shunnag/openpilot/releases/download/agnos-21-wpa3.9/"
                 f"boot-{compose.PLACEHOLDER_SHA256}.img.xz", "hash": compose.PLACEHOLDER_SHA256,
                 "hash_raw": compose.PLACEHOLDER_SHA256, "size": 1, "sparse": False, "full_check": True,
                 "has_ab": True, "ondevice_hash": compose.PLACEHOLDER_SHA256}
  return pin


def function_code(source, name):
  """A top-level function's signature and statements, without its docstring, as ast.dump text."""
  node = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == name)
  body = node.body[1:] if ast.get_docstring(node) is not None else node.body
  return ast.dump(node.args), ast.dump(node.returns), [ast.dump(statement) for statement in body]


def run_ui_tests(wifi_manager, test_file):
  """The shipped UI test, run as openpilot runs it (python -m unittest from the tree's root) on the composed WifiManager,
  with openpilot's empty package files and nothing else: no openpilot.system.networkd, no Params."""
  with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    for path in EMPTY_PACKAGES:
      (root / path).parent.mkdir(parents=True, exist_ok=True)
      (root / path).write_bytes(b"")
    (root / WIFI).write_bytes(wifi_manager)
    (root / compose.UI_AGNOS_NETWORKD_TEST).write_bytes(test_file)
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
    return subprocess.run([sys.executable, "-B", "-m", "unittest", "-v", "openpilot.system.tests.test_wifi_manager_wpa3"],
                          cwd=root, env=env, text=True, capture_output=True, timeout=120)


class TestIntake(unittest.TestCase):
  """Every file of the new basis is what the image d47194b1... and comma's two nightlies carry."""

  def test_probe_fixture_is_the_released_image(self):
    data = PROBE.read_bytes()
    self.assertEqual(hashlib.sha256(data).hexdigest(), "2ed7d77dcacbb3ac1c2609f49cda1892298dbd98d678e1cc68bc712cc7ab4650")
    # The e78b911a probe except the image's hashes and services.sh's: same stock files, service lines and frame
    old = json.loads(c0cc.NEW_FIXTURE.read_text())
    self.assertEqual(json.loads(data), {**old, "hash": SYSTEM_HASH, "hash_raw": SYSTEM_HASH_RAW,
                                        "services_sh_sha256": SERVICES_SH_SHA256})
    self.assertEqual(old["service_frame_sha256"], c0cc.FRAME)

  def test_probe_record_follows_from_the_files(self):
    new = record()
    text = SERVICES_SH.read_text()
    self.assertEqual(hashlib.sha256(SERVICES_SH.read_bytes()).hexdigest(), new["services_sh_sha256"])
    self.assertEqual(system_probe.service_lines(text), new["service_lines"])
    self.assertEqual(system_probe.service_frame(text), new["service_frame_sha256"])
    # The service lines word for word, now lines 199 and 201
    lines = text.split("\n")
    self.assertEqual([lines.index(hold.LINES[name]) + 1 for name in ("networkd", "modem")], [199, 201])
    for path, blob in BUILDER_BLOBS.items():
      self.assertEqual(c0cc.git_blob(path.read_bytes()), blob, path)
    state = fs.load()
    self.assertNotIn(SYSTEM_HASH_RAW, state["system_probe"])
    state["system_probe"][SYSTEM_HASH_RAW] = new
    fs.validate(state)

  def test_openpilot_files_of_both_nightlies(self):
    for commit, directory in OPENPILOT.items():
      for path, blob in OPENPILOT_BLOBS.items():
        with self.subTest(commit=commit, path=path):
          self.assertEqual(c0cc.git_blob((directory / Path(path).name).read_bytes()), blob)
      self.assertEqual(os.stat(directory / "launch_chffrplus.sh").st_mode & 0o777, 0o755)
    # The launcher files are fa21ef620's: the runit launcher form applies unchanged
    for path in runit.EA_BLOBS:
      self.assertEqual((OP / Path(path).name).read_bytes(), (c0cc.FA / Path(path).name).read_bytes(), path)
    wifi = (OP / "wifi_manager.py").read_text()
    self.assertNotIn("from openpilot.system import networkd", wifi)
    self.assertIn('SOCKET = Path("/run/networkd/socket")  # networkd is in AGNOS\n', wifi)

  def test_manifest_of_both_nightlies(self):
    manifest = {entry["name"]: entry for entry in json.loads((OP / "agnos.json").read_text())}
    self.assertEqual(manifest["system"]["hash_raw"], SYSTEM_HASH_RAW)
    self.assertEqual(manifest["system"]["hash"], SYSTEM_HASH)
    self.assertEqual(manifest["boot"]["hash_raw"], BOOT_HASH_RAW)
    self.assertEqual((OPENPILOT["9b82c6cd6"] / "agnos.json").read_bytes(), (OP / "agnos.json").read_bytes())

  def test_rules_v4_masquerades_the_hotspot_network(self):
    # The other half of the hotspot NAT on AGNOS 21: the override puts HOTSPOT_IP/24 on wlan0 and turns on forwarding;
    # the image's rules.v4 (loaded at boot) has the MASQUERADE rule for that network and the hotspot's FORWARD rules.
    # d47194b1 dropped only the *security table (SELinux off) against e78b911a.
    lines = RULES_V4.read_text().splitlines()
    self.assertEqual(hashlib.sha256(RULES_V4.read_bytes()).hexdigest(),
                     "5a5567c0fc7c3e8165cce88cddb89909e820bba9f210df511216ab17d5e17b9e")
    self.assertIn(MASQUERADE, lines)
    for line in FORWARD:
      self.assertIn(line, lines)
    self.assertNotIn("*security", lines)
    self.assertIn('HOTSPOT_IP = "192.168.43.1"  # /etc/iptables/rules.v4 has its network', compose.AGNOS_NETWORKD_NAT_LINES)


class TestAgnosNetworkdUiForm(unittest.TestCase):
  """ui-wpa3-agnos-networkd.patch on WifiManager 87ead24b: the security types of ui-wpa3-networkd.patch with the marker
  form's check, and nothing that needs openpilot.system.networkd."""

  @classmethod
  def setUpClass(cls):
    with tempfile.TemporaryDirectory() as directory:
      root = Path(directory)
      git = lambda *args: subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
      git("init", "-q")
      (root / WIFI).parent.mkdir(parents=True)
      (root / WIFI).write_bytes((OP / "wifi_manager.py").read_bytes())
      git("apply", "--whitespace=error", str(compose.UI_AGNOS_NETWORKD_PATCH))
      cls.wifi = (root / WIFI).read_bytes()
      cls.test_file = (root / compose.UI_AGNOS_NETWORKD_TEST).read_bytes()

  def test_patch_shape(self):
    data = compose.UI_AGNOS_NETWORKD_PATCH.read_bytes()
    self.assertTrue(data.startswith(b"From "))
    self.assertIn(b"\nFrom: shunnag <5158650+shunnag@users.noreply.github.com>\n", data)
    self.assertEqual(ui_networkd.patch_paths(data), {WIFI, compose.UI_AGNOS_NETWORKD_TEST})
    self.assertLessEqual(ui_networkd.patch_paths(data), compose.UI_ALLOWED)
    self.assertFalse(compose.TETHER_ALLOWED & {compose.UI_AGNOS_NETWORKD_TEST})

  def test_the_shipped_test_passes_without_openpilot_networkd(self):
    result = run_ui_tests(self.wifi, self.test_file)
    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    self.assertIn("test_networkd_is_not_openpilots", result.stderr)
    self.assertTrue(result.stderr.rstrip().endswith("OK"), result.stderr)

  def test_sae_rules_are_the_overrides(self):
    # The UI offers WPA3 for exactly the networks the pinned override joins with SAE, on the control socket it uses.
    # The override is the file the candidate pin names, checked against the pin's digest.
    networkd = candidate()["networkd"]
    data = (ROOT / networkd["path"]).read_bytes()
    self.assertEqual(hashlib.sha256(data).hexdigest(), networkd["sha256"])
    form, override = self.wifi.decode(), data.decode()
    for name in ("takes_psk", "sae_only"):
      self.assertEqual(function_code(form, name), function_code(override, name), name)
    self.assertIn('CTRL_PATH = "/run/wpa_supplicant/wlan0"\n', form)
    self.assertIn('IFACE = "wlan0"\n', override)
    self.assertIn('CTRL_PATH = f"/run/wpa_supplicant/{IFACE}"\n', override)
    self.assertIn('  state["wpa3_sae"] = True', override)
    self.assertIn('sae = state.get("wpa3_sae") is True and any(sae_only(flags) for _, _, flags, _ in state["networks"]) and _supports_sae()',
                  form)
    self.assertNotRegex(form, r"\bnetworkd\.[A-Za-z_]|import networkd")


class TestFinalPipeline(unittest.TestCase):
  """comma nightly's tree in the fixture repository, with the new probe in the follow state."""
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
  fa_upstream = c0cc.TestNewBasisPipeline.fa_upstream

  def final_upstream(self, version="21"):
    """An AGNOS 21 fixture as comma nightly 271fb794f has it: the 20.8 manifest with the 21 system, its launcher files,
    #39739's WifiManager, and neither openpilot/system/networkd.py nor networkmanager.py. Another version gives the same
    tree under that AGNOS_VERSION (an upstream a 21 base pin derives for)."""
    upstream = self.follow_upstream(version, self.base, "20.8")
    with compose.temporary_index(self.repo, upstream) as (env, _):
      for path in runit.EA_BLOBS:  # as fa_upstream
        data = (OP / Path(path).name).read_bytes()
        if path == "launch_env.sh":
          self.assertEqual(data.count(b'export AGNOS_VERSION="21"\n'), 1)
          data = data.replace(b'export AGNOS_VERSION="21"\n', f'export AGNOS_VERSION="{version}"\n'.encode())
        compose.put_blob(self.repo, env, path, data, mode="100755")
      compose.put_blob(self.repo, env, WIFI, (OP / "wifi_manager.py").read_bytes(), mode="100644")
      for path in (compose.NETWORKD_PATH, ui_networkd.NETWORKMANAGER):
        compose.git(self.repo, "update-index", "--index-info", data=b"0 " + b"0" * 40 + b"\t" + path.encode() + b"\n", env=env)
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
      upstream = compose.git(self.repo, "commit-tree", tree, data=f"AGNOS {version} (271fb794f)\n".encode(),
                             env=self.identity).decode().strip()
    self.assertFalse(compose.git(self.repo, "ls-tree", upstream, "--", compose.NETWORKD_PATH))
    return upstream

  def test_ui_forms_are_exclusive(self):
    final, networkd = self.final_upstream(), self.fa_upstream()
    for upstream, expected in ((final, compose.UI_AGNOS_NETWORKD_PATCH), (networkd, compose.UI_NETWORKD_PATCH)):
      with self.subTest(form=expected.name), compose.temporary_index(self.repo, upstream) as (env, _):
        self.assertEqual(compose.select_ui_patch(self.repo, env), (expected, "applies cleanly"))
        compose.git(self.repo, "apply", "--cached", str(expected), env=env)
        self.assertEqual(compose.select_ui_patch(self.repo, env), (expected, "already applied"))
    with compose.temporary_index(self.repo, networkd) as (env, _), self.assertRaises(subprocess.CalledProcessError):
      compose.git(self.repo, "apply", "--cached", "--check", str(compose.UI_AGNOS_NETWORKD_PATCH), env=env)
    # Only for runit pins: the systemd AGNOS versions have no networkd override that joins with SAE
    with compose.temporary_index(self.repo, final) as (env, _), \
         self.assertRaisesRegex(ValueError, "ui-wpa3-agnos-networkd.patch is for runit pins"):
      compose.apply_ui(self.repo, env, init="systemd")

  def test_tethering_is_not_needed_with_the_reviewed_override(self):
    upstream = self.final_upstream()
    resolved = {"mode": "pinned", "version": "21", "pin": self.manual_21(fixture_boot_pin())}
    with compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env, init="runit")
      self.assertEqual(compose.select_tether_patch(self.repo, env, resolved), compose.TETHER_AGNOS_NETWORKD)
      self.assertEqual(compose.apply_tether(self.repo, env, resolved=resolved), compose.TETHER_AGNOS_NETWORKD_RESULT)
      # Without the pin (a non-runit tree) nothing fits: no form applies to this WifiManager
      with self.assertRaises(compose.NoTetherPatchApplies):
        compose.select_tether_patch(self.repo, env)
      # The override's hotspot lines are the reviewed ones, or it holds
      for name, value in (("AGNOS_NETWORKD_NAT_BLOCK", compose.AGNOS_NETWORKD_NAT_BLOCK.replace('"1"', '"0"')),
                          ("AGNOS_NETWORKD_NAT_LINES", ('HOTSPOT_IP = "10.0.0.1"',))):
        with self.subTest(changed=name), patch.object(compose, name, value), \
             self.assertRaisesRegex(ValueError, "hotspot NAT is not the reviewed one"):
          compose.select_tether_patch(self.repo, env, resolved)

  def test_placeholder_boot_and_old_pin_hold(self):
    upstream = self.final_upstream()
    pin = self.manual_21(placeholder_pin())
    self.assertTrue(compose.boot_placeholder(pin))
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, output = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout, stderr), (1, "", "PIN: FAIL: pin 21: the WPA3 boot is a placeholder (not built yet); "
                                                        "fill in the released boot first\n"))
        self.assertFalse(output.exists())
    # compose.py and gates.py (load_pin) hold such a pin file too
    pin_file = self.work / f"{self._testMethodName}.json"
    pin_file.write_text(json.dumps({"mode": "pinned", "version": "21", "pin": pin}))
    with self.assertRaisesRegex(ValueError, "the WPA3 boot is a placeholder"):
      compose.load_pin(self.repo, upstream, pin_file)
    # A pin for a system upstream no longer ships: no probe of it can come, so state/on hold instead of waiting for one
    old = self.manual_21(fixture_boot_pin())
    old["derived_from"]["system_hash_raw"] = "8" * 64
    for mode in fs.MODES:
      with self.subTest(mode=mode, pin="old system"):
        rc, stdout, stderr, _ = self.resolve_cli(mode, upstream)
        if mode in ("off", "dryrun"):
          self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)  # G2 holds it there, as before
        else:
          self.assertEqual((rc, stdout, stderr), (1, "", f"PIN: FAIL: pin 21 is for system {'8' * 64}, but upstream AGNOS 21 "
                                                          f"ships system {self.system_hash}: a manual pin for that system is "
                                                          "needed (a probe of the pinned one would not help)\n"))

  def test_fixture_boot_pin_composes_with_every_gate_ok_in_every_mode(self):
    self.composes_with_every_gate_ok(fixture_boot_pin())

  def test_candidate_composes_with_every_gate_ok_in_every_mode(self):
    # The built WPA3 boot as the fixture boot: G4 (the download of the release asset) is skipped, since the release
    # does not exist yet. The composed agnos.json carries the candidate's boot entry, launch_env.sh its tag and hash.
    pin = candidate()
    commit = self.composes_with_every_gate_ok(pin)
    manifest = json.loads(compose.blob(self.repo, commit, compose.MANIFEST))
    self.assertEqual([entry for entry in manifest if entry["name"] == "boot"], [pin["boot"]])
    self.assertEqual(compose.launch_values(compose.blob(self.repo, commit, "launch_env.sh")),
                     ("21", "wpa3.sae=9", WPA3_BOOT_HASH_RAW, pin["wpa_supplicant"]["stock_sha256"]))

  def composes_with_every_gate_ok(self, pin):
    """pin as the manual 21 pin on comma nightly's tree: pins.py and gates.py (G4 skipped) pass in every mode, and
    compose.py writes the published form; returns the composed commit."""
    upstream = self.final_upstream()
    self.manual_21(pin)
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
        result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, "--tether", "apply", "--apn", "auto",
                                pin_file=pin_file)
        self.assertIn("G3: OK: agnos.py blob matches and launcher patch launcher-wpa3-runit.patch applies\n", result.stdout)
        self.assertIn(G5_FINAL, result.stdout)
        self.assertIn(c0cc.G9_NONE, result.stdout)
        self.assertIn(G10_FINAL, result.stdout)
        self.assertNotIn("FAIL", result.stdout + result.stderr)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    flags = {"tether": "apply", "apn": "auto"}
    commit, inputs = compose.compose(self.repo, upstream, resolved, **flags)
    self.assertEqual(compose.compose(self.repo, upstream, resolved, **flags), (commit, inputs))
    self.assertEqual(inputs, compose.compose_inputs(self.repo, upstream, resolved, **flags))
    compose.check_runit_bundle(self.repo, commit, resolved)
    changed = {path for path in compose.git(self.repo, "diff-tree", "--no-commit-id", "-r", "--name-only", upstream, commit).decode().split()
               if not path.startswith(".github/workflows/")}
    self.assertEqual(changed, {"launch_chffrplus.sh", "launch_env.sh", "openpilot/system/updated/updated.py", compose.MANIFEST,
                               compose.STOCK_MANIFEST, WIFI, compose.UI_AGNOS_NETWORKD_TEST, compose.NETWORKD_OVERRIDE_PATH,
                               *compose.SUPPLICANT_FILES})
    self.assertEqual(compose.blob(self.repo, commit, compose.NETWORKD_OVERRIDE_PATH), c0cc.NEW_OVERRIDE.read_bytes())
    self.assertNotIn(b"WPA3_MODEM_", compose.blob(self.repo, commit, "launch_env.sh"))
    self.assertNotIn(b"function wpa3_modem_override", compose.blob(self.repo, commit, "launch_chffrplus.sh"))
    message = compose.git(self.repo, "log", "-1", "--format=%B", commit).decode()
    for line in ("WPA3-AGNOS: agnos-21-wpa3.9", "WPA3-Launcher-Patch: launcher-wpa3-runit.patch",
                 "WPA3-Tethering-Patch: not needed (AGNOS networkd and its iptables rules add the NAT)",
                 "WPA3-APN-Patch: off (AGNOS 21 pins no modem override)"):
      self.assertIn(line + "\n", message)
    # The composed WifiManager and its test, run without openpilot.system.networkd
    result = run_ui_tests(compose.blob(self.repo, commit, WIFI), compose.blob(self.repo, commit, compose.UI_AGNOS_NETWORKD_TEST))
    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    # The UI form in a tree without the runit pin's bundle holds at G10 and in post_checks
    with compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env, init="runit")
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
    systemd = {"mode": "pinned", "version": "21", "pin": {**resolved["pin"], "init": "systemd"}}
    with self.assertRaisesRegex(ValueError, "ui-wpa3-agnos-networkd.patch ships only with a runit pin"):
      compose.check_runit_bundle(self.repo, tree, systemd)
    return commit

  def test_networkd_tree_on_a_runit_pin_keeps_its_ui_forms_but_tethers_by_the_pin(self):
    # #39719's tree (openpilot ships networkd.py) still takes ui-wpa3-networkd.patch with the marker form. A runit image
    # never runs that networkd.py, so tethering follows the pin's AGNOS networkd override there too, not networkd.py's NAT.
    upstream = self.fa_upstream()
    resolved = {"mode": "pinned", "version": "21", "pin": self.manual_21(fixture_boot_pin())}
    with compose.temporary_index(self.repo, upstream) as (env, _):
      self.assertEqual(compose.select_ui_patch(self.repo, env)[0], compose.UI_NETWORKD_PATCH)
      compose.apply_ui(self.repo, env, init="runit")
      self.assertEqual(compose.select_tether_patch(self.repo, env, resolved), compose.TETHER_AGNOS_NETWORKD)
      self.assertEqual(compose.apply_tether(self.repo, env, resolved=resolved), compose.TETHER_AGNOS_NETWORKD_RESULT)
      # networkd.py's reviewed NAT lines do not save an override without the reviewed hotspot lines
      with patch.object(compose, "AGNOS_NETWORKD_NAT_LINES", ('HOTSPOT_IP = "10.0.0.1"',)), \
           self.assertRaisesRegex(ValueError, "hotspot NAT is not the reviewed one"):
        compose.select_tether_patch(self.repo, env, resolved)
      # nor a derived runit pin
      with self.assertRaisesRegex(ValueError, "so a derived runit pin needs a manual pin"):
        compose.select_tether_patch(self.repo, env, {**resolved, "mode": "derived", "base": "21"})
      # Without a runit pin networkd.py's NAT still decides
      self.assertIsNone(compose.select_tether_patch(self.repo, env))
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
      self.assertEqual(compose.runit_ui_form(self.repo, tree), compose.UI_NETWORKD_MARKER_PATCH)

  def test_derivation_from_a_placeholder_base_holds_in_every_mode(self):
    # pins.py's derived path refuses a base whose WPA3 boot is not built yet, as its pinned path does
    self.downloads[follow20.upstream_url("21")] = self.base  # the base pin's stock boot (manual_21)
    upstream = self.final_upstream("22")
    self.manual_21(placeholder_pin())
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, output = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout, stderr), (1, "", "PIN: FAIL: base pin 21: the WPA3 boot is a placeholder (not built yet)\n"))
        self.assertFalse(output.exists())
    # The same base with a built boot derives
    self.manual_21(fixture_boot_pin())
    rc, stdout, stderr, _ = self.resolve_cli("off", upstream)
    self.assertEqual((rc, stdout), (0, "PIN: OK: derived 22 from 21\n"), stderr)

  def test_load_pin_refuses_a_derived_pin_on_a_placeholder(self):
    upstream = self.final_upstream("22")
    pin_file = self.work / f"{self._testMethodName}.json"
    for pin, placeholder in ((placeholder_pin(), True), (fixture_boot_pin(), False)):
      with self.subTest(placeholder=placeholder):
        pin_file.write_text(json.dumps({"mode": "derived", "version": "22", "base": "21", "pin": self.manual_21(pin)}))
        if placeholder:
          with self.assertRaisesRegex(ValueError, r"^pin 22: the WPA3 boot is a placeholder \(not built yet\)"):
            compose.load_pin(self.repo, upstream, pin_file)
        else:
          self.assertEqual(compose.load_pin(self.repo, upstream, pin_file)["mode"], "derived")

  def test_derived_runit_pin_holds_with_tether_apply(self):
    # A derived runit pin cannot vouch for AGNOS's hotspot NAT: rules.v4 and boot.sh are not probed
    self.downloads[follow20.upstream_url("21")] = self.base
    upstream = self.final_upstream("22")
    self.manual_21(fixture_boot_pin())
    rc, stdout, stderr, pin_file = self.resolve_cli("off", upstream)
    self.assertEqual((rc, stdout), (0, "PIN: OK: derived 22 from 21\n"), stderr)
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    self.assertEqual((resolved["mode"], resolved["base"], compose.pin_init(resolved["pin"])), ("derived", "21", "runit"))
    held = ("the hotspot NAT of a derived runit pin is not known: /etc/iptables/rules.v4 and boot.sh are not probed, so a "
            "derived runit pin needs a manual pin; human review required")
    with compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env, init="runit")
      with self.assertRaises(ValueError) as caught:
        compose.select_tether_patch(self.repo, env, resolved)
      self.assertEqual(str(caught.exception), held)
      # The same pin as a manual pin takes no tethering patch
      self.assertEqual(compose.select_tether_patch(self.repo, env, {**resolved, "mode": "pinned"}), compose.TETHER_AGNOS_NETWORKD)
    # Through gates.py and compose.py: the same derived record on comma's 21 tree, where the runit launcher form applies
    # (its context has AGNOS_VERSION="21"); only --tether apply holds it
    upstream = self.final_upstream()
    pin_file.write_text(json.dumps({**resolved, "version": "21"}, sort_keys=True, indent=2) + "\n")
    resolved = compose.load_pin(self.repo, upstream, pin_file)
    result = self.gates_cli(upstream, "--skip-download", "--follow-mode", "off", "--tether", "apply", "--apn", "auto",
                            pin_file=pin_file, check=False)
    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
    self.assertIn("G3: OK: agnos.py blob matches and launcher patch launcher-wpa3-runit.patch applies\n", result.stdout)
    self.assertIn(f"G5: FAIL: {held}\n", result.stdout + result.stderr)
    with self.assertRaises(ValueError) as caught:
      compose.compose_inputs(self.repo, upstream, resolved, tether="apply", apn="auto")
    self.assertEqual(str(caught.exception), held)
    result = self.gates_cli(upstream, "--skip-download", "--follow-mode", "off", "--apn", "auto", pin_file=pin_file)
    self.assertNotIn("FAIL", result.stdout + result.stderr)


class TestCandidate(unittest.TestCase):
  """The AGNOS 21 candidate: tag wpa3.sae=9, release agnos-21-wpa3.9 (planned, not created), the released image, the
  networkd override of the e78b911a basis, no modem override, and the WPA3 boot built 2027-01-01 (not released, not
  device-tested, not in agnos/pins.json)."""

  def test_candidate_is_the_released_image(self):
    pin, new = candidate(), record()
    compose.validate_pin("21", pin)
    self.assertEqual((pin["release_tag"], pin["tag"], pin["init"]), ("agnos-21-wpa3.9", "wpa3.sae=9", "runit"))
    manifest = {entry["name"]: entry for entry in json.loads((OP / "agnos.json").read_text())}
    self.assertEqual(pin["derived_from"], {
      "boot_hash_raw": BOOT_HASH_RAW, "boot_url": manifest["boot"]["url"], "system_hash_raw": SYSTEM_HASH_RAW,
      "agnos_py_blob": AGNOS_PY_BLOB, "agnos_py_blobs_reviewed": AGNOS_PY_REVIEWED,
      "other_partitions": {name: manifest[name]["hash_raw"] for name in ("xbl", "xbl_config", "abl", "aop", "devcfg")}})
    self.assertEqual(pin["service_frame_sha256"], new["service_frame_sha256"])
    # The networkd and modem blocks and the wpa_supplicant of the e78b911a fixture pin: the image's stock files, service
    # lines and frame did not change
    old = c0cc.fixture_pin()
    for key in ("networkd", "modem", "wpa_supplicant", "service_frame_sha256"):
      self.assertEqual(pin[key], old[key], key)
    self.assertEqual(pin["networkd"]["stock_sha256"], new["stock_networkd_sha256"])
    self.assertEqual(pin["modem"], {"override": "none", "stock_sha256": new["stock_modem_sha256"],
                                    "service_line_sha256": hold.line_sha256("modem")})
    self.assertEqual(pin["wpa_supplicant"]["stock_sha256"], new["stock_wpa_sha256"])
    state = fs.load()
    state["manual"]["21"] = pin
    state["system_probe"][SYSTEM_HASH_RAW] = new
    fs.validate(state)
    fs.check_activation_probe("21", pin, "21", SYSTEM_HASH_RAW, state)
    fs.check_networkd_probe(pin["networkd"], SYSTEM_HASH_RAW, state, pin["service_frame_sha256"])
    fs.check_modem_probe(pin["modem"], SYSTEM_HASH_RAW, state, "runit", pin["service_frame_sha256"])

  def test_the_wpa3_boot_is_the_built_one(self):
    # In the live pins' form (follow_publish.py's boot entry): hash = hash_raw = the raw image's SHA-256, the release
    # asset boot-<hash_raw>.img.xz, and ondevice_hash = bootimg.ondevice_hash of the raw image
    pin = candidate()
    self.assertFalse(compose.boot_placeholder(pin))
    self.assertEqual(pin["boot"], {"name": "boot", "url": f"https://github.com/shunnag/openpilot/releases/download/{pin['release_tag']}/"
                                   f"boot-{WPA3_BOOT_HASH_RAW}.img.xz", "hash": WPA3_BOOT_HASH_RAW,
                                   "hash_raw": WPA3_BOOT_HASH_RAW, "size": WPA3_BOOT_SIZE, "sparse": False, "full_check": True,
                                   "has_ab": True, "ondevice_hash": WPA3_BOOT_ONDEVICE})
    live = json.loads((ROOT / "agnos/pins.json").read_text())
    reference = live["20.8"]["boot"]
    self.assertEqual(list(pin["boot"]), list(reference))
    self.assertEqual(pin["boot"]["url"].rsplit("/", 1)[1], f"boot-{pin['boot']['hash_raw']}.img.xz")
    self.assertEqual(reference["url"].rsplit("/", 1)[1], f"boot-{reference['hash_raw']}.img.xz")
    # The WPA3 boot repacks comma's header, so it has comma's size; that size is not 4096-aligned (a 2048-byte signature
    # follows the last page), so the on-device hash is not the raw one
    manifest = {entry["name"]: entry for entry in json.loads((OP / "agnos.json").read_text())}
    self.assertEqual(pin["boot"]["size"], manifest["boot"]["size"])
    self.assertNotEqual(WPA3_BOOT_SIZE % 4096, 0)
    self.assertNotEqual(pin["boot"]["ondevice_hash"], pin["boot"]["hash_raw"])
    self.assertNotEqual(pin["boot"]["hash_raw"], pin["derived_from"]["boot_hash_raw"])
    # Still a candidate: no live pin, no follow state entry and no release name for it
    self.assertNotIn("21", live)
    self.assertNotIn(WPA3_BOOT_HASH_RAW, json.dumps(live))
    self.assertNotIn(pin["release_tag"], json.dumps(live))
    self.assertNotIn("21", fs.load()["manual"])

  def test_no_live_pin_is_a_placeholder(self):
    live = json.loads((ROOT / "agnos/pins.json").read_text())
    self.assertTrue(live)
    for version, pin in live.items():
      with self.subTest(version=version):
        self.assertFalse(compose.boot_placeholder(pin))

  def test_fixture_boot_pin_is_the_candidate_with_a_test_boot(self):
    pin, fixture = candidate(), fixture_boot_pin()
    compose.validate_pin("21", fixture)
    self.assertEqual({**fixture, "boot": None}, {**pin, "boot": None})
    self.assertFalse(compose.boot_placeholder(fixture))
    digest = hashlib.sha256(b"WPA3 fork test fixture for agnos-21-wpa3.9: not a boot image").hexdigest()
    self.assertEqual((fixture["boot"]["hash"], fixture["boot"]["hash_raw"]), (digest, digest))
    self.assertEqual(fixture["boot"]["url"], f"https://github.com/shunnag/openpilot/releases/download/agnos-21-wpa3.9/boot-{digest}.img.xz")

  def test_pinned_path_holds_on_the_placeholder_and_on_another_system(self):
    manifest = (OP / "agnos.json").read_bytes()
    files = {"launch_env.sh": (OP / "launch_env.sh").read_bytes(), compose.MANIFEST: manifest}
    state = fs.load()
    self.assertNotIn(SYSTEM_HASH_RAW, state["system_probe"])
    fetch = lambda *args: self.fail("no download on the pinned path")
    for mode in fs.MODES:
      with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "the WPA3 boot is a placeholder"):
        pins.resolve(files.__getitem__, {**state["manual"], "21": placeholder_pin()}, fetch, state=state, mode=mode)
    # The candidate with its built boot resolves there, with the probe of d47194b1 in the state for state and on
    probed = deepcopy(state)
    probed["system_probe"][SYSTEM_HASH_RAW] = record()
    for mode in fs.MODES:
      with self.subTest(mode=mode, pin="candidate"):
        resolved = pins.resolve(files.__getitem__, {**state["manual"], "21": candidate()}, fetch, state=probed, mode=mode)
        self.assertEqual((resolved["mode"], resolved["version"], resolved["pin"]["boot"]), ("pinned", "21", candidate()["boot"]))
    # The e78b911a fixture pin on the released manifest (d47194b1): state and on would wait for a probe of e78b911a
    old = c0cc.fixture_pin()
    self.assertNotIn(old["derived_from"]["system_hash_raw"], state["system_probe"])
    for mode in fs.MODES:
      with self.subTest(mode=mode, pin="e78b911a"):
        if mode in ("off", "dryrun"):
          resolved = pins.resolve(files.__getitem__, {**state["manual"], "21": old}, fetch, state=state, mode=mode)
          self.assertEqual(resolved["mode"], "pinned")
        else:
          with self.assertRaisesRegex(ValueError, f"pin 21 is for system {old['derived_from']['system_hash_raw']}, but upstream "
                                                  f"AGNOS 21 ships system {SYSTEM_HASH_RAW}: a manual pin"):
            pins.resolve(files.__getitem__, {**state["manual"], "21": old}, fetch, state=state, mode=mode)


if __name__ == "__main__":
  unittest.main()
