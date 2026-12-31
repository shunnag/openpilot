#!/usr/bin/env python3
"""AGNOS 21 as built from agnos-builder c0cc69819 (system image e78b911a..., openpilot #39739 at fa21ef620): a second
basis beside the reviewed f46029dac one, for the networkd side (R0 intake, R1 networkd override).

R0: the new stock files (follow/reference/agnos21-c0cc69819/), the image's services.sh
(scripts/fixtures/agnos-builder-c0cc69819/), openpilot fa21ef620's launcher files (scripts/fixtures/openpilot-fa21ef620/,
byte-equal to the ea07984c1 ones) and the system_probe.py v3 record of the image
(scripts/fixtures/agnos21-system-probe-v3-e78b911a.json).
R1: userspace/networkd/agnos-21-c0cc69819/{networkd.patch,networkd.py}, the 12/24 networkd override rebased onto the new
stock, with the same fork behaviour, run against both overrides.
The test-fixture pin scripts/fixtures/agnos-21-runit-e78b911a-modem-none.json (not a candidate pin) proves that the
networkd side composes; the modem block is the existing "override": "none" form.

Nothing of the old basis is changed or re-pointed here: test_agnos21_hold.py, test_agnos21_runit.py and
test_modem_agnos21.py keep testing it."""
from collections import Counter
import ast
from contextlib import contextmanager, ExitStack
from copy import deepcopy
import configparser
import hashlib
import importlib.util
import json
import logging
import os
from pathlib import Path
import py_compile
import re
import socket
import subprocess
import sys
import symtable
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compose
import follow_state as fs
import system_probe
import test_agnos20_follow as follow20
# Modules, not TestCase classes: a TestCase class in this module's namespace would run again here.
import test_agnos21_hold as hold
import test_agnos21_runit as runit
import test_ui_networkd as ui_networkd

ROOT = compose.ROOT
# R0: system_probe.py v3 of system-e78b911a....img.xz (openpilot fa21ef620's manifest), and what it was checked against.
NEW_FIXTURE = ROOT / "scripts/fixtures/agnos21-system-probe-v3-e78b911a.json"
NEW_SERVICES_SH = ROOT / "scripts/fixtures/agnos-builder-c0cc69819/services.sh"
NEW_REFERENCE = ROOT / "follow/reference/agnos21-c0cc69819/networkd.py"
NEW_MODEM_REFERENCE = ROOT / "follow/reference/agnos21-c0cc69819/modem.py"
FA = ROOT / "scripts/fixtures/openpilot-fa21ef620"
SYSTEM_HASH = "fe7bbd832d44d46bc6cc20574ed132ee2a2ca1f0c31c7eb3f7a043b7fbb464e2"
SYSTEM_HASH_RAW = "e78b911a6661b205d236cf3250139be4cd672e9eaab7e9b07c5509d003f13b33"
NETWORKD_STOCK = "67609fc716b859e4e4f3ab4f33807986589edba19cff6fa310885e1776930363"
MODEM_STOCK = "6c999eace4b192cb513d57f9086755a0db44afbfc241761d0bb90619f2930ef4"
SERVICES_SH = "b3336c8fdbed101553f5903e5b6422723f02cd1f5c7690d76a172d1fa879159e"
FRAME = "59a9372e2cff3663ca8c06da7082ff101224c31454c7a9f60a4f9e662f13de3d"
# git blob ids of userspace/root/usr/comma/<file> at agnos-builder c0cc69819e214ad04435e8a901b29e7161167894 (GitHub
# contents API, 12/29); the image's files have the same ids.
BUILDER_BLOBS = {NEW_REFERENCE: "18513d7468a03490fe88a6eb0f1ab752bccd3526",
                 NEW_MODEM_REFERENCE: "aae4416ac01cda6bfa9a9c48aa64ccb86da4bc59",
                 NEW_SERVICES_SH: "6d6af84ab84848d3e2b783fe5bf95144ec7023c9"}
# R1
NEW_OVERRIDE = ROOT / "userspace/networkd/agnos-21-c0cc69819/networkd.py"
NEW_PATCH = ROOT / "userspace/networkd/agnos-21-c0cc69819/networkd.patch"
NEW_OVERRIDE_SHA256 = "8b92371405d85265bd746559e78826a484b1c89826172959842aa0aa1b5e22a5"
FIXTURE_PIN = ROOT / "scripts/fixtures/agnos-21-runit-e78b911a-modem-none.json"
# The only lines the fork adds or removes differently from the 12/24 patch: the stock line under them changed (the
# "-s" comment in start_supplicant, and id_str in do_connect now comes from stock's get_metered()). Old -> new.
FORK_DELTA_ADDED = {
  '    self.supplicant_started = run("wpa_supplicant", "-B", "-s", "-D", "nl80211", "-i", IFACE, "-c", str(conf))  # -s: to the journal':
  '    self.supplicant_started = run("wpa_supplicant", "-B", "-s", "-D", "nl80211", "-i", IFACE, "-c", str(conf))  # -s: to syslog',
  "    nid = self.ctrl.add_network({\"id_str\": '\"0\"', **client_settings(ssid, password, hidden, sae)})":
  "    nid = self.ctrl.add_network({\"id_str\": f'\"{get_metered(cp)}\"', **client_settings(ssid, password, hidden, sae)})",
}
FORK_DELTA_REMOVED = {
  '    run("wpa_supplicant", "-B", "-s", "-D", "nl80211", "-i", IFACE, "-c", str(conf))  # -s: to the journal':
  '    run("wpa_supplicant", "-B", "-s", "-D", "nl80211", "-i", IFACE, "-c", str(conf))  # -s: to syslog',
  "    nid = self.ctrl.add_network({\"id_str\": '\"0\"', **client_settings(ssid, password, hidden)})":
  "    nid = self.ctrl.add_network({\"id_str\": f'\"{get_metered(cp)}\"', **client_settings(ssid, password, hidden)})",
}
G10_NEW = ("G10: OK: AGNOS 21 image runs runit (probe v3); launcher-wpa3-runit.patch for runit; SAE change in "
           "wpa3/networkd.py 8b9237140 = reviewed stock 67609fc71 + networkd.patch, launcher row for it, "
           "ui-wpa3-networkd-marker.patch stacked\n")
G9_NONE = ("G9: OK: AGNOS 21 pins no modem override: no APN-auth UI, wpa3/modem.py or modem launcher "
           "(launcher-modem-runit.patch ships only with one)\n")
