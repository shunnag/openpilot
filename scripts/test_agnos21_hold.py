#!/usr/bin/env python3
"""The deliberate AGNOS 21 hold (plan E, Phase A): system_probe.py v3 of the real AGNOS 21 image, the init-aware pin
schema, check_activation_probe in pins.py and gate G10 ("overrides can activate on this image")."""
from copy import deepcopy
import hashlib
import json
import unittest
from unittest.mock import patch

import compose
import follow_state as fs
import gates
# Import the module, not the class: a TestCase class in this module's namespace would run again here.
import test_agnos20_follow as follow20
from test_agnos20_follow import SYSTEMD_V3
import test_modem_agnos20 as modem_fixture

# system_probe.py v3 of the AGNOS 21 system image (agnos-builder f46029dac, system-61269e0a....img.xz).
FIXTURE = compose.ROOT / "scripts/fixtures/agnos21-system-probe-v3.json"
NETWORKD_STOCK = "52422cbb4c1b6e4c046300db83559375e4d21ee02f2d205a0bb5afe62f0db831"
MODEM_STOCK = "0e1746c266dfecc893e43d01e3aefe7adc9d15ff62b841da8e6d8f3b7f27173b"
SERVICES_SH = "99e104b38b35a4828fc1bfade3d50236af176973e34447181f8184c8045d4313"
# The frame covers the top-level statements too since Phase B1 (lines 13, 14 and 154 and where the service lines sit).
FRAME = "31eae8a66ed4b141516730fc8d1afdb85429c61a0f013914084a15fa42a3b516"
# /usr/comma/services.sh lines 166 and 168 of f46029dac.
LINES = {"networkd": "run_service background root networkd /usr/bin/python3 -IB /usr/comma/networkd.py",
         "modem": "run_service background comma modem /usr/bin/python3 -u /usr/comma/modem.py"}
HOLD = "AGNOS 21 runs runit; base pin 20.8 was reviewed for systemd: the overrides cannot activate, a manual pin is needed"
NOPERM = next(patch for patch in compose.LAUNCHER_PATCHES if patch.name == "launcher-wpa3-noperm.patch")


def fixture_record():
  """The probe as follow state keeps it: keyed by the raw system hash, without the hashes."""
  return {key: value for key, value in json.loads(FIXTURE.read_text()).items() if key not in ("hash", "hash_raw")}


def line_sha256(name):
  return hashlib.sha256(LINES[name].encode()).hexdigest()


def runit_pin(pin, networkd=True):
  """A hypothetical runit pin made from a 20.x one: init, the services.sh frame, the modem block keyed by its service
  line (an override names its patch on runit) and (unless networkd is False or a dict) a networkd override block."""
  pin = deepcopy(pin)
  pin.update(init="runit", service_frame_sha256=FRAME)
  if "modem" in pin:
    pin["modem"].pop("service_sha256")
    pin["modem"]["service_line_sha256"] = line_sha256("modem")
    if "override" not in pin["modem"] and "helper" not in pin["modem"]:
      pin["modem"]["patch"] = "userspace/modem/agnos-21/modem.patch"
  if networkd is True:
    networkd = {"path": compose.NETWORKD_OVERRIDE_PATH, "sha256": "a" * 64, "stock_sha256": NETWORKD_STOCK,
                "patch": "patches/ui-wpa3-networkd.patch", "service_line_sha256": line_sha256("networkd")}
  if networkd:
    pin["networkd"] = networkd
  return pin


