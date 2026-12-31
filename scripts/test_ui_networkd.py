#!/usr/bin/env python3
"""Offline checks of the networkd UI form (openpilot #39719): selection, tethering, composition and input identity."""
import hashlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import compose
import gates
import test_compose as compose_fixture
import test_modem_agnos20 as agnos20_fixture
from test_ui_worker import NETWORKMANAGER, SECURITY_TEST, WIFI, UiWorkerHelpers, patch_paths

# networkd.py and wifi_manager.py of upstream 9d2c41b2f (#39719), verbatim. #39719 also removed networkmanager.py.
FIXTURE = compose.ROOT / "scripts/fixtures/openpilot-39719"
UPSTREAM_BLOBS = {compose.NETWORKD_PATH: "37ae111310d7229d9fb67cad3565c266bf1b470c", WIFI: "d281661f44b740479c092d3c17ddef1968149834"}
NETWORKD_TEST = "openpilot/system/tests/test_networkd_wpa3.py"
TETHER_TEST = "openpilot/system/ui/lib/tests/test_tethering_nat.py"
G5_NETWORKD = ("G5: OK: UI patch ui-wpa3-networkd.patch applies cleanly\n"
               "G5: OK: tethering patch not needed (networkd adds the NAT rule)\n")
NAT_LINE = b'  if not all(run("iptables", "-t", table, "-A", *rule) for table, rule in HOTSPOT_RULES):\n'


def sha(path):
  return hashlib.sha256(path.read_bytes()).hexdigest()


class NetworkdHelpers(UiWorkerHelpers):
  def networkd_variant(self, upstream=None, replace=()):
    # Upstream #39719 on top of a fixture tree: networkd.py and its WifiManager, without networkmanager.py.
    with compose.temporary_index(self.repo, upstream or self.upstream) as (env, _):
      for path in UPSTREAM_BLOBS:
        data = (FIXTURE / Path(path).name).read_bytes()
        for old, new in replace:
          if path == compose.NETWORKD_PATH:
            self.assertEqual(data.count(old), 1)
            data = data.replace(old, new)
        compose.put_blob(self.repo, env, path, data, mode="100755" if path == compose.NETWORKD_PATH else "100644")
      compose.git(self.repo, "update-index", "--index-info", data=b"0 " + b"0" * 40 + b"\t" + NETWORKMANAGER.encode() + b"\n", env=env)
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
      return compose.git(self.repo, "commit-tree", tree, data=b"Upstream networkd\n", env=self.identity).decode().strip()