# Both overrides with their stock: the same behaviour cases run on each.
BASES = {"f46029dac": (runit.OVERRIDE, runit.REFERENCE), "c0cc69819": (NEW_OVERRIDE, NEW_REFERENCE)}
# stop_hotspot() was the last line of the stock reset() before #805 removed the function: kept in a rebase, it raises
# NameError at the first reset(). The anchor is the fork's line before it.
TRAP_ANCHOR = "      self.sae: bool | None = None  # whether this wpa_supplicant can do SAE, once it said\n"


def new_record():
  """The new probe as follow state keeps it: keyed by the raw system hash, without the hashes."""
  return {key: value for key, value in json.loads(NEW_FIXTURE.read_text()).items() if key not in ("hash", "hash_raw")}


def fixture_pin():
  return json.loads(FIXTURE_PIN.read_text())["21"]


def git_blob(data):
  return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def load(path, name=None):
  """The module at path, without writing a __pycache__ beside it."""
  spec = importlib.util.spec_from_file_location(name or f"networkd_{hashlib.sha256(str(path).encode()).hexdigest()[:8]}", path)
  module = importlib.util.module_from_spec(spec)
  saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True
  try:
    spec.loader.exec_module(module)
  finally:
    sys.dont_write_bytecode = saved
  return module


def trapped_copy(directory):
  """The new override with stock's removed stop_hotspot() call left in reset(), as a careless rebase would keep it."""
  text = NEW_OVERRIDE.read_text()
  assert text.count(TRAP_ANCHOR) == 1
  path = Path(directory) / "trapped_networkd.py"
  path.write_text(text.replace(TRAP_ANCHOR, TRAP_ANCHOR + "      stop_hotspot()\n"))
  return path


def undefined_names(source):
  """Names the module loads that nothing defines: globals no module-level statement binds and that are not builtins,
  and self.<attribute> reads in a class's methods that the class neither defines nor assigns. A NameError or
  AttributeError that py_compile cannot see."""
  top = symtable.symtable(source, "networkd.py", "exec")
  defined = {symbol.get_name() for symbol in top.get_symbols() if symbol.is_assigned() or symbol.is_imported()}
  builtins = set(dir(__builtins__) if not isinstance(__builtins__, dict) else __builtins__)
  # Python 3.14+ (PEP 649): the compiler's own name for annotations evaluated under a condition, not the module's
  builtins.add("__conditional_annotations__")
  missing = {symbol.get_name() for symbol in top.get_symbols()
             if symbol.is_referenced() and symbol.get_name() not in defined | builtins}

  def walk(table):
    for child in table.get_children():
      for symbol in child.get_symbols():
        if symbol.is_referenced() and symbol.is_global() and symbol.get_name() not in defined | builtins:
          missing.add(symbol.get_name())
      walk(child)

  walk(top)
  for node in ast.walk(ast.parse(source)):
    if not isinstance(node, ast.ClassDef):
      continue
    attributes = {target.id for item in node.body for target in
                  ([item.target] if isinstance(item, ast.AnnAssign) else item.targets if isinstance(item, ast.Assign) else [])
                  if isinstance(target, ast.Name)}
    attributes |= {item.name for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))}
    reads = set()
    for item in ast.walk(node):
      if isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name) and item.value.id == "self":
        (attributes.add if isinstance(item.ctx, ast.Store) else reads.add)(item.attr)
      elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Attribute) and \
          isinstance(item.target.value, ast.Name) and item.target.value.id == "self":
        attributes.add(item.target.attr)
    missing |= {f"{node.name}.{name}" for name in reads - attributes}
  return missing


class TestIntake(unittest.TestCase):
  """R0: every file of the new basis is what the image e78b911a... carries, and the probe record says so."""

  def test_probe_fixture_is_the_new_image(self):
    self.assertEqual(json.loads(NEW_FIXTURE.read_text()), {
      "hash": SYSTEM_HASH, "hash_raw": SYSTEM_HASH_RAW,
      "stock_wpa_sha256": "b0f1c8ee9bb32153faed468c68390db4691b252ffd6a90e6d3d7b49f4d106bdd",
      "dpkg_version": "2:2.10-21ubuntu0.4", "changelog_head": None, "kernel_modules_present": False,
      "stock_modem_sha256": MODEM_STOCK, "modem_service_sha256": None,
      "init": "runit", "wpa_supplicant_unit": False, "stock_networkd_sha256": NETWORKD_STOCK,
      "services_sh_sha256": SERVICES_SH, "service_lines": hold.LINES, "service_frame_sha256": FRAME,
      "probed_by": "system_probe.py v3",
    })

  def test_probe_record_follows_from_the_files(self):
    record = new_record()
    text = NEW_SERVICES_SH.read_text()
    self.assertEqual(hashlib.sha256(NEW_SERVICES_SH.read_bytes()).hexdigest(), record["services_sh_sha256"])
    self.assertEqual(system_probe.service_lines(text), record["service_lines"])
    self.assertEqual(system_probe.service_frame(text), record["service_frame_sha256"])
    self.assertEqual(hashlib.sha256(NEW_REFERENCE.read_bytes()).hexdigest(), record["stock_networkd_sha256"])
    self.assertEqual(hashlib.sha256(NEW_MODEM_REFERENCE.read_bytes()).hexdigest(), record["stock_modem_sha256"])
    # The service lines are the old ones word for word (now lines 200 and 202); only the frame moved.
    lines = text.split("\n")
    self.assertEqual([lines.index(hold.LINES[name]) + 1 for name in ("networkd", "modem")], [200, 202])
    self.assertNotEqual(record["service_frame_sha256"], hold.FRAME)
    for path, blob in BUILDER_BLOBS.items():
      self.assertEqual(git_blob(path.read_bytes()), blob, path)
    # A valid v3 record beside the old one and the reviewed records
    state = fs.load()
    state["system_probe"].update({SYSTEM_HASH_RAW: record, "9" * 64: hold.fixture_record()})
    fs.validate(state)

  def test_openpilot_fa21ef620_launcher_files_are_the_ea07984c1_ones(self):
    for path, blob in runit.EA_BLOBS.items():
      name = Path(path).name
      self.assertEqual(git_blob((FA / name).read_bytes()), blob, path)
      self.assertEqual((FA / name).read_bytes(), (runit.EA / name).read_bytes(), name)

  def test_the_reviewed_stock_of_each_basis_is_found_by_its_hash(self):
    for name, digest, path in (("networkd.py", hold.NETWORKD_STOCK, runit.REFERENCE),
                               ("networkd.py", NETWORKD_STOCK, NEW_REFERENCE),
                               ("modem.py", hold.MODEM_STOCK, runit.MODEM_OVERRIDE.parents[3] / "follow/reference/agnos21/modem.py"),
                               ("modem.py", MODEM_STOCK, NEW_MODEM_REFERENCE)):
      with self.subTest(name=name, digest=digest[:9]):
        self.assertEqual(compose.stock_reference(name, digest), path)


