#!/usr/bin/env python3
"""Offline regression coverage for following AGNOS 20.x from the 20.8, 20.7 and 20.6 pins."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from boot_fixture import PAGE, boot_image, mutate
import compose
import follow_state as fs
import gates
import pins
import test_modem_agnos20 as modem_fixture

# What system_probe.py v3 records for an AGNOS 20.x image: systemd with wpa_supplicant.service, no runit frame. AGNOS
# after 20.8 needs such a record before a base's overrides are derived (check_activation_probe).
SYSTEMD_V3 = {"init": "systemd", "wpa_supplicant_unit": True, "stock_networkd_sha256": None, "services_sh_sha256": None,
              "service_lines": None, "service_frame_sha256": None, "probed_by": "system_probe.py v3"}



def upstream_url(version):
  # Upstream manifest URLs must name a stock boot image on commadist (boot_download.check_boot_url).
  return f"https://commadist.azureedge.net/agnosupdate/boot-{hashlib.sha256(version.encode()).hexdigest()}.img.xz"

class TestAgnos20Follow(unittest.TestCase):
  setUpClass = classmethod(modem_fixture.TestAgnos20Compose.setUpClass.__func__)
  cli = classmethod(modem_fixture.TestAgnos20Compose.cli.__func__)
  variant_many = modem_fixture.TestAgnos20Compose.variant_many
  apn_upstream = modem_fixture.TestAgnos20Compose.apn_upstream
  modern_fixture = modem_fixture.TestAgnos20Compose.modern_fixture

  def setUp(self):
    self.modern_upstream, _ = self.modern_fixture()
    self.state = fs.load()
    self.real_pin = deepcopy(self.state["manual"]["20.6"])
    self.real_207 = deepcopy(self.state["manual"]["20.7"])
    self.real_208 = deepcopy(self.state["manual"]["20.8"])
    self.base = boot_image()
    self.system_hash = "9" * 64
    self.assertNotIn(self.system_hash, self.state["system_probe"])
    self.downloads, self.calls = {}, []
    self.agnos_py = pins.git_blob_id(compose.blob(self.repo, self.modern_upstream, compose.AGNOS_PY))
    # Substitute only stock provenance; keep the real release/WPA3 boot and
    # userspace blocks. All eight bases deliberately have equivalent boots.
    for version in self.state["manual"]:
      self.set_base_stock(version, self.base)
    # 20.8 is pinned, so the unpinned future version is 20.9.
    self.future_upstream = self.follow_upstream("20.9", self.base)

  def set_base_stock(self, version, stock):
    url = f"https://example.invalid/agnos-{version}.img.xz"
    self.downloads[url] = stock
    self.state["manual"][version]["derived_from"].update(
      boot_url=url, boot_hash_raw=hashlib.sha256(stock).hexdigest(), agnos_py_blob=self.agnos_py)

  def follow_upstream(self, version, stock, base_version="20.7"):
    url = upstream_url(version)
    self.downloads[url] = stock
    manifest = json.loads(compose.blob(self.repo, self.modern_upstream, compose.MANIFEST))
    for entry in manifest:
      if entry["name"] == "boot":
        entry.update(url=url, hash_raw=hashlib.sha256(stock).hexdigest(), size=len(stock))
      elif entry["name"] == "system":
        entry["hash_raw"] = self.system_hash
      else:
        entry["hash_raw"] = self.state["manual"][base_version]["derived_from"]["other_partitions"][entry["name"]]
    launch = compose.blob(self.repo, self.modern_upstream, "launch_env.sh").replace(b'"20.1"', f'"{version}"'.encode())
    return self.variant_many({"launch_env.sh": launch, compose.MANIFEST: compose.manifest_bytes(manifest)},
                             self.modern_upstream)

  def fetch(self, url, digest, size):
    self.calls.append(url)
    stock = self.downloads[url]
    self.assertEqual(hashlib.sha256(stock).hexdigest(), digest)
    if size is not None:
      self.assertEqual(len(stock), size)
    return stock

  def resolve_cli(self, mode="off", upstream=None):
    output = self.work / f"{self._testMethodName}-{mode}.json"
    args = ["pins.py", "--repo", str(self.repo), "--upstream", upstream or self.future_upstream,
            "--out", str(output), "--follow-mode", mode, "--branch", "nightly"]
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch("sys.argv", args), patch("pins.load", return_value=self.state), \
         patch("pins.fetch_boot", self.fetch), redirect_stdout(stdout), redirect_stderr(stderr):
      rc = pins.main()
    return rc, stdout.getvalue(), stderr.getvalue(), output

  def gates_cli(self, upstream, *args, pin_file, check=True):
    """gates.py in-process with this test's state: G10 (and G8) read the probe of the derived system from it."""
    stdout, stderr = io.StringIO(), io.StringIO()
    argv = ["gates.py", "--repo", str(self.repo), "--upstream", upstream, "--pin-file", str(pin_file), *args]
    with patch("sys.argv", argv), patch("gates.load", return_value=self.state), patch.dict(os.environ, compose.LFS_ENV), \
         redirect_stdout(stdout), redirect_stderr(stderr):
      rc = gates.main()
    if check and rc:
      raise AssertionError(f"gates.py failed:\n{stdout.getvalue()}{stderr.getvalue()}")
    return SimpleNamespace(stdout=stdout.getvalue(), stderr=stderr.getvalue(), returncode=rc)

  def probe(self, version="20.7", v3=True, **changes):
    """Build a probe for the new system with the base's reviewed stock files unless a test changes them. v3: what
    system_probe.py v3 records on a systemd image (SYSTEMD_V3); without it the base's v1/v2 record."""
    pin = self.state["manual"][version]
    record = deepcopy(self.state["system_probe"][pin["derived_from"]["system_hash_raw"]])
    record.update(stock_modem_sha256=pin["modem"]["stock_sha256"], modem_service_sha256=pin["modem"]["service_sha256"])
    if v3:
      record.update(SYSTEMD_V3)
    record.update(changes)
    for key in [key for key, value in changes.items() if value is ...]:
      del record[key]
    self.state["system_probe"][self.system_hash] = record

  def skip_208(self):
    """Make the 20.8 base's stock kernel differ, so the next base with an equivalent kernel is 20.7 (its helper path).

    The real 20.8 has 20.7's stock boot, so a same-kernel upstream now derives from 20.8 first."""
    self.set_base_stock("20.8", mutate(self.base, PAGE + 12))

  def test_209_same_boot_cli_derives_from_207_with_a_matching_probe(self):
    self.skip_208()
    self.probe()
    original = deepcopy(self.state)
    rc, stdout, stderr, output = self.resolve_cli()
    self.assertEqual(rc, 0, stdout + stderr)
    self.assertEqual(stdout, "PIN: OK: derived 20.9 from 20.7\n")
    self.assertEqual(stderr, "G8: WARN: advisory only; probed supplicant matches\n")
    resolved = json.loads(output.read_text())
    self.assertEqual({key: resolved[key] for key in ("mode", "version", "base")},
                     {"mode": "derived", "version": "20.9", "base": "20.7"})
    pin = resolved["pin"]
    self.assertEqual(pin["release_tag"], "agnos-20.7-wpa3.8")
    self.assertEqual(pin["tag"], "wpa3.sae=8")
    for key in ("boot", "modem", "wpa_supplicant"):
      self.assertEqual(pin[key], self.real_207[key])
    # The 20.7 pin ships the APN-auth helper, and a derived pin keeps its block (same stock modem.py, by probe).
    self.assertEqual(pin["modem"]["helper"], "apn-auth")
    self.assertFalse(compose.apn_ui_left_out(resolved, "auto"))
    # 20.7 lists no reviewed agnos.py blob, so the derived pin has none either.
    self.assertEqual(pin["derived_from"], {
      "boot_url": upstream_url("20.9"),
      "boot_hash_raw": hashlib.sha256(self.base).hexdigest(),
      "system_hash_raw": self.system_hash, "agnos_py_blob": self.agnos_py,
      "other_partitions": self.real_207["derived_from"]["other_partitions"],
    })
    self.assertEqual(self.calls, [pin["derived_from"]["boot_url"]] + [self.state["manual"][version]["derived_from"]["boot_url"]
                                                                       for version in ("20.8", "20.7")])
    self.assertEqual(self.state, original)

  def test_209_same_boot_derives_from_208_with_the_206_override_and_matching_probe(self):
    self.probe("20.8")
    self.modern_upstream, _ = self.modern_fixture(raylib_nb=True)
    self.future_upstream = self.follow_upstream("20.9", self.base, "20.8")
    rc, stdout, stderr, pin_file = self.resolve_cli()
    self.assertEqual(rc, 0, stdout + stderr)
    self.assertEqual(stdout, "PIN: OK: derived 20.9 from 20.8\n")
    self.assertEqual(stderr, "G8: WARN: advisory only; probed supplicant matches\n")
    resolved = json.loads(pin_file.read_text())
    pin = resolved["pin"]
    self.assertEqual((pin["release_tag"], pin["tag"]), ("agnos-20.8-wpa3.8", "wpa3.sae=8"))
    for key in ("boot", "modem", "wpa_supplicant"):
      self.assertEqual(pin[key], self.real_208[key])
    self.assertEqual(pin["modem"], self.real_pin["modem"])
    self.assertEqual(pin["derived_from"], {
      "boot_url": upstream_url("20.9"),
      "boot_hash_raw": hashlib.sha256(self.base).hexdigest(),
      "system_hash_raw": self.system_hash, "agnos_py_blob": self.agnos_py,
      "agnos_py_blobs_reviewed": ["129a98e7720309896567101523077cb0fcdb7c23"],
      "other_partitions": self.real_208["derived_from"]["other_partitions"],
    })
    self.assertEqual(self.calls, [upstream_url("20.9"), self.state["manual"]["20.8"]["derived_from"]["boot_url"]])
    patch_file = compose.ROOT / "patches/apn-auth-nightly-agnos20-nb.patch"
    flags = ("--follow-mode", "off", "--tether", "apply", "--apn", "auto", "--apn-family", "nightly")
    result = self.gates_cli(self.future_upstream, "--skip-download", *flags, pin_file=pin_file)
    for gate in ("G1", "G2", "G3", "G5", "G7", "G9"):
      self.assertIn(f"{gate}: OK:", result.stdout)
    self.assertIn(f"G5: OK: APN patch {patch_file.name} applies cleanly\n", result.stdout)
    self.assertIn("G9: OK: AGNOS-20 APN UI, stdlib modem override and pinned launcher bundle verified\n", result.stdout)
    self.assertIn("G10: OK: AGNOS 20.9 image runs systemd (probe v3); launcher-wpa3.patch, launcher-modem-agnos20.patch "
                  "for systemd; no networkd.py in the tree (NetworkManager)\n", result.stdout)
    commit, _ = self.cli("compose.py", self.future_upstream, "--tether", "apply", "--apn", "auto", "--apn-family", "nightly",
                         pin_file=pin_file).stdout.splitlines()
    launch = compose.blob(self.repo, commit, "launch_env.sh")
    self.assertEqual(compose.launch_values(launch),
                     ("20.9", "wpa3.sae=8", self.real_208["boot"]["hash_raw"], self.real_208["wpa_supplicant"]["stock_sha256"]))
    self.assertEqual(compose.modem_values(launch), (modem_fixture.STOCK_206_SHA256, modem_fixture.SERVICE_SHA256,
                                                   self.real_208["modem"]["sha256"]))
    self.assertEqual(compose.blob(self.repo, commit, compose.MODEM_PATH), modem_fixture.MODEM_206.read_bytes())
    self.assertFalse(compose.git(self.repo, "ls-tree", commit, "--", compose.APN_HELPER_PATH))
    compose.check_modem_bundle(self.repo, commit, resolved, required=True)
    message = compose.git(self.repo, "show", "-s", "--format=%B", commit).decode()
    self.assertIn("WPA3-AGNOS: agnos-20.8-wpa3.8\nWPA3-Pin: derived 20.9 from 20.8\n", message)
    self.assertIn(f"WPA3-APN-Patch: {patch_file.name} applied\n", message)

  def test_209_derived_from_207_holds_unless_the_probe_shows_the_reviewed_stock_modem(self):
    self.skip_208()
    other = "e" * 64
    # AGNOS 20.9 comes after 20.8, so a v1/v2 record (no init system) holds before the modem block is compared.
    no_init = ("PIN: FAIL: system {} was probed without the init system (system_probe.py {}): AGNOS 20.9 needs a system_probe.py v3 "
               "record before base pin 20.7's overrides can be derived\n")
    cases = (
      (None, "PIN: FAIL: system image has not been probed\n"),
      ({"v3": False, "stock_modem_sha256": ..., "modem_service_sha256": ..., "probed_by": "system_probe.py v1"},
       no_init.format(self.system_hash, "v1")),
      ({"v3": False}, no_init.format(self.system_hash, "v2")),
      ({"stock_modem_sha256": other},
       "PIN: FAIL: stock /usr/comma/modem.py changed since the base pin: the pinned modem block (helper or override) needs review\n"),
      ({"modem_service_sha256": other},
       "PIN: FAIL: stock modem.service changed since the base pin: the pinned modem block (helper or override) needs review\n"),
      ({"stock_modem_sha256": None, "modem_service_sha256": other},
       "PIN: FAIL: stock /usr/comma/modem.py and modem.service changed since the base pin: the pinned modem block (helper or override) needs review\n"),
    )
    for changes, expected in cases:
      for mode in fs.MODES if changes is not None else ("off", "dryrun"):
        with self.subTest(changes=changes, mode=mode):
          self.state["system_probe"].pop(self.system_hash, None)
          if changes is not None:
            self.probe(**changes)
          self.calls.clear()
          rc, stdout, stderr, output = self.resolve_cli(mode)
          self.assertEqual(rc, 1, stdout + stderr)
          self.assertEqual((stdout, stderr), ("", expected))
          self.assertFalse(output.exists())

  def test_derived_override_forms_require_a_matching_modem_probe(self):
    def resolve():
      return pins.resolve(lambda path: compose.blob(self.repo, self.future_upstream, path),
                          self.state["manual"], self.fetch, state=self.state)

    for modem in (self.real_208["modem"], modem_fixture.modem_none_pin()):
      self.state["manual"]["20.8"]["modem"] = modem
      with self.subTest(modem=modem, probe="missing"):
        self.state["system_probe"].pop(self.system_hash, None)
        with self.assertRaises(fs.FollowNeeded) as caught:
          resolve()
        self.assertEqual((caught.exception.kind, caught.exception.key), ("probe", self.system_hash))

      with self.subTest(modem=modem, probe="matching"):
        self.probe("20.8")
        resolved = resolve()
        self.assertEqual((resolved["mode"], resolved["base"], resolved["pin"]["modem"]), ("derived", "20.8", modem))

      for field, name in (("stock_modem_sha256", "/usr/comma/modem.py"), ("modem_service_sha256", "modem.service")):
        with self.subTest(modem=modem, changed=field):
          self.probe("20.8", **{field: "e" * 64})
          with self.assertRaises(ValueError) as caught:
            resolve()
          self.assertIn(f"stock {name} changed since the base pin", str(caught.exception))

  def test_209_derived_from_207_ships_the_helper_for_both_apn_families(self):
    self.skip_208()
    self.probe()
    # 20.7 trees use raylib_nb, the UI the helper's APN forms are made for.
    self.modern_upstream, _ = self.modern_fixture(raylib_nb=True)
    self.future_upstream = self.follow_upstream("20.9", self.base)
    rc, stdout, stderr, pin_file = self.resolve_cli()
    self.assertEqual(rc, 0, stdout + stderr)
    resolved = json.loads(pin_file.read_text())
    helper = self.real_207["modem"]
    for family in ("nightly", "release"):
      with self.subTest(family=family):
        flags = ("--follow-mode", "off", "--tether", "apply", "--apn", "auto", "--apn-family", family)
        result = self.gates_cli(self.future_upstream, "--skip-download", *flags, pin_file=pin_file)
        for gate in ("G1", "G2", "G3", "G5", "G7", "G9", "G10"):
          self.assertIn(f"{gate}: OK:", result.stdout)
        self.assertIn("launcher-apn-helper-agnos20.patch for systemd", result.stdout)
        patch_name = f"apn-auth-{family}-agnos20-helper.patch"
        self.assertIn(f"G5: OK: APN patch {patch_name} applies cleanly\n", result.stdout)
        self.assertIn(f"G9: OK: AGNOS 20.9 APN UI with pinned APN-auth helper {helper['sha256'][:9]}; stock modem.py contract "
                      "holds on reviewed edfc95da4; derived pin: pins.py derives it only when the probed stock modem.py and "
                      "modem.service are the base pin's\n",
                      result.stdout)
        commit, _ = self.cli("compose.py", self.future_upstream, "--tether", "apply", "--apn", "auto", "--apn-family", family,
                             pin_file=pin_file).stdout.splitlines()
        self.assertTrue(compose.git(self.repo, "ls-tree", commit, "--", "openpilot/common/hardware/comma/apn_auth_store.py"))
        self.assertEqual(compose.blob(self.repo, commit, compose.APN_HELPER_PATH), modem_fixture.HELPER.read_bytes())
        self.assertFalse(compose.git(self.repo, "ls-tree", commit, "--", compose.MODEM_PATH))
        launch = compose.blob(self.repo, commit, "launch_env.sh")
        self.assertEqual(compose.launch_values(launch),
                         ("20.9", "wpa3.sae=8", self.real_207["boot"]["hash_raw"], self.real_207["wpa_supplicant"]["stock_sha256"]))
        self.assertEqual(compose.helper_values(launch), (helper["sha256"], helper["stock_sha256"]))
        compose.check_modem_bundle(self.repo, commit, resolved, required=True)
        message = compose.git(self.repo, "show", "-s", "--format=%B", commit).decode()
        self.assertIn("WPA3-AGNOS: agnos-20.7-wpa3.8\nWPA3-Pin: derived 20.9 from 20.7\n", message)
        self.assertIn(f"WPA3-APN-Patch: {patch_name} applied\n", message)

  def test_209_derived_from_206_keeps_the_206_bundle_for_both_apn_families(self):
    # When the newer pins' stock boots differ, the next equivalent base is 20.6 and its modem bundle carries over.
    self.skip_208()
    self.set_base_stock("20.7", mutate(self.base, PAGE + 12))
    self.future_upstream = self.follow_upstream("20.9", self.base, "20.6")
    self.probe("20.6")
    rc, stdout, stderr, pin_file = self.resolve_cli()
    self.assertEqual(rc, 0, stdout + stderr)
    self.assertEqual(stdout, "PIN: OK: derived 20.9 from 20.6\n")
    resolved = json.loads(pin_file.read_text())
    pin = resolved["pin"]
    self.assertEqual((pin["release_tag"], pin["tag"]), ("agnos-20.6-wpa3.7", "wpa3.sae=7"))
    self.assertEqual(pin["boot"]["hash_raw"], "4fc5071b0c9050bed960f2e20438d3ada827f8f0ba907171b7dbeabfeda9978b")
    for key in ("boot", "modem", "wpa_supplicant"):
      self.assertEqual(pin[key], self.real_pin[key])
    # The 20.6 pin's reviewed agnos.py blob (#39508) carries over to the derived pin.
    self.assertEqual(pin["derived_from"], {
      "boot_url": upstream_url("20.9"),
      "boot_hash_raw": hashlib.sha256(self.base).hexdigest(),
      "system_hash_raw": self.system_hash, "agnos_py_blob": self.agnos_py,
      "agnos_py_blobs_reviewed": ["124f74efdc465fbd8d2a3a72fe4868ffb7d354e1"],
      "other_partitions": self.real_pin["derived_from"]["other_partitions"],
    })
    self.assertEqual(self.real_pin["derived_from"]["agnos_py_blobs_reviewed"], ["124f74efdc465fbd8d2a3a72fe4868ffb7d354e1"])
    self.assertEqual(self.calls, [upstream_url("20.9")] + [self.state["manual"][version]["derived_from"]["boot_url"]
                                                           for version in ("20.8", "20.7", "20.6")])
    for family in ("nightly", "release"):
      with self.subTest(family=family):
        upstream = self.future_upstream
        if family == "release":
          upstream = self.variant_many({"launch_chffrplus.sh": (compose.ROOT / "ref/release-staging/launch_chffrplus.sh").read_bytes()},
                                       upstream)
        patch_file = compose.ROOT / f"patches/apn-auth-{family}-agnos20.patch"
        self.assertEqual(compose.select_apn_patch(self.repo, upstream, family), patch_file)
        flags = ("--follow-mode", "off", "--apn", "auto", "--apn-family", family)
        result = self.gates_cli(upstream, "--skip-download", *flags, pin_file=pin_file)
        for gate in ("G1", "G2", "G3", "G5", "G7", "G9", "G10"):
          self.assertIn(f"{gate}: OK:", result.stdout)
        self.assertIn("G8: WARN:", result.stdout)
        self.assertIn(f"G5: OK: APN patch {patch_file.name} applies cleanly", result.stdout)
        commit, _ = self.cli("compose.py", upstream, "--apn", "auto", "--apn-family", family,
                             pin_file=pin_file).stdout.splitlines()
        launch = compose.blob(self.repo, commit, "launch_env.sh")
        self.assertIn(b'AGNOS_VERSION="20.9"', launch)
        self.assertEqual(compose.launch_values(launch),
                         ("20.9", "wpa3.sae=7", self.real_pin["boot"]["hash_raw"], self.real_pin["wpa_supplicant"]["stock_sha256"]))
        # The derived pin carries the 20.6 override rebuilt on stock 71b602d8.
        self.assertEqual(self.real_pin["modem"]["path"], str(modem_fixture.MODEM_206.relative_to(compose.ROOT)))
        self.assertEqual(compose.blob(self.repo, commit, "wpa3/modem.py"), modem_fixture.MODEM_206.read_bytes())
        self.assertEqual(compose.modem_values(launch), (modem_fixture.STOCK_206_SHA256, modem_fixture.SERVICE_SHA256,
                                                       self.real_pin["modem"]["sha256"]))
        compose.check_modem_bundle(self.repo, commit, resolved, required=True)
        with compose.temporary_index(self.repo, commit) as (env, _):
          compose.git(self.repo, "apply", "--cached", "--reverse", "--check", str(patch_file), env=env)
          compose.git(self.repo, "apply", "--cached", "--reverse", "--check", "--include=launch_chffrplus.sh",
                      str(compose.ROOT / "patches/launcher-modem-agnos20.patch"), env=env)
        message = compose.git(self.repo, "show", "-s", "--format=%B", commit).decode()
        self.assertIn("WPA3-AGNOS: agnos-20.6-wpa3.7\nWPA3-Pin: derived 20.9 from 20.6\n", message)
        self.assertIn(f"WPA3-APN-Patch: {patch_file.name} applied\n", message)
        manifest = json.loads(compose.blob(self.repo, commit, compose.MANIFEST))
        self.assertEqual(next(entry for entry in manifest if entry["name"] == "boot"), self.real_pin["boot"])
        self.assertEqual(next(entry for entry in manifest if entry["name"] == "system")["hash_raw"], self.system_hash)

  def test_209_changed_stock_kernel_holds(self):
    upstream = self.follow_upstream("20.9", mutate(self.base, PAGE + 12))
    rc, stdout, stderr, output = self.resolve_cli(upstream=upstream)
    self.assertEqual(rc, 1, stdout + stderr)
    self.assertEqual(stdout, "")
    self.assertIn("PIN: FAIL: kernel changed since 20.8, 20.7, 20.6, 20.5, 20.2, 20.1, 19.9, 19.8:", stderr)
    self.assertIn("outside build identity", stderr)
    self.assertNotIn("PIN: OK:", stderr)
    self.assertFalse(output.exists())

  def test_same_kernel_with_different_bootloaders_holds_in_all_modes(self):
    # All bases have an equivalent kernel. The first match (20.8) reviewed different bootloaders.
    upstream = self.follow_upstream("20.9", self.base, "20.6")
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, output = self.resolve_cli(mode, upstream)
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "PIN: FAIL: non-boot manifest entries differ from the reviewed pin: abl, xbl\n")
        self.assertFalse(output.exists())

  def test_20x_derived_base_selection_is_numeric_and_requires_equivalent_boot(self):
    self.assertEqual(sorted(("20.2", "20.10", "20.1"), key=pins.version_key), ["20.1", "20.2", "20.10"])
    for version in ("20.10", "20.11"):
      self.state["manual"][version] = deepcopy(self.state["manual"]["20.2"])
      # Pins for AGNOS after 20.8 must name their init system.
      self.state["manual"][version]["init"] = "systemd"
      self.set_base_stock(version, self.base)
    changed = mutate(self.base, PAGE + 12)
    self.set_base_stock("20.11", changed)
    # Give the older synthetic bases a partition review for this selection test.
    for pin in self.state["manual"].values():
      pin["derived_from"].setdefault("other_partitions", self.real_pin["derived_from"]["other_partitions"])
    for expected, compared in (("20.10", ("20.11", "20.10")),
                               ("20.8", ("20.11", "20.10", "20.8")),
                               ("20.7", ("20.11", "20.10", "20.8", "20.7")),
                               ("20.6", ("20.11", "20.10", "20.8", "20.7", "20.6")),
                               ("20.5", ("20.11", "20.10", "20.8", "20.7", "20.6", "20.5")),
                               ("20.2", ("20.11", "20.10", "20.8", "20.7", "20.6", "20.5", "20.2")),
                               ("20.1", ("20.11", "20.10", "20.8", "20.7", "20.6", "20.5", "20.2", "20.1"))):
      with self.subTest(base=expected):
        self.calls.clear()
        self.probe(expected)
        upstream = self.follow_upstream("20.12", self.base, expected)
        resolved = pins.resolve(lambda name: compose.blob(self.repo, upstream, name), self.state["manual"], self.fetch,
                                state=self.state, mode="off", branch="nightly")
        self.assertEqual((resolved["mode"], resolved["version"], resolved["base"]), ("derived", "20.12", expected))
        self.assertIsNone(resolved["pin"].get("withdrawn"))
        self.assertEqual(self.calls, [upstream_url("20.12")] +
                         [self.state["manual"][version]["derived_from"]["boot_url"] for version in compared])
        self.set_base_stock(expected, changed)

  def test_209_unprobed_system_is_pending_in_state_and_on(self):
    original = deepcopy(self.state)
    for mode in ("state", "on"):
      with self.subTest(mode=mode):
        rc, stdout, stderr, output = self.resolve_cli(mode)
        self.assertEqual(rc, 3, stdout + stderr)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, f"PIN: FOLLOW: probe {self.system_hash} system image has not been probed\n")
        self.assertFalse(output.exists())
        self.assertEqual(self.state, original)


if __name__ == "__main__":
  unittest.main()