class TestUiNetworkdPatch(NetworkdHelpers, unittest.TestCase):
  setUpClass = classmethod(compose_fixture.TestCompose.setUpClass.__func__)
  cli = classmethod(compose_fixture.TestCompose.cli.__func__)
  variant_many = compose_fixture.TestCompose.variant_many
  worker_variant = compose_fixture.TestCompose.worker_variant
  apn_upstream = compose_fixture.TestCompose.apn_upstream

  def test_fixture_is_upstream(self):
    for path, oid in UPSTREAM_BLOBS.items():
      self.assertEqual(compose.git(self.repo, "hash-object", str(FIXTURE / Path(path).name)).decode().strip(), oid, path)

  def test_registered_after_the_old_forms_with_narrow_paths(self):
    # ui-wpa3-agnos-networkd.patch (networkd in AGNOS, test_agnos21_final.py) comes after this form
    self.assertEqual(compose.UI_PATCHES, (compose.UI_PATCH, compose.UI_WORKER_PATCH, compose.UI_NETWORKD_PATCH,
                                          compose.UI_AGNOS_NETWORKD_PATCH))
    data = compose.UI_NETWORKD_PATCH.read_bytes()
    self.assertTrue(data.startswith(b"From "))
    self.assertIn(b"\nFrom: shunnag <5158650+shunnag@users.noreply.github.com>\n", data)
    self.assertEqual(patch_paths(data), {WIFI, compose.NETWORKD_PATH, NETWORKD_TEST})
    # The allow-list is exactly what the UI forms change.
    self.assertEqual(compose.UI_ALLOWED, set().union(*(patch_paths(p.read_bytes()) for p in compose.UI_PATCHES)))
    self.assertFalse(compose.TETHER_ALLOWED & {compose.NETWORKD_PATH, NETWORKD_TEST})

  def test_forms_are_exclusive_and_selection_is_read_only(self):
    for upstream in (self.networkd_variant(), self.networkd_variant(self.worker_variant()), self.networkd_variant(self.apn_upstream())):
      with self.subTest(upstream=upstream), compose.temporary_index(self.repo, upstream) as (env, _):
        before = compose.git(self.repo, "write-tree", env=env)
        self.assertEqual(compose.select_ui_patch(self.repo, env), (compose.UI_NETWORKD_PATCH, "applies cleanly"))
        self.assertEqual(compose.git(self.repo, "write-tree", env=env), before)
        for applied in (False, True):
          for candidate in compose.UI_PATCHES[:2]:
            for reverse in ((), ("--reverse",)):
              with self.assertRaises(subprocess.CalledProcessError):
                compose.git(self.repo, "apply", "--cached", "--check", *reverse, str(candidate), env=env)
          if not applied:
            self.assertEqual(compose.apply_ui(self.repo, env), "applied")
        self.assertEqual(compose.select_ui_patch(self.repo, env), (compose.UI_NETWORKD_PATCH, "already applied"))
    # NetworkManager trees never take it.
    for upstream in (self.upstream, self.worker_variant()):
      with self.subTest(upstream=upstream), compose.temporary_index(self.repo, upstream) as (env, _):
        for reverse in ((), ("--reverse",)):
          with self.assertRaises(subprocess.CalledProcessError):
            compose.git(self.repo, "apply", "--cached", "--check", *reverse, str(compose.UI_NETWORKD_PATCH), env=env)
        self.assertFalse(compose.networkd_nat(self.repo, env))

  def test_compose_uses_the_frozen_networkd_composer_digest(self):
    upstream = self.networkd_variant()
    result = self.cli("gates.py", upstream, "--skip-download")
    self.assertIn("G5: OK: UI patch ui-wpa3-networkd.patch applies cleanly\n", result.stdout)
    commit, inputs = self.cli("compose.py", upstream).stdout.splitlines()
    self.assertEqual(self.cli("compose.py", upstream, "--inputs-only").stdout.strip(), inputs)
    self.assertEqual(compose.compose(self.repo, upstream, self.resolved), (commit, inputs))
    # The fork's other changes stay those of the old tree; the UI changes are the networkd form's.
    ui = {WIFI, NETWORKMANAGER, SECURITY_TEST, compose.NETWORKD_PATH, NETWORKD_TEST}
    self.assertEqual(self.changed(upstream, commit) - ui, self.changed(self.upstream, self.commit) - ui)
    self.assertEqual(self.changed(upstream, commit) & ui, {WIFI, compose.NETWORKD_PATH, NETWORKD_TEST})
    for path in sorted(self.changed(upstream, commit) - ui):
      if compose.git(self.repo, "ls-tree", commit, "--", path):
        self.assertEqual(compose.blob(self.repo, commit, path), compose.blob(self.repo, self.commit, path), path)
    inputs, payload = self.payload(upstream, self.resolved)
    launcher = compose.select_launcher_patch(self.repo, upstream)
    self.assertEqual(payload["patches"], {launcher.name: sha(launcher), compose.UI_NETWORKD_PATCH.name: sha(compose.UI_NETWORKD_PATCH)})
    # Frozen at the composer that composed a3acfa9ed (sha256 cfad04b0...), so a later compose.py edit keeps the identity.
    self.assertEqual(payload["compose.py"], compose.NETWORKD_COMPOSE_SHA256)
    with patch.object(compose, "__file__", str(compose.ROOT / "scripts/gates.py")):
      self.assertEqual(compose.compose_inputs(self.repo, upstream, self.resolved), inputs)
      # Trees that take the old forms keep their frozen composer digest.
      self.assertEqual(compose.compose_inputs(self.repo, self.upstream, self.resolved), self.inputs)