class TestNewOverride(unittest.TestCase):
  """R1, statically: the new override is the new stock plus the patch, and the fork's lines are the 12/24 ones."""

  def test_override_is_the_new_stock_plus_the_patch(self):
    pin = fixture_pin()
    data = NEW_OVERRIDE.read_bytes()
    self.assertEqual(hashlib.sha256(data).hexdigest(), NEW_OVERRIDE_SHA256)
    self.assertEqual(pin["networkd"]["sha256"], NEW_OVERRIDE_SHA256)
    self.assertEqual(compose.networkd_patched(pin["networkd"]), data)
    self.assertEqual(compose.networkd_source(pin), data)
    text = NEW_PATCH.read_text()
    self.assertEqual({line.split(" b/")[-1] for line in text.splitlines() if line.startswith("diff --git ")},
                     {compose.NETWORKD_PATCH_TARGET})
    # A strict apply (no fuzz, no whitespace fixes) of the patch to the reviewed stock gives the override.
    with tempfile.TemporaryDirectory() as directory:
      target = Path(directory) / compose.NETWORKD_PATCH_TARGET
      target.parent.mkdir(parents=True)
      target.write_bytes(NEW_REFERENCE.read_bytes())
      for command in (["init", "-q"], ["apply", "--check", str(NEW_PATCH)], ["apply", str(NEW_PATCH)]):
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *command], cwd=directory, check=True, capture_output=True)
      self.assertEqual(target.read_bytes(), data)
    # The same 18 hunks as the 12/24 patch.
    self.assertEqual(text.count("\n@@ "), runit.OVERRIDE_PATCH.read_text().count("\n@@ "))
    self.assertEqual(text.count("\n@@ "), 18)

  def test_the_fork_lines_are_the_old_patchs_except_where_stock_changed_under_them(self):
    old_added, old_removed = runit.patch_lines(runit.OVERRIDE_PATCH, compose.NETWORKD_PATCH_TARGET)
    added, removed = runit.patch_lines(NEW_PATCH, compose.NETWORKD_PATCH_TARGET)
    self.assertEqual(Counter(old_added) - Counter(added), Counter(FORK_DELTA_ADDED.keys()))
    self.assertEqual(Counter(added) - Counter(old_added), Counter(FORK_DELTA_ADDED.values()))
    self.assertEqual(Counter(old_removed) - Counter(removed), Counter(FORK_DELTA_REMOVED.keys()))
    self.assertEqual(Counter(removed) - Counter(old_removed), Counter(FORK_DELTA_REMOVED.values()))
    # Each changed fork line is its stock line with the fork's change, exactly as before.
    new_stock = NEW_REFERENCE.read_text().splitlines()
    for line in FORK_DELTA_REMOVED.values():
      self.assertIn(line, new_stock)
    # Nothing the stock removed is still used, and the runit additions are all there.
    self.assertNotIn("stop_hotspot", NEW_OVERRIDE.read_text())
    self.assertEqual(Counter(runit.RUNIT_ADDED) - Counter(added), Counter())

  def test_compiles_and_imports_what_the_stock_imports(self):
    with tempfile.TemporaryDirectory() as directory:
      py_compile.compile(str(NEW_OVERRIDE), cfile=str(Path(directory) / "networkd.pyc"), doraise=True)
    imports = lambda data: sorted(re.findall(r"^(?:import|from) [^\n]+", data, re.M))
    self.assertEqual(imports(NEW_OVERRIDE.read_text()), imports(NEW_REFERENCE.read_text()))

  def test_every_name_it_uses_is_defined(self):
    for basis, (override, reference) in BASES.items():
      for path in (override, reference):
        with self.subTest(basis=basis, file=path.name, stock=path == reference):
          self.assertEqual(undefined_names(path.read_text()), set())
    # The sweep sees the trap that py_compile does not.
    with tempfile.TemporaryDirectory() as directory:
      trapped = trapped_copy(directory)
      py_compile.compile(str(trapped), cfile=str(Path(directory) / "t.pyc"), doraise=True)
      self.assertEqual(undefined_names(trapped.read_text()), {"stop_hotspot"})
    self.assertEqual(undefined_names(NEW_OVERRIDE.read_text().replace("self.supports_sae()", "self.supports_sae2()", 1)),
                     {"Networkd.supports_sae2"})

  def test_each_basis_refuses_the_other_ones_parts(self):
    new, old = fixture_pin(), runit.candidate()
    # Neither patch applies strictly to the other basis's stock: networkd_source stops at the apply
    for networkd in ({**new["networkd"], "stock_sha256": old["networkd"]["stock_sha256"]},
                     {**old["networkd"], "stock_sha256": NETWORKD_STOCK},
                     {**new["networkd"], "patch": old["networkd"]["patch"]}):
      with self.subTest(networkd=networkd), self.assertRaises(subprocess.CalledProcessError) as caught:
        compose.networkd_source({**new, "networkd": networkd})
      self.assertIn(b"patch does not apply", caught.exception.stderr)
    with self.assertRaisesRegex(ValueError, "SHA-256 differs from pin"):
      compose.networkd_source({**new, "networkd": {**new["networkd"], "sha256": old["networkd"]["sha256"]}})
    with self.assertRaisesRegex(ValueError, "SHA-256 differs from pin"):
      compose.networkd_source({**old, "networkd": {**old["networkd"], "sha256": NEW_OVERRIDE_SHA256}})