class TestAgnos21Probe(unittest.TestCase):
  def test_fixture_is_the_real_image(self):
    data = json.loads(FIXTURE.read_text())
    self.assertEqual(data, {
      "hash": "19a0eb9789de2af41b2f486a563f9c625bb92667ce12fa415d7b5aedb5e22a5d",
      "hash_raw": "61269e0a0e8acc7cf30b433b416f21a5e1af28a6c10ddaf41ff7c9b30d9df57d",
      "stock_wpa_sha256": "b0f1c8ee9bb32153faed468c68390db4691b252ffd6a90e6d3d7b49f4d106bdd",
      "dpkg_version": "2:2.10-21ubuntu0.4", "changelog_head": None, "kernel_modules_present": False,
      "stock_modem_sha256": MODEM_STOCK, "modem_service_sha256": None,
      "init": "runit", "wpa_supplicant_unit": False, "stock_networkd_sha256": NETWORKD_STOCK,
      "services_sh_sha256": SERVICES_SH, "service_lines": LINES, "service_frame_sha256": FRAME,
      "probed_by": "system_probe.py v3",
    })

  def test_v3_validates_beside_v1_v2_and_systemd_v3_records(self):
    state = fs.load()
    probed = {record["probed_by"] for record in state["system_probe"].values()}
    self.assertTrue({"system_probe.py v1", "system_probe.py v2"} <= probed)
    systemd = {**state["system_probe"][state["manual"]["20.8"]["derived_from"]["system_hash_raw"]], **SYSTEMD_V3}
    state["system_probe"].update({"9" * 64: fixture_record(), "8" * 64: systemd})
    fs.validate(state)

  def test_invalid_v3_records_are_rejected(self):
    state = fs.load()
    v2 = state["system_probe"][state["manual"]["20.8"]["derived_from"]["system_hash_raw"]]
    record = fixture_record()
    cases = [
      ({key: value for key, value in record.items() if key != "service_frame_sha256"}, "v3 needs every v2 and v3 key"),
      ({key: value for key, value in record.items() if key != "stock_modem_sha256"}, "v3 needs every v2 and v3 key"),
      ({**v2, "init": "systemd"}, "v3 needs every v2 and v3 key"),
      ({**v2, "changelog_head": None}, "changelog_head"),
      ({**record, "init": "upstart"}, "probe.init"),
      ({**record, "wpa_supplicant_unit": 1}, "wpa_supplicant_unit"),
      ({**record, "stock_networkd_sha256": "f" * 63}, "stock_networkd_sha256"),
      ({**record, "service_lines": {**LINES, "ui": "run_service app comma ui x"}}, "service_lines"),
      ({**record, "service_lines": {"networkd": LINES["networkd"]}}, "service_lines"),
      ({**record, "service_lines": {**LINES, "modem": ""}}, "service_lines.modem"),
      ({**record, "service_lines": {**LINES, "modem": "exec modem.py"}}, "service_lines.modem"),
      ({**record, "services_sh_sha256": None}, "without services.sh"),
    ]
    for value, reason in cases:
      with self.subTest(reason=reason, value=value):
        broken = deepcopy(state)
        broken["system_probe"]["9" * 64] = value
        with self.assertRaisesRegex(ValueError, reason):
          fs.validate(broken)
    # A v3 record of a systemd image has no services.sh: null lines and frame are valid.
    ok = deepcopy(state)
    ok["system_probe"]["9" * 64] = {**v2, **SYSTEMD_V3}
    fs.validate(ok)