class TestUiNetworkdAgnos20(NetworkdHelpers, unittest.TestCase):
  setUpClass = classmethod(agnos20_fixture.TestAgnos20Compose.setUpClass.__func__)
  cli = classmethod(agnos20_fixture.TestAgnos20Compose.cli.__func__)
  variant_many = agnos20_fixture.TestAgnos20Compose.variant_many
  variant = agnos20_fixture.TestAgnos20Compose.variant
  v0112_variant = agnos20_fixture.TestAgnos20Compose.v0112_variant
  snd_variant = agnos20_fixture.TestAgnos20Compose.snd_variant
  noperm_variant = agnos20_fixture.TestAgnos20Compose.noperm_variant
  apn_upstream = agnos20_fixture.TestAgnos20Compose.apn_upstream
  modern_fixture = agnos20_fixture.TestAgnos20Compose.modern_fixture
  worker_variant = compose_fixture.TestCompose.worker_variant

  def published_like(self):
    # Like the published nightly: noperm launcher, #39339 worker forms, raylib_nb APN forms.
    nb, resolved = self.modern_fixture(raylib_nb=True)
    old = self.worker_variant(self.noperm_variant(nb))
    pin_file = self.work / "networkd-pin.json"
    pin_file.write_text(json.dumps(resolved))
    return old, resolved, pin_file

  def test_networkd_tree_composes_without_a_tethering_form(self):
    old, resolved, pin_file = self.published_like()
    upstream = self.networkd_variant(old)
    for family, candidates in compose.APN_AGNOS20_PATCHES.items():
      with self.subTest(family=family):
        old_commit, _ = compose.compose(self.repo, old, resolved, "apply", "auto", family)
        _, old_payload = self.payload(old, resolved, "apply", "auto", family)
        self.assertEqual(old_payload["compose.py"], compose.NOPERM_COMPOSE_SHA256)
        self.assertEqual(old_payload["tether_patch_name"], compose.TETHER_WORKER_PATCH.name)
        commit, inputs = compose.compose(self.repo, upstream, resolved, "apply", "auto", family)
        new_inputs, payload = self.payload(upstream, resolved, "apply", "auto", family)
        self.assertEqual(new_inputs, inputs)
        self.assertEqual(payload["compose.py"], compose.NETWORKD_COMPOSE_SHA256)
        self.assertEqual((payload["tether"], payload["tether_patch"]), ("apply", compose.TETHER_NETWORKD))
        self.assertNotIn("tether_patch_name", payload)
        self.assertEqual(set(payload["patches"]), {compose.LAUNCHER_NOPERM_PATCH.name, compose.UI_NETWORKD_PATCH.name})
        message = compose.git(self.repo, "show", "-s", "--format=%B", commit).decode()
        self.assertIn("WPA3-Launcher-Patch: launcher-wpa3-noperm.patch\n"
                      "WPA3-Tethering-Patch: not needed (networkd adds the NAT rule)\n"
                      f"WPA3-APN-Patch: {candidates[1].name} applied\n", message)
        compose.check_modem_bundle(self.repo, commit, resolved, required=True)
        # The same fork changes as the published tree, less tethering's test, with the networkd form's UI files.
        ui = {WIFI, NETWORKMANAGER, SECURITY_TEST, TETHER_TEST, compose.NETWORKD_PATH, NETWORKD_TEST}
        self.assertEqual(self.changed(upstream, commit) - ui, self.changed(old, old_commit) - ui)
        self.assertEqual(self.changed(upstream, commit) & ui, {WIFI, compose.NETWORKD_PATH, NETWORKD_TEST})
        for path in sorted(self.changed(upstream, commit) - ui):
          if compose.git(self.repo, "ls-tree", commit, "--", path):
            self.assertEqual(compose.blob(self.repo, commit, path), compose.blob(self.repo, old_commit, path), path)
        self.assertIn(NAT_LINE, compose.blob(self.repo, commit, compose.NETWORKD_PATH))
        result = self.cli("gates.py", upstream, "--skip-download", "--tether", "apply", "--apn", "auto", "--apn-family", family,
                          pin_file=pin_file)
        self.assertIn(G5_NETWORKD + f"G5: OK: APN patch {candidates[1].name} applies cleanly\n", result.stdout)
        self.assertIn("G9: OK:", result.stdout)
        self.assertEqual(self.cli("compose.py", upstream, "--tether", "apply", "--apn", "auto", "--apn-family", family, "--inputs-only",
                                  pin_file=pin_file).stdout.strip(), inputs)
        with patch.object(compose, "__file__", str(compose.ROOT / "scripts/gates.py")):
          self.assertEqual(compose.compose_inputs(self.repo, upstream, resolved, "apply", "auto", family), inputs)
          _, frozen = self.payload(old, resolved, "apply", "auto", family)
          self.assertEqual(frozen, old_payload)

  def assert_tether_hold(self, upstream, resolved, pin_file, reason):
    with compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env)
      before = compose.git(self.repo, "write-tree", env=env)
      for check in (False, True):
        with self.assertRaisesRegex(ValueError, reason):
          compose.apply_tether(self.repo, env, check=check)
      self.assertEqual(compose.git(self.repo, "write-tree", env=env), before)
    for action in (compose.compose, compose.compose_inputs):
      with self.assertRaisesRegex(ValueError, reason):
        action(self.repo, upstream, resolved, "apply", "auto", "nightly")
    with patch("sys.stdout", new_callable=io.StringIO), patch("sys.stderr", new_callable=io.StringIO) as stderr:
      self.assertEqual(gates.run_gates(self.repo, upstream, pin_file, skip_download=True, tether="apply", apn="auto"), 1)
    self.assertIn("G5: FAIL:", stderr.getvalue())
    self.assertIn(reason, stderr.getvalue())
    # Without tethering nothing looks at the NAT lines.
    compose.compose(self.repo, upstream, resolved, "off", "auto", "nightly")

  def test_tethering_detection_is_narrow(self):
    old, resolved, pin_file = self.published_like()
    for old_line, new_line in ((NAT_LINE, NAT_LINE.replace(b'"iptables"', b'"iptables-nft"')),
                               (b'"-j", "MASQUERADE"]),\n', b'"-j", "SNAT"]),\n'),
                               (b'HOTSPOT_IP = "192.168.43.1"\n', b'HOTSPOT_IP = "192.168.44.1"\n')):
      with self.subTest(line=old_line):
        drifted = self.networkd_variant(old, replace=((old_line, new_line),))
        self.assert_tether_hold(drifted, resolved, pin_file, "hotspot NAT is not the reviewed plain iptables on AGNOS >= 20")
    # Plain iptables is iptables-nft before AGNOS 20.
    upstream = self.networkd_variant(old)
    launch_env = compose.blob(self.repo, upstream, "launch_env.sh")
    self.assertEqual(launch_env.count(b'"20.1"'), 1)
    older = self.variant_many({"launch_env.sh": launch_env.replace(b'"20.1"', b'"19.9"')}, upstream)
    with compose.temporary_index(self.repo, older) as (env, _):
      compose.apply_ui(self.repo, env)
      with self.assertRaisesRegex(ValueError, "human review required"):
        compose.select_tether_patch(self.repo, env)
    # A tethering form that still applies to a networkd tree is a surprise too.
    forward = self.work / "tether-forward.patch"
    forward.write_text('diff --git a/new.py b/new.py\nnew file mode 100644\n--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+pass\n')
    with patch.object(compose, "TETHER_PATCH", forward), compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env)
      with self.assertRaisesRegex(ValueError, "^tethering patch applies to a networkd tree; human review required: "):
        compose.select_tether_patch(self.repo, env)
    # The reviewed tree: no form, nothing applied.
    with compose.temporary_index(self.repo, upstream) as (env, _):
      compose.apply_ui(self.repo, env)
      before = compose.git(self.repo, "write-tree", env=env)
      self.assertTrue(compose.networkd_nat(self.repo, env))
      self.assertIsNone(compose.select_tether_patch(self.repo, env))
      for check in (False, True):
        self.assertEqual(compose.apply_tether(self.repo, env, check=check), compose.TETHER_NETWORKD_RESULT)
      self.assertEqual(compose.git(self.repo, "write-tree", env=env), before)


if __name__ == "__main__":
  unittest.main()