class Sandbox:
  """One networkd module with its paths in a scratch directory, wlan0 as its one interface, and run(), the clock and
  select() under the test's control. run_policy(cmd) answers run(); umount -l of the supplicant drops its mountinfo line."""

  def __init__(self, module, directory, stack):
    self.module, self.dir, self.calls, self.now = module, Path(directory), [], [1000.0]
    root = self.dir
    module.RUN = root / "run"
    module.RUN.mkdir()
    module.SOCKET, module.RESOLV_CONF = module.RUN / "socket", module.RUN / "resolv.conf"
    module.CELLULAR_DNS, module.NETPLAN, module.NETPLAN_KEYFILES = root / "modem.dns", root / "netplan", root / "nm"
    module.KEYFILE_DIR, module.CTRL_PATH = str(root / "keyfiles"), str(root / "ctrl")
    os.mkdir(module.KEYFILE_DIR)
    module.SUPPLICANT_FAILED, module.SUPPLICANT_FALLBACK = str(root / "failed"), str(root / "run/wpa3/supplicant_fallback")
    module.MOUNTINFO = str(root / "mountinfo")
    if hasattr(module, "IP_FORWARD"):  # #805: networkd writes /proc/sys/net/ipv4/ip_forward itself
      module.IP_FORWARD = root / "ip_forward"
    # The fork's wpa_supplicant, bound over the stock one: the first wpa_supplicant on PATH, mounted over itself
    bin_dir = root / "bin"
    bin_dir.mkdir()
    module.SUPPLICANT = str(bin_dir / "wpa_supplicant")
    Path(module.SUPPLICANT).write_bytes(b"#!/bin/sh\nexit 0\n# the fork's\n")
    os.chmod(module.SUPPLICANT, 0o755)
    self.digest = hashlib.sha256(Path(module.SUPPLICANT).read_bytes()).hexdigest()
    self.bind()
    stack.enter_context(patch.dict(os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}))
    self.processes = False  # what pgrep -x wpa_supplicant finds
    self.umount_works = True
    self.start_works = True  # what run() answers for wpa_supplicant -B
    module.run = self.run
    stack.enter_context(patch("time.monotonic", lambda: self.now[0]))
    stack.enter_context(patch("shutil.chown", lambda *args, **kwargs: None))
    stack.enter_context(patch("socket.if_nameindex", lambda: [(3, "wlan0")]))
    stack.enter_context(patch("select.select", lambda *args: ([], [], [])))
    try:
      socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET).close()
    except OSError:  # macOS has no AF_UNIX SOCK_SEQPACKET
      stack.enter_context(patch.object(socket, "SOCK_SEQPACKET", socket.SOCK_STREAM))

    class SysPath(type(Path())):
      def read_text(self, *args, **kwargs):
        return "0x1003\n" if str(self) == "/sys/class/net/wlan0/flags" else super().read_text(*args, **kwargs)

    module.Path = SysPath
    # Close the servers of the Networkd objects the test makes
    networkds = []

    class Networkd(module.Networkd):
      def __init__(self):
        super().__init__()
        networkds.append(self)

    module.Networkd = Networkd
    stack.callback(lambda: [networkd.server.close() for networkd in networkds])

  def bind(self):
    target = os.fsencode(os.path.realpath(self.module.SUPPLICANT))
    Path(self.module.MOUNTINFO).write_bytes(b"36 25 0:30 / " + target + b" rw - fake fake rw\n")

  def mounted(self):
    return os.fsencode(os.path.realpath(self.module.SUPPLICANT)) in Path(self.module.MOUNTINFO).read_bytes()

  def run(self, *cmd, may_fail=False):
    self.calls.append(cmd)
    if cmd[0] == "pgrep":
      return self.processes
    if cmd[0] == "wpa_supplicant":
      return self.start_works
    if cmd[:2] == ("umount", "-l") and self.umount_works:
      Path(self.module.MOUNTINFO).write_bytes(b"")
    return True

  def tick(self, seconds):
    self.now[0] += seconds


@contextmanager
def sandbox(path):
  with tempfile.TemporaryDirectory(prefix="nd") as directory, ExitStack() as stack:
    yield Sandbox(load(path), directory, stack)