class TestActivationProbe(unittest.TestCase):
  def setUp(self):
    self.state = fs.load()
    self.pin = deepcopy(self.state["manual"]["20.8"])
    self.v2 = self.state["system_probe"][self.pin["derived_from"]["system_hash_raw"]]

  def check(self, record, version="21", pin=None, base="20.8"):
    self.state["system_probe"].pop("9" * 64, None)
    if record is not None:
      self.state["system_probe"]["9" * 64] = record
    fs.check_activation_probe(base, pin or self.pin, version, "9" * 64, self.state)

  def test_runit_image_holds_every_systemd_base(self):
    for version in ("20.8", "20.6", "19.9", "19.8"):
      pin = deepcopy(self.state["manual"][version])
      for without_modem in (False, True):
        if without_modem:
          pin.pop("modem", None)
        with self.subTest(base=version, modem=not without_modem), self.assertRaises(ValueError) as caught:
          self.check(fixture_record(), pin=pin, base=version)
        self.assertNotIsInstance(caught.exception, fs.FollowNeeded)
        self.assertEqual(str(caught.exception), HOLD.replace("20.8", version))

  def test_versions_after_208_need_a_v3_record(self):
    with self.assertRaises(fs.FollowNeeded) as caught:
      self.check(None)
    self.assertEqual((caught.exception.kind, caught.exception.key, caught.exception.detail),
                     ("probe", "9" * 64, "system image has not been probed"))
    with self.assertRaisesRegex(ValueError, r"probed without the init system \(system_probe.py v2\): AGNOS 21 needs a "
                                            r"system_probe.py v3 record before base pin 20.8's overrides can be derived"):
      self.check(self.v2)
    self.check({**self.v2, **SYSTEMD_V3})
    self.check({**self.v2, **SYSTEMD_V3}, version="20.9")
    with self.assertRaisesRegex(ValueError, "AGNOS 21 runs unknown; base pin 20.8 was reviewed for systemd"):
      self.check({**self.v2, **SYSTEMD_V3, "init": "unknown"})

  def test_versions_up_to_208_keep_v1_v2_records_for_systemd_bases(self):
    for version in ("20.8", "20.1", "19.9"):
      with self.subTest(version=version):
        self.check(self.v2, version=version)
        self.check(None, version=version)
        with self.assertRaisesRegex(ValueError, f"AGNOS {version} runs runit"):
          self.check(fixture_record(), version=version)

  def test_explicit_init_is_compared_and_needs_v3(self):
    runit = runit_pin(self.pin)
    self.check(fixture_record(), pin=runit, base="21")
    with self.assertRaisesRegex(ValueError, "AGNOS 21.1 runs systemd; base pin 21 was reviewed for runit"):
      self.check({**self.v2, **SYSTEMD_V3}, version="21.1", pin=runit, base="21")
    for version in ("20.8", "21.1"):
      with self.subTest(version=version):
        with self.assertRaisesRegex(ValueError, "probed without the init system"):
          self.check(self.v2, version=version, pin={**self.pin, "init": "systemd"}, base="20.8")
        with self.assertRaises(fs.FollowNeeded):
          self.check(None, version=version, pin={**self.pin, "init": "systemd"})

  def test_runit_modem_and_networkd_blocks_follow_the_probe(self):
    runit = runit_pin(self.pin)
    self.state["system_probe"]["9" * 64] = fixture_record()
    # The 20.8 modem block keeps 20.6's stock modem.py: the 21 image's differs.
    with self.assertRaisesRegex(ValueError, r"stock /usr/comma/modem.py changed since the base pin"):
      fs.check_modem_probe(runit["modem"], "9" * 64, self.state, "runit", FRAME)
    runit["modem"]["stock_sha256"] = MODEM_STOCK
    fs.check_modem_probe(runit["modem"], "9" * 64, self.state, "runit", FRAME)
    fs.check_networkd_probe(runit["networkd"], "9" * 64, self.state, FRAME)
    for changes, names in (({"stock_networkd_sha256": "e" * 64}, "/usr/comma/networkd.py"),
                           ({"service_lines": {**LINES, "networkd": LINES["networkd"] + " -v"}}, "networkd service line"),
                           ({"service_lines": None}, "networkd service line"),
                           ({"service_frame_sha256": "e" * 64}, "services.sh frame"),
                           ({"service_frame_sha256": None, "stock_networkd_sha256": None},
                            "/usr/comma/networkd.py and services.sh frame")):
      with self.subTest(changes=changes):
        self.state["system_probe"]["9" * 64] = {**fixture_record(), **changes}
        with self.assertRaisesRegex(ValueError, f"stock {names} changed since the base pin: the pinned networkd block needs review"):
          fs.check_networkd_probe(runit["networkd"], "9" * 64, self.state, FRAME)
    self.state["system_probe"]["9" * 64] = self.v2
    with self.assertRaisesRegex(ValueError, r"probed without the runit service frame \(probe v1/v2\)"):
      fs.check_networkd_probe(runit["networkd"], "9" * 64, self.state, FRAME)
    self.state["system_probe"].pop("9" * 64)
    with self.assertRaises(fs.FollowNeeded):
      fs.check_networkd_probe(runit["networkd"], "9" * 64, self.state, FRAME)