class TestOverrideRuns(unittest.TestCase):
  """R1, run: reset(), the supplicant fallback and its record, through step() too, on both overrides. A NameError or
  AttributeError of a stock name the rebase lost fails here (the trapped copy proves it)."""

  def started(self, box):
    """A Networkd as main() makes it, after the first reset of wlan0."""
    networkd = box.module.Networkd()
    networkd.reset("wlan0")
    return networkd

  def test_reset_completes(self):
    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        networkd = self.started(box)
        self.assertEqual((networkd.sae, networkd.unbound, networkd.running, networkd.saved), (None, None, False, {}))
        self.assertIn(("ip", "-4", "addr", "flush", "dev", "wlan0") + (() if basis == "f46029dac" else ()), [c[:6] for c in box.calls])
        if basis == "c0cc69819":
          self.assertEqual(box.module.IP_FORWARD.read_text(), "0")  # stock's drop(): never forward without the hotspot
          self.assertNotIn("iptables", {c[0] for c in box.calls})
    with tempfile.TemporaryDirectory() as directory, sandbox(trapped_copy(directory)) as box:
      networkd = box.module.Networkd()
      with self.assertRaisesRegex(NameError, "stop_hotspot"):
        networkd.reset("wlan0")

  def failed_once(self, box, networkd, after=1):
    """wpa_supplicant started, then failed: the step's OSError path calls supplicant_failed()."""
    networkd.supplicant_started = True
    box.tick(after)
    networkd.supplicant_failed()

  def test_three_failures_in_60_s_go_back_to_stock_and_record_after_30_s(self):
    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        networkd = self.started(box)
        for _ in range(2):
          self.failed_once(box, networkd)
        self.assertTrue(box.mounted())
        self.assertIsNone(networkd.unbound)
        with self.assertLogs(box.module.log, "ERROR") as logs:
          self.failed_once(box, networkd)
        self.assertIn(f"the WPA3 fork's wpa_supplicant {box.digest} failed 3 times in 60 s, going back to the stock one", logs.output[0])
        self.assertIn(("umount", "-l", box.module.SUPPLICANT), box.calls)
        self.assertFalse(box.mounted())
        self.assertEqual((networkd.unbound, networkd.failures), (box.digest, []))
        self.assertEqual(Path(box.module.SUPPLICANT_FALLBACK).read_text(), box.digest + "\n")
        self.assertFalse(os.path.exists(box.module.SUPPLICANT_FAILED))
        # The stock one starts and answers: no record before SUPPLICANT_UP s, then one
        networkd.supplicant_started, networkd.started_at = True, box.now[0]
        box.tick(29)
        networkd.supplicant_up()
        self.assertFalse(os.path.exists(box.module.SUPPLICANT_FAILED))
        box.tick(2)
        networkd.supplicant_up()
        self.assertEqual(Path(box.module.SUPPLICANT_FAILED).read_text(), f"{box.digest} networkd\n")
        self.assertIsNone(networkd.unbound)
        networkd.supplicant_up()
        self.assertEqual(Path(box.module.SUPPLICANT_FAILED).read_text(), f"{box.digest} networkd\n")  # once

  def test_no_record_when_the_stock_one_fails_too(self):
    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        networkd = self.started(box)
        with self.assertLogs(box.module.log, "ERROR"):
          for _ in range(3):
            self.failed_once(box, networkd)
        self.assertEqual(networkd.unbound, box.digest)
        networkd.supplicant_started, networkd.started_at = True, box.now[0]
        box.tick(10)
        with self.assertLogs(box.module.log, "WARNING") as logs:
          networkd.reset("wlan0")  # before SUPPLICANT_UP s: Wi-Fi itself, not the fork's binary
        self.assertIn("Wi-Fi fails with the stock wpa_supplicant too", logs.output[0])
        self.assertIsNone(networkd.unbound)
        box.tick(60)
        networkd.supplicant_up()
        self.assertFalse(os.path.exists(box.module.SUPPLICANT_FAILED))
        # The marker stays: the launcher binds it no more in this boot
        self.assertEqual(Path(box.module.SUPPLICANT_FALLBACK).read_text(), box.digest + "\n")

  def test_what_is_not_a_failure_of_the_fork_binary(self):
    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        networkd = self.started(box)
        box.processes = True  # it hangs, or something else went wrong: not counted
        for _ in range(3):
          self.failed_once(box, networkd)
        box.processes = False
        for _ in range(3):  # never ran (the conf could not be written): not counted
          networkd.supplicant_started = None
          networkd.supplicant_failed()
        self.assertEqual(networkd.failures, [])
        self.failed_once(box, networkd)
        self.failed_once(box, networkd, after=61)  # out of the window
        self.failed_once(box, networkd)
        self.assertTrue(box.mounted())
        self.assertEqual(len(networkd.failures), 2)
        # Unbinding fails: no marker and no record, it did not go back to stock
        box.umount_works = False
        with self.assertLogs(box.module.log, "WARNING") as logs:
          self.failed_once(box, networkd)
        self.assertIn(f"couldn't unbind the failed wpa_supplicant {box.digest}", "\n".join(logs.output))
        self.assertTrue(box.mounted())
        self.assertEqual((networkd.unbound, networkd.failures), (None, []))
        self.assertFalse(os.path.exists(box.module.SUPPLICANT_FALLBACK))
        # Not the fork's binary on PATH (stock, unbound): never unbound
        box.umount_works = True
        Path(box.module.MOUNTINFO).write_bytes(b"")
        box.calls.clear()
        for _ in range(3):
          self.failed_once(box, networkd)
        self.assertNotIn(("umount", "-l", box.module.SUPPLICANT), box.calls)
        self.assertIsNone(networkd.unbound)

  def test_step_takes_the_fallback_path(self):
    # wpa_supplicant -B "works" but its control socket never comes: three steps, three failures, back to stock.
    class WpaCtrl:
      def __init__(self):
        raise FileNotFoundError("ctrl")

    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        box.module.WpaCtrl = WpaCtrl
        networkd = box.module.Networkd()
        with self.assertLogs(box.module.log, "WARNING") as logs:
          for _ in range(3):
            networkd.step()
            box.tick(2)
        self.assertEqual(sum(c[0] == "wpa_supplicant" for c in box.calls), 3)
        self.assertEqual(networkd.unbound, box.digest)
        self.assertEqual(Path(box.module.SUPPLICANT_FALLBACK).read_text(), box.digest + "\n")
        self.assertEqual(sum("wpa_supplicant: FileNotFoundError" in line for line in logs.output), 3)
    with tempfile.TemporaryDirectory() as directory, sandbox(trapped_copy(directory)) as box:
      box.module.WpaCtrl = WpaCtrl
      networkd = box.module.Networkd()
      with self.assertRaisesRegex(NameError, "stop_hotspot"):
        networkd.step()  # main() would log "going on" and try again forever: no state, no Wi-Fi

  def test_a_start_that_fails_or_hangs_counts(self):
    """run() answers False when wpa_supplicant -B fails, or with #805's run() when it hangs 20 s: that start counts as
    a failure of the fork's binary (supplicant_started False, not None), like one whose control socket never comes."""
    class WpaCtrl:
      def __init__(self):
        raise FileNotFoundError("ctrl")

    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), sandbox(override) as box:
        box.module.WpaCtrl = WpaCtrl
        box.start_works = False
        networkd = box.module.Networkd()
        with self.assertLogs(box.module.log, "WARNING"):
          for _ in range(2):
            networkd.step()
            box.tick(2)
          self.assertEqual(len(networkd.failures), 2)
          self.assertIsNone(networkd.unbound)
          networkd.step()
        self.assertEqual(sum(c[0] == "wpa_supplicant" for c in box.calls), 3)
        self.assertEqual(networkd.unbound, box.digest)
        self.assertEqual(Path(box.module.SUPPLICANT_FALLBACK).read_text(), box.digest + "\n")
    # The new stock's run(): a hang is False (and logged), not a wait without end
    module = load(NEW_OVERRIDE)
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(["wpa_supplicant"], 20)), \
         self.assertLogs(module.log, "ERROR") as logs:
      self.assertIs(module.run("wpa_supplicant", "-B"), False)
    self.assertIn("wpa_supplicant -B hangs", logs.output[0])


class TestSaeBehaviour(unittest.TestCase):
  """The fork's SAE rules, the same on both overrides; for a network that is not SAE each override asks wpa_supplicant
  for what its own stock asks."""

  def test_settings(self):
    for basis, (override, _) in BASES.items():
      module = load(override)
      with self.subTest(basis=basis):
        self.assertEqual(module.client_settings("home", "pass word", False, True),
                         {"ssid": b"home".hex(), "scan_ssid": "0", "key_mgmt": "SAE", "ieee80211w": "2",
                          "sae_password": b"pass word".hex()})
        psk = module.client_settings("home", "pass word", False)
        self.assertEqual((psk["key_mgmt"], psk["ieee80211w"]), ("WPA-PSK WPA-PSK-SHA256", "1"))
        self.assertEqual(module.client_settings("open", "", False, True)["key_mgmt"], "NONE")
        for flags, sae_only, takes_psk in (("[WPA2-SAE-CCMP][ESS]", True, False),
                                           ("[WPA2-SAE+FT/SAE-CCMP][ESS]", True, False),
                                           ("[WPA2-FT/SAE-CCMP][ESS]", False, False),
                                           ("[WPA2-PSK+SAE-CCMP][ESS]", False, True),
                                           ("[WPA2-PSK-CCMP][ESS]", False, True),
                                           ("[WPA2-FT/PSK-CCMP][ESS]", False, False),
                                           ("[ESS]", False, False)):
          self.assertEqual((module.sae_only(flags), module.takes_psk(flags)), (sae_only, takes_psk), flags)
        cp = module.new_keyfile("home", "password1", sae=True)
        self.assertTrue(module.is_sae(cp))
        self.assertEqual(cp["wifi-security"]["key-mgmt"], "sae")
        self.assertFalse(module.is_sae(module.new_keyfile("home", "password1")))
        self.assertEqual(module.get_password(cp), "password1")

  def connect(self, path, ssid, password, hidden, networks, saved=None, capability="OPEN SHARED LEAP SAE"):
    module = load(path)
    networkd = module.Networkd.__new__(module.Networkd)
    added, selected = [], []

    class Ctrl:
      def add_network(self, settings):
        added.append(settings)
        return 7

      def request(self, command):
        assert command == "GET_CAPABILITY auth_alg"
        return capability

    networkd.__dict__.update(ctrl=Ctrl(), networks=networks, saved=saved or {}, sae=None, temporary=None)
    networkd.select = lambda *args, **kwargs: selected.append((args, kwargs))
    networkd.do_connect(ssid, password, hidden)
    return module, added[0], selected[0]

  def test_do_connect_takes_sae_only_for_wpa3_only_networks(self):
    sae_only = [("1", "-40", "[WPA2-SAE-CCMP][ESS]", "home")]
    mixed = [("1", "-40", "[WPA2-PSK+SAE-CCMP][ESS]", "home")]
    both = sae_only + [("2", "-50", "[WPA2-PSK-CCMP][ESS]", "home")]
    for basis, (override, reference) in BASES.items():
      for networks, hidden, capability, sae in ((sae_only, False, "OPEN SAE", True), (mixed, False, "OPEN SAE", False),
                                                (sae_only, True, "OPEN SAE", False), (both, False, "OPEN SAE", False),
                                                (sae_only, False, "OPEN SHARED", False), ([], False, "OPEN SAE", False)):
        with self.subTest(basis=basis, networks=networks, hidden=hidden, capability=capability):
          module, settings, (args, kwargs) = self.connect(override, "home", "password1", hidden, networks, capability=capability)
          self.assertEqual(args[3], sae)
          self.assertEqual(settings["key_mgmt"], "SAE" if sae else "WPA-PSK WPA-PSK-SHA256")
          self.assertEqual(module.is_sae(args[2]), sae)
          if not sae:  # what its stock asks for, line for line
            _, stock, (stock_args, _) = self.connect(reference, "home", "password1", hidden, networks, capability=capability)
            self.assertEqual(settings, stock)
            self.assertEqual(args[:3][:2], stock_args[:2])

  def test_do_connect_keeps_the_saved_metered_setting_like_the_new_stock(self):
    networks = [("1", "-40", "[WPA2-SAE-CCMP][ESS]", "home")]
    for basis, (override, reference) in BASES.items():
      module = load(override)
      cp = module.new_keyfile("home", "password0")
      cp["connection"]["metered"] = "2"
      saved = {"home": module.Saved(3, "/x", cp)}
      _, settings, _ = self.connect(override, "home", "password2", False, networks, saved=saved)
      _, stock, _ = self.connect(reference, "home", "password2", False, networks, saved=saved)
      with self.subTest(basis=basis):
        self.assertEqual(settings["key_mgmt"], "SAE")
        self.assertEqual(settings["id_str"], stock["id_str"])
        self.assertEqual(settings["id_str"], '"0"' if basis == "f46029dac" else '"2"')

  def test_start_supplicant_joins_saved_sae_networks_with_sae(self):
    for basis, (override, reference) in BASES.items():
      for capability in ("OPEN SAE", "OPEN SHARED"):
        results = {}
        for path in (override, reference):
          with sandbox(path) as box:
            added = []

            class WpaCtrl:
              sock, unread = None, []

              def add_network(self, settings):
                added.append(settings)
                return len(added) - 1

              def request(self, command):
                return capability

              def ok(self, command):
                pass

            box.module.WpaCtrl = WpaCtrl
            for name, sae, metered in (("wpa3", True, "1"), ("wpa2", False, "")):
              cp = box.module.new_keyfile(name, "password1")
              if sae:  # as the fork's NetworkManager or networkd saves a WPA3-Personal network (stock reads it too)
                cp["wifi-security"]["key-mgmt"] = "sae"
              if metered:
                cp["connection"]["metered"] = metered
              box.module.write_keyfile(cp, f"{box.module.KEYFILE_DIR}/{name}.nmconnection")
            networkd = box.module.Networkd()
            networkd.reset("wlan0")
            networkd.start_supplicant()
            results[path] = ({settings["ssid"]: {k: v for k, v in settings.items() if k != "priority"} for settings in added},
                             {ssid: getattr(saved, "sae", None) for ssid, saved in networkd.saved.items()})
        with self.subTest(basis=basis, capability=capability):
          fork, stock = results[override], results[reference]
          sae = capability == "OPEN SAE"
          self.assertEqual(fork[1], {"wpa3": sae, "wpa2": False})
          self.assertEqual(fork[0][b"wpa3".hex()]["key_mgmt"], "SAE" if sae else "WPA-PSK WPA-PSK-SHA256")
          self.assertEqual(fork[0][b"wpa3".hex()]["id_str"], '"1"')
          self.assertEqual(fork[0][b"wpa2".hex()], stock[0][b"wpa2".hex()])
          if not sae:
            self.assertEqual(fork[0], stock[0])

  def test_publish_carries_the_marker(self):
    for basis, (override, reference) in BASES.items():
      for path, marked in ((override, True), (reference, False)):
        module = load(path)
        networkd = module.Networkd.__new__(module.Networkd)
        sent = []

        class Client:
          send = staticmethod(sent.append)

        networkd.__dict__.update(ssid="home", ip="", metered=False, networks=[], saved={}, wrong_password=None, hotspot=None,
                                 hotspot_password="", clients={Client(): SimpleNamespace(seen=0, sent=None)})
        networkd.publish()
        with self.subTest(basis=basis, stock=not marked):
          self.assertEqual(json.loads(sent[0]).get("wpa3_sae"), True if marked else None)


# openpilot's networkd tests (ui-wpa3-networkd.patch and the marker form), run on an AGNOS copy at openpilot/system/networkd.py:
# the new stock's drop() writes /proc/sys/net/ipv4/ip_forward, so the runner points it at the scratch directory first.
OPENPILOT_TESTS = """
import pathlib, sys, unittest
import openpilot.system.networkd as networkd
if hasattr(networkd, "IP_FORWARD"):
  networkd.IP_FORWARD = pathlib.Path(sys.argv[1]) / "ip_forward"
unittest.main(module=None, argv=["unittest", *sys.argv[2:]])
"""