class TestPinSchema(unittest.TestCase):
  def setUp(self):
    self.pins = json.loads((compose.ROOT / "agnos/pins.json").read_text())

  def test_existing_pins_leave_init_implied(self):
    for version, pin in self.pins.items():
      with self.subTest(version=version):
        self.assertNotIn("init", pin)
        self.assertLessEqual(compose.version_tuple(version), compose.INIT_IMPLIED_UNTIL)
        compose.validate_pin(version, pin)

  def test_pins_after_208_name_their_init(self):
    pin = self.pins["20.8"]
    with self.assertRaisesRegex(ValueError, "pin 21: missing init"):
      compose.validate_pin("21", pin)
    compose.validate_pin("21", pin, reviewed="20.8")  # a derived pin carries its base's review
    compose.validate_pin("21", {**pin, "init": "systemd"})
    with self.assertRaisesRegex(ValueError, "init must be one of systemd, runit"):
      compose.validate_pin("21", {**pin, "init": "upstart"})

  def test_runit_schema(self):
    pin = self.pins["20.8"]
    compose.validate_pin("21", runit_pin(pin))
    compose.validate_pin("21", runit_pin(pin, networkd=False))
    compose.validate_pin("21", runit_pin(pin, networkd={"override": "none", "stock_sha256": NETWORKD_STOCK}))
    for broken, reason in (
      ({**runit_pin(pin), "service_frame_sha256": None}, "service_frame_sha256"),
      ({key: value for key, value in runit_pin(pin).items() if key != "service_frame_sha256"}, "service_frame_sha256"),
      ({**pin, "service_frame_sha256": FRAME}, "runit pins only"),
      ({**pin, "networkd": runit_pin(pin)["networkd"]}, "runit pins only"),
      ({**runit_pin(pin), "modem": pin["modem"]}, "modem"),
      (runit_pin(pin, networkd={"override": "none"}), "networkd object without an override"),
      (runit_pin(pin, networkd={**runit_pin(pin)["networkd"], "extra": 1}), "unexpected networkd keys"),
      (runit_pin(pin, networkd={**runit_pin(pin)["networkd"], "stock_sha256": "x"}), "networkd.stock_sha256"),
      (runit_pin(pin, networkd={**runit_pin(pin)["networkd"], "path": "../outside"}), ""),
    ):
      with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
        compose.validate_pin("21", broken)
    for form in (pin["modem"], {"override": "none", "stock_sha256": "1" * 64, "service_sha256": "2" * 64}):
      runit = {**form, "service_line_sha256": form["service_sha256"]}
      runit.pop("service_sha256")
      if "override" not in form:
        # On runit the override is "reviewed stock + patch", like the networkd override: its block names the patch
        with self.assertRaisesRegex(ValueError, "missing modem.patch"):
          compose.validate_modem(runit, "runit")
        for path in ("../outside", ""):
          with self.assertRaises(ValueError):
            compose.validate_modem({**runit, "patch": path}, "runit")
        runit["patch"] = "userspace/modem/agnos-21/modem.patch"
        with self.assertRaisesRegex(ValueError, "unexpected modem keys"):
          compose.validate_modem({**runit, "extra": 1}, "runit")
        with self.assertRaisesRegex(ValueError, "unexpected modem keys"):
          compose.validate_modem({**form, "patch": runit["patch"]})
      compose.validate_modem(runit, "runit")
      with self.assertRaises(ValueError):
        compose.validate_modem(form, "runit")
      with self.assertRaises(ValueError):
        compose.validate_modem(runit)

  def test_every_launcher_form_is_registered_for_its_init_system(self):
    forms = {*compose.LAUNCHER_PATCHES, compose.MODEM_LAUNCHER_PATCH, compose.APN_HELPER_LAUNCHER_PATCH}
    runit = (*compose.RUNIT_LAUNCHER_PATCHES, compose.MODEM_RUNIT_LAUNCHER_PATCH)
    self.assertEqual(compose.LAUNCHER_INIT, {**{patch.name: "systemd" for patch in forms},
                                             **{patch.name: "runit" for patch in runit}})
    # The modem form is stacked on the runit form, so only the latter is chosen by "exactly one applies"
    self.assertEqual(compose.RUNIT_LAUNCHER_PATCHES, (compose.LAUNCHER_RUNIT_PATCH,))
    self.assertIsNone(compose.launcher_init_problem(forms, "systemd"))
    self.assertIsNone(compose.launcher_init_problem(runit, "runit"))
    self.assertEqual(compose.launcher_init_problem([compose.MODEM_RUNIT_LAUNCHER_PATCH], "systemd"),
                     "launcher-modem-runit.patch is for runit")
    self.assertEqual(compose.launcher_init_problem([compose.MODEM_LAUNCHER_PATCH], "runit"),
                     "launcher-modem-agnos20.patch is for systemd")
    self.assertEqual(compose.launcher_init_problem([NOPERM], "runit"), "launcher-wpa3-noperm.patch is for systemd")
    self.assertEqual(compose.launcher_init_problem([compose.LAUNCHER_RUNIT_PATCH], "systemd"), "launcher-wpa3-runit.patch is for runit")