class TestOpenpilotNetworkdTests(unittest.TestCase):
  """The SAE rules as openpilot's own networkd tests state them (WPA3-only, mixed, hidden, the wrong-password rules, the
  marker), on both AGNOS overrides."""
  tree = runit.TestUiMarker.tree

  def test_the_openpilot_networkd_tests_pass_on_both_agnos_copies(self):
    stacked = (compose.UI_NETWORKD_PATCH, compose.UI_NETWORKD_MARKER_PATCH)
    name = ui_networkd.NETWORKD_TEST.removesuffix(".py").replace("/", ".")
    for basis, (override, _) in BASES.items():
      with self.subTest(basis=basis), tempfile.TemporaryDirectory() as directory:
        root = self.tree(directory, stacked, override.read_bytes())
        result = subprocess.run([sys.executable, "-B", "-c", OPENPILOT_TESTS, directory, name], cwd=root, text=True,
                                capture_output=True, env={k: v for k, v in os.environ.items() if not k.startswith("PYTHON")})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stderr, r"Ran [0-9]+ tests in .*\n\nOK")
        self.assertEqual((Path(directory) / "ip_forward").exists(), basis == "c0cc69819")  # the new copy's drop() ran


# test_agnos21_runit.SLOW_NETWORKD for the new stock too: #805's main() and drop() write /proc/sys/net/ipv4/ip_forward.
SLOW_ANCHOR = 'pathlib.Path(nd.MOUNTINFO).write_text("")\n'
assert runit.SLOW_NETWORKD.count(SLOW_ANCHOR) == 1
SLOW_NETWORKD = runit.SLOW_NETWORKD.replace(SLOW_ANCHOR, SLOW_ANCHOR + 'nd.IP_FORWARD = tmp / "ip_forward"\n')


class TestNewOverrideAnswersTheLauncher(unittest.TestCase):
  """The launcher's 20 s reader (launcher-wpa3-runit.patch, unchanged) sees the new override's state while Wi-Fi is slow,
  with the real main() of the new stock."""
  setUpClass = classmethod(runit.TestLauncherMarkerCheck.setUpClass.__func__)
  read = runit.TestLauncherMarkerCheck.read

  def test_the_new_override_answers_within_the_window_while_wifi_is_slow(self):
    for mode, slow in (("slow-start", 3), ("hanging-ctrl", 5)):
      with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix="n") as directory:
        networkd = subprocess.Popen([sys.executable, "-I", "-B", "-c", SLOW_NETWORKD, str(NEW_OVERRIDE), directory, mode],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
          code, elapsed = self.read(os.path.join(directory, "run/socket"), 20)
        finally:
          networkd.kill()
          _, stderr = networkd.communicate()
        self.assertEqual(code, 0, stderr)
        self.assertLess(elapsed, 20)
        self.assertGreater(elapsed, 2 * slow)
        self.assertIn("wpa_supplicant: ", stderr)
        self.assertNotIn("going on", stderr)  # main()'s catch-all: nothing raised in a step
        self.assertNotIn("Traceback", stderr)
        self.assertEqual((Path(directory) / "ip_forward").read_text(), "0")


class TestNewBasisPipeline(unittest.TestCase):
  """The new probe in the follow state: it holds without a pin, the old candidate pin holds on it, and the test-fixture
  pin composes on openpilot fa21ef620's launcher files with every gate OK in every mode."""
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

  def fa_upstream(self):
    """An AGNOS 21 fixture: the 20.8 manifest with the 21 system, fa21ef620's launcher files and #39719's networkd UI."""
    upstream = self.follow_upstream("21", self.base, "20.8")
    with compose.temporary_index(self.repo, upstream) as (env, _):
      for path in runit.EA_BLOBS:  # all three are 100755 upstream
        compose.put_blob(self.repo, env, path, (FA / Path(path).name).read_bytes(), mode="100755")
      tree = compose.git(self.repo, "write-tree", env=env).decode().strip()
      upstream = compose.git(self.repo, "commit-tree", tree, data=b"AGNOS 21 (fa21ef620) launcher\n", env=self.identity).decode().strip()
    return self.networkd_variant(upstream)

  def manual_21(self, pin):
    """pin as the manual 21 pin, with the fixture's stock provenance and the new probe in the follow state."""
    pin = deepcopy(pin)
    pin["derived_from"].update(boot_hash_raw=hashlib.sha256(self.base).hexdigest(), boot_url=follow20.upstream_url("21"),
                               system_hash_raw=self.system_hash, agnos_py_blob=self.agnos_py)
    self.state["manual"]["21"] = pin
    self.state["system_probe"][self.system_hash] = new_record()
    return pin

  def test_fixture_pin_matches_the_new_probe(self):
    pin, record = fixture_pin(), new_record()
    compose.validate_pin("21", pin)
    self.assertEqual(pin["derived_from"]["system_hash_raw"], SYSTEM_HASH_RAW)
    self.assertEqual((pin["init"], pin["service_frame_sha256"]), (record["init"], record["service_frame_sha256"]))
    self.assertEqual(pin["networkd"], {"path": "userspace/networkd/agnos-21-c0cc69819/networkd.py", "sha256": NEW_OVERRIDE_SHA256,
                                       "stock_sha256": record["stock_networkd_sha256"],
                                       "patch": "userspace/networkd/agnos-21-c0cc69819/networkd.patch",
                                       "service_line_sha256": hold.line_sha256("networkd")})
    self.assertEqual(pin["modem"], {"override": "none", "stock_sha256": record["stock_modem_sha256"],
                                    "service_line_sha256": hold.line_sha256("modem")})
    self.assertEqual(pin["wpa_supplicant"]["stock_sha256"], record["stock_wpa_sha256"])
    # Everything else is the candidate's: the 21 manifest at fa21ef620 differs from ea07984c1's only in the system image
    old = runit.candidate()
    same = lambda p: {**p, "service_frame_sha256": None, "networkd": None, "modem": None,
                      "derived_from": {**p["derived_from"], "system_hash_raw": None}}
    self.assertEqual(same(pin), same(old))
    state = fs.load()
    state["manual"]["21"] = pin
    state["system_probe"][SYSTEM_HASH_RAW] = record
    fs.validate(state)
    fs.check_activation_probe("21", pin, "21", SYSTEM_HASH_RAW, state)
    fs.check_networkd_probe(pin["networkd"], SYSTEM_HASH_RAW, state, pin["service_frame_sha256"])
    fs.check_modem_probe(pin["modem"], SYSTEM_HASH_RAW, state, "runit", pin["service_frame_sha256"])
    # Each pin holds on the other image's probe
    state["system_probe"]["9" * 64] = hold.fixture_record()
    for subject, digest, frame, names in ((pin, "9" * 64, FRAME, "/usr/comma/networkd.py and services.sh frame"),
                                          (old, SYSTEM_HASH_RAW, hold.FRAME, "/usr/comma/networkd.py and services.sh frame")):
      with self.subTest(pin=subject["networkd"]["path"]), \
           self.assertRaisesRegex(ValueError, f"stock {names} changed since the base pin: the pinned networkd block needs review"):
        fs.check_networkd_probe(subject["networkd"], digest, state, frame)

  def test_new_probe_without_a_pin_holds_in_every_mode(self):
    self.state["system_probe"][self.system_hash] = new_record()
    upstream = self.follow_upstream("21", self.base, "20.8")
    for mode in fs.MODES:
      with self.subTest(mode=mode):
        rc, stdout, stderr, output = self.resolve_cli(mode, upstream)
        self.assertEqual((rc, stdout, stderr), (1, "", f"PIN: FAIL: {hold.HOLD}\n"))
        self.assertFalse(output.exists())

  def test_old_candidate_pin_holds_on_the_new_probe(self):
    upstream = self.fa_upstream()
    self.manual_21(runit.candidate())
    # With --tether apply it holds at G5 first: its override adds its own iptables rules, not the reviewed AGNOS NAT lines
    for mode in fs.MODES:
      for flags, first in ((("--tether", "apply", "--apn", "auto"), OLD_PIN_G5), (("--apn", "auto"), OLD_PIN_G10), ((), OLD_PIN_G10)):
        with self.subTest(mode=mode, flags=flags):
          rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
          self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
          result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, *flags, pin_file=pin_file, check=False)
          self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
          self.assertEqual(result.stderr.splitlines()[0], first)
          self.assertNotIn("G10: OK", result.stdout)

  def test_fixture_pin_composes_with_every_gate_ok_in_every_mode(self):
    upstream = self.fa_upstream()
    self.manual_21(fixture_pin())
    g9 = {"auto": G9_NONE, "off": "G9: OK: no unbundled AGNOS-20 APN UI\n"}
    for mode in fs.MODES:
      for apn, flags in (("auto", ("--tether", "apply", "--apn", "auto")), ("off", ())):
        with self.subTest(mode=mode, apn=apn):
          rc, stdout, stderr, pin_file = self.resolve_cli(mode, upstream)
          self.assertEqual((rc, stdout), (0, "PIN: OK: pinned 21\n"), stderr)
          result = self.gates_cli(upstream, "--skip-download", "--follow-mode", mode, *flags, pin_file=pin_file)
          self.assertIn("G3: OK: agnos.py blob matches and launcher patch launcher-wpa3-runit.patch applies\n", result.stdout)
          self.assertIn("G5: OK: UI patch ui-wpa3-networkd.patch with ui-wpa3-networkd-marker.patch applies cleanly\n", result.stdout)
          self.assertIn(g9[apn], result.stdout)
          self.assertIn(G10_NEW, result.stdout)
          self.assertNotIn("FAIL", result.stdout + result.stderr)
    launchers = set()
    for apn, flags in (("auto", {"tether": "apply", "apn": "auto"}), ("off", {})):
      resolved = compose.load_pin(self.repo, upstream, pin_file)
      commit, inputs = compose.compose(self.repo, upstream, resolved, **flags)
      self.assertEqual(compose.compose(self.repo, upstream, resolved, **flags), (commit, inputs))
      self.assertEqual(inputs, compose.compose_inputs(self.repo, upstream, resolved, **flags))
      compose.check_runit_bundle(self.repo, commit, resolved)
      self.assertEqual(compose.git(self.repo, "ls-tree", commit, "--", compose.NETWORKD_OVERRIDE_PATH).split()[0], b"100644")
      self.assertEqual(compose.blob(self.repo, commit, compose.NETWORKD_OVERRIDE_PATH), NEW_OVERRIDE.read_bytes())
      launch_env = compose.blob(self.repo, commit, "launch_env.sh")
      self.assertEqual(compose.runit_values(launch_env),
                       ("runit", f"{NETWORKD_STOCK}:wpa3/networkd.py:{NEW_OVERRIDE_SHA256}:{hold.line_sha256('networkd')}",
                        resolved["pin"]["wpa_supplicant"]["sha256"]))
      self.assertNotIn(b"WPA3_MODEM_", launch_env)
      for path in (compose.MODEM_PATH, "openpilot/common/hardware/comma/apn_auth_store.py"):
        self.assertFalse(compose.git(self.repo, "ls-tree", commit, "--", path), path)
      launcher = compose.blob(self.repo, commit, "launch_chffrplus.sh")
      self.assertNotIn(b"function wpa3_modem_override", launcher)
      launchers.add(launcher)
      self.assertIn(b'state.get("wpa3_sae") is True', compose.blob(self.repo, commit, runit.WIFI))
      message = compose.git(self.repo, "log", "-1", "--format=%B", commit).decode()
      self.assertIn("WPA3-Launcher-Patch: launcher-wpa3-runit.patch\n", message)
      if apn == "auto":
        self.assertIn("WPA3-APN-Patch: off (AGNOS 21 pins no modem override)\n", message)
    # One launcher for both (no modem form), and it passes the launcher's own shell test as composed.
    self.assertEqual(len(launchers), 1)
    with tempfile.TemporaryDirectory() as directory:
      launcher = Path(directory) / "launch_chffrplus.sh"
      launcher.write_bytes(launchers.pop())
      (Path(directory) / "work").mkdir()
      result = subprocess.run(["bash", str(runit.SHELL_TEST), str(launcher), str(Path(directory) / "work")],
                              text=True, capture_output=True, timeout=300)
      self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
      self.assertIn("PASS: wpa3_networkd_override\n", result.stdout)


# Where the old candidate pin (f46029dac, now scripts/fixtures/agnos-21-runit-61269e0a.json) holds on the new probe, recorded from a
# run (12/29), not prescribed: the first FAIL line of gates.py.
OLD_PIN_G10 = ("G10: FAIL: AGNOS 21 image differs from pin agnos-20.8-wpa3.8: stock /usr/comma/networkd.py, services.sh "
               "frame, stock /usr/comma/modem.py")
OLD_PIN_G5 = ("G5: FAIL: the pinned AGNOS networkd override's hotspot NAT is not the reviewed one (hotspot address, forwarding, "
              "AGNOS's iptables rules); human review required")


if __name__ == "__main__":
  unittest.main()