class TestAgnos21Hold(unittest.TestCase):
  setUpClass = classmethod(modem_fixture.TestAgnos20Compose.setUpClass.__func__)
  cli = classmethod(modem_fixture.TestAgnos20Compose.cli.__func__)
  variant_many = follow20.TestAgnos20Follow.variant_many
  apn_upstream = follow20.TestAgnos20Follow.apn_upstream
  modern_fixture = follow20.TestAgnos20Follow.modern_fixture
  setUp = follow20.TestAgnos20Follow.setUp
  set_base_stock = follow20.TestAgnos20Follow.set_base_stock
  follow_upstream = follow20.TestAgnos20Follow.follow_upstream
  fetch = follow20.TestAgnos20Follow.fetch
  resolve_cli = follow20.TestAgnos20Follow.resolve_cli
  gates_cli = follow20.TestAgnos20Follow.gates_cli

  def test_21_probe_against_the_208_base_holds_in_every_mode(self):
    self.state["system_probe"][self.system_hash] = fixture_record()
    upstream = self.follow_upstream("21", self.base, "20.8")
    for without_modem in (False, True):
      if without_modem:
        # check_activation_probe runs for every base, not only for one with a modem block to compare.
        del self.state["manual"]["20.8"]["modem"]
      for mode in fs.MODES:
        with self.subTest(modem=not without_modem, mode=mode):
          rc, stdout, stderr, output = self.resolve_cli(mode, upstream)
          self.assertEqual((rc, stdout, stderr), (1, "", f"PIN: FAIL: {HOLD}\n"))
          self.assertFalse(output.exists())

  def derived_21(self):
    """A derived 21 pin from 20.8, as if the 21 image ran systemd, and its pin file."""
    self.state["system_probe"][self.system_hash] = {**self.state["system_probe"][self.real_208["derived_from"]["system_hash_raw"]],
                                                     **SYSTEMD_V3}
    upstream = self.follow_upstream("21", self.base, "20.8")
    rc, stdout, stderr, pin_file = self.resolve_cli("off", upstream)
    self.assertEqual((rc, stdout), (0, "PIN: OK: derived 21 from 20.8\n"), stderr)
    return upstream, json.loads(pin_file.read_text()), pin_file

  def g10(self, resolved, record, upstream, apn="off", tree=None, launcher=NOPERM):
    state = {"system_probe": {} if record is None else {self.system_hash: record}}
    with compose.temporary_index(self.repo, tree or upstream) as (env, _):
      return gates.check_g10(self.repo, env, resolved, launcher, apn, state, self.system_hash)

  def test_g10_holds_a_runit_pin_without_a_networkd_override_in_every_mode(self):
    upstream, resolved, pin_file = self.derived_21()
    resolved["pin"] = runit_pin(resolved["pin"], networkd=False)
    pin_file.write_text(json.dumps(resolved, sort_keys=True, indent=2) + "\n")
    for record, expected in (
      (fixture_record(), "pin agnos-20.8-wpa3.8 is for runit but ships no networkd override"),
      (self.state["system_probe"][self.real_208["derived_from"]["system_hash_raw"]],
       f"AGNOS 21 system {self.system_hash} was probed without the init system (system_probe.py v2); "
       "pin agnos-20.8-wpa3.8 is for runit and needs a system_probe.py v3 record"),
    ):
      self.state["system_probe"][self.system_hash] = record
      # G10 itself, with the runit launcher form selected (test_agnos21_runit.py runs the CLI on a tree it fits).
      with self.subTest(record=record["probed_by"]), self.assertRaises(ValueError) as caught:
        self.g10(resolved, record, upstream, launcher=compose.LAUNCHER_RUNIT_PATCH)
      self.assertTrue(str(caught.exception).startswith(expected), str(caught.exception))
      # Through the CLI on this fixture, whose launcher no runit form fits, G3 holds it first.
      for mode in fs.MODES:
        with self.subTest(record=record["probed_by"], mode=mode):
          result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, pin_file=pin_file, check=False)
          self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
          self.assertTrue(result.stderr.startswith("G3: FAIL: no launcher patch applies: launcher-wpa3-runit.patch: "),
                          result.stderr)
          self.assertNotIn("G10: OK", result.stdout)

  def test_g10_checks_each_activation_step(self):
    upstream, resolved, _ = self.derived_21()
    systemd_v3 = self.state["system_probe"][self.system_hash]
    v2 = self.state["system_probe"][self.real_208["derived_from"]["system_hash_raw"]]
    ok = self.g10(resolved, systemd_v3, upstream)
    self.assertEqual(ok, "G10: OK: AGNOS 21 image runs systemd (probe v3); launcher-wpa3-noperm.patch for systemd; "
                         "no networkd.py in the tree (NetworkManager)")
    label = "pin agnos-20.8-wpa3.8"
    runit = deepcopy(resolved)
    runit["pin"] = runit_pin(resolved["pin"])
    runit["pin"]["modem"]["stock_sha256"] = MODEM_STOCK
    cases = (
      # A systemd pin derived for AGNOS 21: the probe decides, on every path.
      (resolved, None, f"AGNOS 21 system {self.system_hash} has not been probed; {label} is for systemd"),
      (resolved, v2, "was probed without the init system (system_probe.py v2)"),
      (resolved, fixture_record(), f"AGNOS 21 image runs runit but {label} is for systemd"),
      (resolved, {**systemd_v3, "init": "unknown"}, f"AGNOS 21 image runs unknown but {label} is for systemd"),
      (resolved, {**systemd_v3, "wpa_supplicant_unit": False}, "no wpa_supplicant.service"),
      # A runit pin: the probe must be v3 and runit, and match the networkd and modem blocks and the frame.
      (runit, None, "has not been probed"),
      (runit, v2, "probed without the init system"),
      (runit, systemd_v3, f"AGNOS 21 image runs systemd but {label} is for runit"),
      (runit, {**fixture_record(), "stock_networkd_sha256": "e" * 64}, f"differs from {label}: stock /usr/comma/networkd.py"),
      (runit, {**fixture_record(), "service_lines": None}, "networkd service line, modem service line"),
      (runit, {**fixture_record(), "service_frame_sha256": None}, "services.sh frame"),
      (runit, {**fixture_record(), "service_lines": {**LINES, "modem": LINES["modem"] + " x"}}, ": modem service line"),
      (runit, {**fixture_record(), "stock_modem_sha256": "e" * 64}, f"differs from {label}: stock /usr/comma/modem.py"),
      # The same on the pinned path (pins.py compares the probe with the pin only for a derived pin)
      ({**runit, "mode": "pinned"}, {**fixture_record(), "stock_modem_sha256": "e" * 64},
       f"differs from {label}: stock /usr/comma/modem.py"),
      ({**runit, "mode": "pinned"}, {**fixture_record(), "service_lines": {**LINES, "modem": LINES["modem"] + " x"}},
       ": modem service line"),
      # Everything matches: the selected launcher forms are for systemd.
      (runit, fixture_record(), "AGNOS 21 image runs runit but launcher-wpa3-noperm.patch is for systemd"),
    )
    for subject, record, reason in cases:
      with self.subTest(init=compose.pin_init(subject["pin"]), record=record and record["probed_by"], reason=reason):
        with self.assertRaises(ValueError) as caught:
          self.g10(subject, record, upstream)
        self.assertIn(reason, str(caught.exception))
    # apn auto adds the modem launcher: on runit its runit form, so only the selected systemd form is named.
    with self.assertRaises(ValueError) as caught:
      self.g10(runit, fixture_record(), upstream, apn="auto")
    self.assertEqual(str(caught.exception), "AGNOS 21 image runs runit but launcher-wpa3-noperm.patch is for systemd")
    # With a launcher registered for runit, the last step still holds: this pin's networkd override is not a reviewed
    # file, and nothing is composed (test_agnos21_runit.py covers the composed AGNOS networkd override).
    with patch.dict(compose.LAUNCHER_INIT, {NOPERM.name: "runit"}), \
         self.assertRaisesRegex(ValueError, "networkd override wpa3/networkd.py"):
      self.g10(runit, fixture_record(), upstream)

  def test_g10_finds_the_sae_change_in_the_networkd_that_runs(self):
    upstream, resolved, _ = self.derived_21()
    record = self.state["system_probe"][self.system_hash]
    for body, ok in ((b"# networkd without the SAE change\n", False),
                     (('\n'.join(compose.NETWORKD_SAE_MARKERS) + '\n').encode(), True)):
      with compose.temporary_index(self.repo, upstream) as (env, _):
        compose.put_blob(self.repo, env, compose.NETWORKD_PATH, body, mode="100755")
        tree = compose.git(self.repo, "commit-tree", compose.git(self.repo, "write-tree", env=env).decode().strip(),
                           data=b"networkd\n", env=self.identity).decode().strip()
      with self.subTest(ok=ok):
        if ok:
          self.assertTrue(self.g10(resolved, record, upstream, tree=tree).endswith(f"SAE change in {compose.NETWORKD_PATH}"))
        else:
          with self.assertRaisesRegex(ValueError, f"the SAE change is not in {compose.NETWORKD_PATH}"):
            self.g10(resolved, record, upstream, tree=tree)

  def test_g10_on_the_pinned_path(self):
    pinned = {"mode": "pinned", "version": "20.8", "pin": self.real_208}
    v2 = self.state["system_probe"][self.real_208["derived_from"]["system_hash_raw"]]
    upstream = self.modern_upstream
    for record in (None, v2, {**v2, **SYSTEMD_V3}):
      with self.subTest(record=record and record["probed_by"]):
        self.assertTrue(self.g10(pinned, record, upstream).startswith("G10: OK: AGNOS 20.8"))
    # A probe that shows another init system holds even a pinned tree.
    with self.assertRaisesRegex(ValueError, "AGNOS 20.8 image runs runit but pin agnos-20.8-wpa3.8 is for systemd"):
      self.g10(pinned, fixture_record(), upstream)
    # A pinned 21 pin that leaves init implied cannot even be stored (validate_pin), and G10 needs a v3 record for it.
    with self.assertRaisesRegex(ValueError, "has not been probed"):
      self.g10({"mode": "pinned", "version": "21", "pin": {**self.real_208, "init": "systemd"}}, None, upstream)


if __name__ == "__main__":
  unittest.main()
