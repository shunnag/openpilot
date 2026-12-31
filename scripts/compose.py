#!/usr/bin/env python3
"""Compose a deterministic WPA3 commit in a bare repository, without checkout."""
import argparse
import ast
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import py_compile
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "openpilot/common/hardware/comma/agnos.json"
STOCK_MANIFEST = "openpilot/common/hardware/comma/agnos.stock.json"
AGNOS_PY = "openpilot/common/hardware/comma/agnos.py"
# The snd form for trees after #39485, which removed the device permission lines from agnos_init.
LAUNCHER_NOPERM_PATCH = ROOT / "patches/launcher-wpa3-noperm.patch"
LAUNCHER_PATCHES = (
  ROOT / "patches/launcher-wpa3.patch", ROOT / "patches/launcher-wpa3-release.patch",
  ROOT / "patches/launcher-wpa3-v0112.patch", ROOT / "patches/launcher-wpa3-release-v0112.patch",
  ROOT / "patches/launcher-wpa3-snd.patch", LAUNCHER_NOPERM_PATCH,
)
UI_PATCH = ROOT / "patches/ui-wpa3.patch"
# The same WifiManager changes on #39339's shared request worker thread.
UI_WORKER_PATCH = ROOT / "patches/ui-wpa3-worker.patch"
# WPA3 for #39719's networkd, which replaced NetworkManager: WifiManager's security types and networkd's SAE networks.
UI_NETWORKD_PATCH = ROOT / "patches/ui-wpa3-networkd.patch"
# WPA3 for trees whose networkd is in AGNOS (#39739 deleted openpilot/system/networkd.py; WifiManager talks to
# /run/networkd/socket): WifiManager's security types only, with the marker form's check folded in. The pinned AGNOS
# networkd override (runit pins) joins WPA3-only networks with SAE and adds the marker; nothing else in the tree changes.
UI_AGNOS_NETWORKD_PATCH = ROOT / "patches/ui-wpa3-agnos-networkd.patch"
UI_AGNOS_NETWORKD_TEST = "openpilot/system/tests/test_wifi_manager_wpa3.py"
UI_PATCHES = (UI_PATCH, UI_WORKER_PATCH, UI_NETWORKD_PATCH, UI_AGNOS_NETWORKD_PATCH)
# Stacked on ui-wpa3-networkd.patch for runit pins only: AGNOS's stock networkd joins with WPA-PSK only, so WifiManager
# offers WPA3-only networks only while the state carries the fork's networkd marker ("wpa3_sae": true).
UI_NETWORKD_MARKER_PATCH = ROOT / "patches/ui-wpa3-networkd-marker.patch"
TETHER_PATCH = ROOT / "patches/tethering-nat.patch"
# The same NAT rule changes for #39339's set_tethering_active (shared request worker, threading.Timer).
TETHER_WORKER_PATCH = ROOT / "patches/tethering-nat-worker.patch"
# The tethering forms replace NetworkManager's shared-mode NAT. #39719's networkd adds the rule itself with plain iptables,
# which AGNOS >= 20 points at iptables-legacy (agnos-builder #639). These are its reviewed lines; a tree with them takes no form.
NETWORKD_PATH = "openpilot/system/networkd.py"
NETWORKD_NAT_LINES = (
  'HOTSPOT_IP = "192.168.43.1"',
  '  ("nat", ["POSTROUTING", "-s", f"{HOTSPOT_IP}/24", "!", "-d", f"{HOTSPOT_IP}/24", "-j", "MASQUERADE"]),',
  '  if not all(run("iptables", "-t", table, "-A", *rule) for table, rule in HOTSPOT_RULES):',
)
TETHER_NETWORKD = "networkd"
TETHER_NETWORKD_RESULT = "not needed (networkd adds the NAT rule)"
# runit pins: networkd is in AGNOS. The pinned override (reviewed stock + the fork's patch) puts the hotspot address on
# wlan0 and turns on forwarding when the hotspot shares the connection; AGNOS's /etc/iptables/rules.v4 holds the
# MASQUERADE rule for that network. These are the override's reviewed lines; a runit tree whose override has them takes
# no form. Anything else holds.
AGNOS_NETWORKD_NAT_LINES = (
  'HOTSPOT_IP = "192.168.43.1"  # /etc/iptables/rules.v4 has its network',
  'IP_FORWARD = Path("/proc/sys/net/ipv4/ip_forward")',
)
AGNOS_NETWORKD_NAT_BLOCK = '''def start_hotspot(share: bool) -> subprocess.Popen | None:
  if not run("ip", "addr", "replace", f"{HOTSPOT_IP}/24", "dev", IFACE):
    return None
  if share:
    IP_FORWARD.write_text("1")
'''
TETHER_AGNOS_NETWORKD = "agnos-networkd"
TETHER_AGNOS_NETWORKD_RESULT = "not needed (AGNOS networkd and its iptables rules add the NAT)"
# A pin's WPA3 boot that is not built yet: every boot hash is this. load_pin and pins.py hold such a pin (fail closed).
PLACEHOLDER_SHA256 = "0" * 64
APN_PATCHES = (
  ROOT / "patches/apn-auth-release.patch", ROOT / "patches/apn-auth-nightly.patch",
  ROOT / "patches/apn-auth-nightly-v0113.patch",
)
# The same raylib_nb release change for catalogs that end with the Experimental mode strings (0.11.3 release, 2026-11-20).
APN_RELEASE_EXPMODE_PATCH = ROOT / "patches/apn-auth-release-agnos20-nb-expmode.patch"
APN_AGNOS20_PATCHES = {
  "nightly": (ROOT / "patches/apn-auth-nightly-agnos20.patch", ROOT / "patches/apn-auth-nightly-agnos20-nb.patch"),
  "release": (ROOT / "patches/apn-auth-release-agnos20.patch", ROOT / "patches/apn-auth-release-agnos20-nb.patch",
              APN_RELEASE_EXPMODE_PATCH),
}
MODEM_LAUNCHER_PATCH = ROOT / "patches/launcher-modem-agnos20.patch"
MODEM_PATH = "wpa3/modem.py"
MODEM_ALLOWED_IMPORTS = frozenset({
  "collections", "contextlib", "csv", "enum", "fcntl", "glob", "ipaddress", "json", "logging",
  "os", "re", "select", "signal", "string", "struct", "subprocess", "tempfile", "termios", "time",
})
# runit pins (AGNOS 21 and later): the modem override is "reviewed stock + patch", like the networkd override, and has its
# own launcher form, stacked on launcher-wpa3-runit.patch. Stock 21's modem.py imports pathlib, so only its allowlist has it.
MODEM_RUNIT_LAUNCHER_PATCH = ROOT / "patches/launcher-modem-runit.patch"
MODEM_RUNIT_KEYS = frozenset({"path", "sha256", "stock_sha256", "patch", "service_line_sha256"})
MODEM_RUNIT_ALLOWED_IMPORTS = MODEM_ALLOWED_IMPORTS | {"pathlib"}
# The AGNOS file the modem patch applies to, as its a/ and b/ paths name it.
MODEM_PATCH_TARGET = "userspace/root/usr/comma/modem.py"
# The override's line that puts the fork's marker in every state it publishes; the runit launcher waits for it.
MODEM_FORK_MARKER = '    self.S["fork_apn_auth"] = AUTH_PROTOCOLS.get(self._auth[0], "none") if self._auth is not None else "none"'
# launch_env.sh values of the runit modem launcher: WPA3_MODEM_<name>, from the pin's modem block.
MODEM_RUNIT_VALUES = (("STOCK_SHA256", "stock_sha256"), ("SERVICE_LINE_SHA256", "service_line_sha256"), ("SHA256", "sha256"))
# Preserve the pre-AGNOS-20 input identity, including the old composer digest.
# Changing the composer must not trigger a rebuild of any AGNOS 19.9 tree.
LEGACY_COMPOSE_SHA256 = "01da873d5ba539bbbeec1ecaccc6208f5c80ae41cc0f7f290bf6b92bcca7a156"
# Preserve 4a387959c's AGNOS-20 identity unless a raylib_nb APN patch is selected.
PYRAY_COMPOSE_SHA256 = "9c8211c33bdb984cfbc4c5bc5ba9cffe8b3c52e5a52e2948c4b66aada79ab41d"
# Preserve 8010c379b's raylib_nb identity for launcher forms predating #39244.
RAYLIB_NB_COMPOSE_SHA256 = "1b96625831a00de86615c0200a95bf5c78acc96ea7c8041c18f1309f51ed2eff"
# Preserve 5d8835bd7's snd + raylib_nb identity for trees predating #39339 (ui-wpa3.patch).
SND_COMPOSE_SHA256 = "007dd6955da3037054ee86464a4b68554c0dc0ad7420b5b77004b2c325736161"
# Preserve fe9cfa498's identity for the #39339 forms (ui-wpa3-worker.patch, tethering-nat-worker.patch).
WORKER_COMPOSE_SHA256 = "e65e8bed2237556c44b5dc01c07f3575d6c992bd1ce82cec9f4c5277295bfecd"
# Preserve 47cddaad1's identity for apn-auth-release-agnos20-nb-expmode.patch (published release-*-staging).
EXPMODE_COMPOSE_SHA256 = "a5816cef91e10b0f42875c0fe9ee96c7956c630fa7770f39845c0ce31a369c35"
# Preserve 3b86d757b's identity for launcher-wpa3-noperm.patch (published nightly and nightly-chestnut).
NOPERM_COMPOSE_SHA256 = "7b090469a455044f60824e1f9911ffaa37f73bfda6653855acd421acbcdf449c"
# Preserve 0c6660e4f's no-modem-override identity when adding pin review metadata.
MODEM_NONE_COMPOSE_SHA256 = "ea45c17d0d115d6d38e5947c589ba89105ed996640e8ab7455a5478a18562980"
# Preserve f3267bea8's identity for the APN-auth helper selection (AGNOS 20.7), hashed live until this composer change.
HELPER_COMPOSE_SHA256 = "d39f5c11d6b4d96283a1aa6cd6ffbf4773b121e98c9274d86ae3c624e249a118"
# Preserve the networkd form's identity (ui-wpa3-networkd.patch, openpilot #39719): the composer that composed a3acfa9ed
# for upstream 9d2c41b2f, hashed live until this change.
NETWORKD_COMPOSE_SHA256 = "cfad04b011be451a1d92ddedadae9171b6bb626be2b38cda587d1327338a1ca6"
# An AGNOS >= 20 pin may record that it ships no modem override: stock modem.py runs, the APN-auth UI is left out,
# and the modem launcher only reports "inactive unpinned". The hashes record the stock files this was decided for.
MODEM_NONE_KEYS = frozenset({"override", "stock_sha256", "service_sha256"})
# AGNOS >= 20.7: stock modem.py drives the modem (ECM, no pppd). The fork ships no override, only a small helper that
# writes CID 1's APN-auth profile beside it, and the APN UI forms that show the helper's status.
APN_HELPER_KEYS = frozenset({"helper", "path", "sha256", "stock_sha256", "service_sha256"})
APN_HELPER_PATH = "wpa3/apn_auth.py"
APN_HELPER_LAUNCHER_PATCH = ROOT / "patches/launcher-apn-helper-agnos20.patch"
APN_HELPER_PATCHES = {
  "nightly": (ROOT / "patches/apn-auth-nightly-agnos20-helper.patch",),
  "release": (ROOT / "patches/apn-auth-release-agnos20-helper.patch", ROOT / "patches/apn-auth-release-agnos20-helper-expmode.patch"),
}
# The init system a pin's overrides and launcher forms were reviewed for. AGNOS up to 20.8 runs systemd; AGNOS 21
# (agnos-builder f46029dac first, b96a418af as released) runs runit, starts /usr/comma/networkd.py itself and has no
# systemctl or modem.service.
# A pin without "init" means systemd, which only pins reviewed for AGNOS up to 20.8 may leave implied.
INITS = ("systemd", "runit")
INIT_IMPLIED_UNTIL = (20, 8)
# Every launcher form the composer applies, by the init system it was written for (systemctl, units, drop-ins).
# G10 holds a tree whose selected forms are not registered for its pin's init system.
# runit pins take launcher-wpa3-runit.patch, chosen by the pin's init system: it applies wherever the noperm form does.
LAUNCHER_RUNIT_PATCH = ROOT / "patches/launcher-wpa3-runit.patch"
RUNIT_LAUNCHER_PATCHES = (LAUNCHER_RUNIT_PATCH,)
LAUNCHER_INIT = {patch.name: "systemd" for patch in (*LAUNCHER_PATCHES, MODEM_LAUNCHER_PATCH, APN_HELPER_LAUNCHER_PATCH)}
LAUNCHER_INIT.update({patch.name: "runit" for patch in (*RUNIT_LAUNCHER_PATCHES, MODEM_RUNIT_LAUNCHER_PATCH)})
# The modem block names the stock service it was reviewed with: modem.service's hash (systemd) or the hash of the
# run_service line for modem in /usr/comma/services.sh (runit).
MODEM_SERVICE_KEY = {"systemd": "service_sha256", "runit": "service_line_sha256"}
# runit pins: the AGNOS networkd override ("stock reference + patch") or a recorded decision to ship none. G10 refuses
# the latter: without the override WPA3-only networks do not work.
NETWORKD_KEYS = frozenset({"path", "sha256", "stock_sha256", "patch", "service_line_sha256"})
NETWORKD_NONE_KEYS = frozenset({"override", "stock_sha256"})
NETWORKD_OVERRIDE_PATH = "wpa3/networkd.py"
# Literal lines of the SAE change (ui-wpa3-networkd.patch, client_settings); G10 looks for them in the copy that runs.
NETWORKD_SAE_MARKERS = ('"key_mgmt": "SAE"', '"sae_password": password.encode().hex()')
# The AGNOS override's line that tells the launcher and the UI that the fork's networkd runs.
NETWORKD_FORK_MARKER = '    state["wpa3_sae"] = True'
NETWORKD_ALLOWED_IMPORTS = frozenset({
  "configparser", "contextlib", "ctypes", "dataclasses", "fcntl", "glob", "hashlib", "ipaddress", "json", "logging", "os",
  "pathlib", "re", "secrets", "select", "shutil", "socket", "struct", "subprocess", "time", "urllib.parse", "uuid",
})
# The AGNOS file the networkd patch applies to, as its a/ and b/ paths name it.
NETWORKD_PATCH_TARGET = "userspace/root/usr/comma/networkd.py"
# launch_env.sh values of the runit launcher: WPA3_INIT, the override table (one "stock:file:sha256:service line sha256"
# row per runit AGNOS the tree carries an override for) and the fork wpa_supplicant's SHA-256 for root's copy.
RUNIT_ROW = r"[0-9a-f]{64}:wpa3/[A-Za-z0-9_-][A-Za-z0-9_.-]*:[0-9a-f]{64}:[0-9a-f]{64}"
RUNIT_VALUES = (("WPA3_INIT", r"(?:runit)?"), ("WPA3_NETWORKD_OVERRIDES", r"(?:" + RUNIT_ROW + r"(?: " + RUNIT_ROW + r")*)?"),
                ("WPA3_SUPPLICANT_SHA256", r"(?:[0-9a-f]{64})?"))
APN_HELPER_ALLOWED_IMPORTS = frozenset({"csv", "errno", "fcntl", "hashlib", "json", "os", "select", "sys", "termios", "time"})
# Every AT command the helper may send: exact strings, and f-strings by their first literal part.
APN_HELPER_AT = frozenset({"AT", "AT+CGAUTH?", "AT+QNETDEVSTATUS?", "AT+CFUN=1,1", 'AT+CGAUTH=1,0,"",""', "AT+QICSGP=1",
                           "AT+QCCID"})
APN_HELPER_AT_PREFIXES = ("AT+CGAUTH=1,", 'AT+QICSGP=1,1,"')
# Checked on every string constant and f-string part (not on comments).
APN_HELPER_FORBIDDEN = ("modem_at1", "sudo", "CFUN=0", "COPS", "QNETDEVCTL", "QCFG", "CGDCONT")
APN_HELPER_LITERALS = ("/dev/modem_at0", "/dev/shm/modem.lock", "/dev/shm/modem", "/data/apn_auth/settings.json")
# What the helper relies on in stock modem.py, checked on the reviewed copy here and on the device by the launcher.
APN_HELPER_STOCK_LITERALS = ('AT_PORT = "/dev/modem_at0"', 'STATE_PATH = "/dev/shm/modem"', 'AT_LOCK = "/dev/shm/modem.lock"',
                             "LOCK_NB", "self._silent_since = None", 'WEBBING_ICCID_PREFIX = "8985235"', '"INITIALIZING"',
                             '"CONNECTED"', '"modem_version"')
TETHER_ALLOWED = {"openpilot/system/ui/lib/tests/test_tethering_nat.py"}
APN_ALLOWED = {
  "openpilot/common/hardware/comma/apn_auth_store.py",
  "openpilot/common/hardware/comma/modem.py",
  "openpilot/selfdrive/ui/lib/modem_status.py",
  "openpilot/selfdrive/ui/mici/layouts/settings/network/modem_status.py",
  "openpilot/selfdrive/ui/mici/layouts/settings/network/network_layout.py",
  "openpilot/selfdrive/ui/translations/app.pot",
  "openpilot/selfdrive/ui/translations/app_ja.po",
  "openpilot/system/ui/widgets/keyboard.py",
  "openpilot/system/ui/widgets/modem_status_dialog.py",
  "openpilot/system/ui/widgets/network.py",
}
UI_ALLOWED = {
  "openpilot/system/ui/lib/networkmanager.py",
  "openpilot/system/ui/lib/wifi_manager.py",
  "openpilot/system/ui/lib/tests/test_security_type.py",
  NETWORKD_PATH,
  "openpilot/system/tests/test_networkd_wpa3.py",
  UI_AGNOS_NETWORKD_TEST,
}
SUPPLICANT_FILES = {
  "wpa3/wpa_supplicant": ("path", "100755"),
  "wpa3/wpa_supplicant.copyright": ("copyright", "100644"),
}
ALLOWED = UI_ALLOWED | {
  "launch_chffrplus.sh", "launch_env.sh", MANIFEST, STOCK_MANIFEST,
  "openpilot/system/updated/updated.py",
} | SUPPLICANT_FILES.keys()
NATIVE_ALLOWED = ALLOWED - {MANIFEST, STOCK_MANIFEST}
LFS_ENV = {"GIT_LFS_SKIP_SMUDGE": "1", "GIT_LFS_SKIP_PUSH": "1"}
BOOT_KEYS = ("name", "url", "hash", "hash_raw", "size", "sparse", "full_check", "has_ab", "ondevice_hash")
# Optional derived_from list of further agnos.py blobs reviewed for a pin. It only widens G3, derived pins and K0;
# it is not in the composed tree, so WPA3-Inputs leaves it out.
AGNOS_PY_REVIEWED = "agnos_py_blobs_reviewed"


def git(repo, *args, data=None, env=None):
  return subprocess.run(
    ["git", "--git-dir", str(repo), "-c", "core.hooksPath=/dev/null", *args],
    input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    env={**os.environ, **LFS_ENV, **(env or {})},
  ).stdout


def error_text(error):
  if isinstance(error, subprocess.CalledProcessError):
    detail = (error.stderr or error.stdout or str(error).encode()).decode(errors="replace").strip()
    return f"{' '.join(map(str, error.cmd))}: {detail}"
  return str(error)


def resolve_commit(repo, upstream):
  if git(repo, "rev-parse", "--is-bare-repository").strip() != b"true":
    raise ValueError("a bare repository is required")
  return git(repo, "rev-parse", "--verify", f"{upstream}^{{commit}}").decode().strip()


def blob(repo, tree, path):
  return git(repo, "show", f"{tree}:{path}")


def launch_values(script):
  # Never execute upstream code in a job holding a write token. Only these
  # literal exports and the exact default-version block have meaning here.
  text = script.decode("utf-8")
  names = ("AGNOS_VERSION", "WPA3_BOOT_TAG", "WPA3_BOOT_HASH", "WPA3_SUPPLICANT_STOCK_SHA256")
  block = re.compile(r'^if \[ -z "\$AGNOS_VERSION" \]; then\n'
                     r'  export AGNOS_VERSION="([0-9]+(?:\.[0-9]+)*)"\nfi$', re.M)
  matches = list(block.finditer(text))
  if len(matches) != 1:
    raise ValueError("launch_env.sh requires exactly one AGNOS_VERSION default block")
  values = [matches[0][1]]
  remainder = block.sub("", text)
  for name, pattern in zip(names[1:], (r'(?:wpa3\.sae=[1-9][0-9]*)?', r'(?:[0-9a-f]{64})?', r'(?:[0-9a-f]{64})?')):
    assignment = re.compile(r'^export ' + name + r'="(' + pattern + r')"$', re.M)
    exports = list(assignment.finditer(remainder))
    if len(exports) > 1:
      raise ValueError(f"launch_env.sh has a second assignment of {name}")
    values.append(exports[0][1] if exports else "")
    remainder = assignment.sub("", remainder)
  if any(name in remainder for name in names):
    raise ValueError("launch_env.sh has an unexpected reference or assignment to a protected name")
  # Also reject command separators, substitutions and continuations that could
  # disguise one of the prohibited commands. Comments need no interpretation.
  for line in text.splitlines():
    if line.lstrip().startswith("#"):
      continue
    if (re.search(r'(?:^|[;&|()]|\bthen\s|\bdo\s)\s*(?:source\b|eval\b|\.\s)', line)
        or "$(" in line or "`" in line or line.endswith("\\") or "\0" in line or "\r" in line):
      raise ValueError("launch_env.sh contains a prohibited command or substitution")
  return tuple(values)


def agnos_py_blobs(origin):
  """The agnos.py blob ids a pin's derived_from accepts: agnos_py_blob, then the reviewed ones."""
  return (origin["agnos_py_blob"], *origin.get(AGNOS_PY_REVIEWED, ()))


def validate_other_partitions(partitions, label):
  if not isinstance(partitions, dict):
    raise ValueError(f"{label} must be an object mapping partition names to SHA-256 hashes")
  for name, digest in partitions.items():
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name) or name in ("boot", "system"):
      raise ValueError(f"{label}: invalid partition name {name!r}")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
      raise ValueError(f"{label}: {name}.hash_raw must be a SHA-256 hash")


def manifest_other_partitions(manifest):
  partitions = {}
  for entry in manifest:
    name = entry["name"]
    if name in ("boot", "system"):
      continue
    if name in partitions:
      raise ValueError(f"upstream manifest has duplicate partition {name!r}")
    partitions[name] = entry.get("hash_raw")
  validate_other_partitions(partitions, "upstream manifest")
  return partitions


def check_other_partitions(manifest, reviewed):
  actual = manifest_other_partitions(manifest)
  changed = sorted(name for name in actual.keys() | reviewed.keys() if actual.get(name) != reviewed.get(name))
  if changed:
    raise ValueError(f"non-boot manifest entries differ from the reviewed pin: {', '.join(changed)}")


def pin_description(resolved):
  base = f" from {resolved['base']}" if resolved["mode"] == "derived" else ""
  return f"{resolved['mode']} {resolved['version']}{base}"


def version_tuple(version):
  return tuple(map(int, version.split(".")))


def init_implied(version):
  """True for an AGNOS version whose image may be taken to run systemd without a record saying so."""
  return version_tuple(version) <= INIT_IMPLIED_UNTIL


def pin_init(pin):
  return pin.get("init", "systemd")


def launcher_init_problem(patches, init):
  """The launcher forms among patches that are not registered for init, as a sentence; None if all are."""
  wrong = [patch.name for patch in patches if LAUNCHER_INIT.get(patch.name) != init]
  if not wrong:
    return None
  kinds = sorted({LAUNCHER_INIT.get(name, "no registered init system") for name in wrong})
  return f"{', '.join(wrong)} {'is' if len(wrong) == 1 else 'are'} for {' and '.join(kinds)}"


def validate_pin(version, pin, repository=None, *, reviewed=None):
  """reviewed: the version the pin was reviewed for, when it differs from version (a derived pin's base)."""
  def require(value, keys, prefix=""):
    if not isinstance(value, dict):
      raise ValueError(f"pin {version}: {prefix or 'entry'} must be an object")
    for key in keys:
      if key not in value:
        raise ValueError(f"pin {version}: missing {prefix}{key}")

  require(pin, ("tag", "release_tag", "derived_from", "boot"))
  require(pin["derived_from"], ("boot_url", "boot_hash_raw", "system_hash_raw", "agnos_py_blob"), "derived_from.")
  require(pin["boot"], BOOT_KEYS, "boot.")
  try:
    validate_pin_values(pin)
    if "init" not in pin and not init_implied(reviewed or version):
      raise ValueError(f"missing init: a pin for AGNOS after {'.'.join(map(str, INIT_IMPLIED_UNTIL))} must name its init system")
    if "auto" in pin:
      if pin_init(pin) == "runit":
        # Fail closed: a runit pin needs a reviewed networkd override, which only a manual pin carries.
        raise ValueError("an automatic pin cannot be for runit; a manual pin with a networkd override is needed")
      if repository is None:
        repository = json.loads((ROOT / "follow/policy.json").read_text())["repository"]
      validate_auto_pin(pin, repository)
    elif "revert" in pin or "withdrawn" in pin:
      raise ValueError("revert and withdrawn require auto metadata")
  except (ValueError, TypeError, KeyError) as error:
    raise ValueError(f"pin {version}: {error}") from error


def validate_pin_values(pin):
  if not re.fullmatch(r"[A-Za-z0-9_.=-]+", pin["tag"]):
    raise ValueError("pin tag must be one shell-safe kernel command-line token")
  boot = pin["boot"]
  if boot["name"] != "boot" or not re.fullmatch(r"[0-9a-f]{64}", boot["hash_raw"]):
    raise ValueError("pin must describe a boot image with a SHA-256 hash_raw")
  if boot["hash"] != boot["hash_raw"] or boot["sparse"] or not boot["full_check"] or not boot["has_ab"]:
    raise ValueError("pin must describe a raw, fully checked A/B boot image")
  if set(boot) != set(BOOT_KEYS):
    raise ValueError(f"unexpected boot keys: {sorted(set(boot) - set(BOOT_KEYS))}")
  if (type(boot["size"]) is not int or boot["size"] <= 0
      or any(type(boot[key]) is not bool for key in ("sparse", "full_check", "has_ab"))
      or not isinstance(boot["ondevice_hash"], str) or not re.fullmatch(r"[0-9a-f]{64}", boot["ondevice_hash"])):
    raise ValueError("boot size, flags or ondevice_hash invalid")
  origin = pin["derived_from"]
  if "other_partitions" in origin:
    validate_other_partitions(origin["other_partitions"], "derived_from.other_partitions")
  for key in ("boot_hash_raw", "system_hash_raw"):
    if not re.fullmatch(r"[0-9a-f]{64}", origin[key]):
      raise ValueError(f"derived_from.{key} must be a SHA-256 hash")
  if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", origin["agnos_py_blob"]):
    raise ValueError("derived_from.agnos_py_blob must be a Git blob id")
  if AGNOS_PY_REVIEWED in origin:
    reviewed = origin[AGNOS_PY_REVIEWED]
    if (not isinstance(reviewed, list) or not reviewed
        or any(not isinstance(oid, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", oid) for oid in reviewed)
        or len(set(reviewed)) != len(reviewed) or origin["agnos_py_blob"] in reviewed):
      raise ValueError(f"derived_from.{AGNOS_PY_REVIEWED} must be a nonempty list of distinct Git blob ids other than agnos_py_blob")
  if not isinstance(origin["boot_url"], str) or not origin["boot_url"]:
    raise ValueError("derived_from.boot_url must be a nonempty URL")
  if "wpa_supplicant" in pin:
    validate_supplicant(pin["wpa_supplicant"])
  if "init" in pin and pin["init"] not in INITS:
    raise ValueError(f"init must be one of {', '.join(INITS)}")
  if pin_init(pin) == "runit":
    # One hash of services.sh's runit frame per pin: both finish wrappers and the service lines rely on it.
    if not isinstance(pin.get("service_frame_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", pin["service_frame_sha256"]):
      raise ValueError("a runit pin needs service_frame_sha256, a SHA-256 hash")
    if "networkd" in pin:
      validate_networkd(pin["networkd"])
  elif "networkd" in pin or "service_frame_sha256" in pin:
    raise ValueError("networkd and service_frame_sha256 belong to runit pins only")
  if "modem" in pin:
    validate_modem(pin["modem"], pin_init(pin))


def utc_time(value):
  if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
    raise ValueError("expected a UTC timestamp YYYY-MM-DDTHH:MM:SSZ")
  return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def validate_auto_pin(pin, repository):
  meta = pin["auto"]
  keys = {"kernel_commit", "builder_commit", "recipe_sha256", "patchset_sha256", "baseline_release",
          "baseline_kernel_commit", "gate_version", "provenance_sha256", "run_url", "published_at"}
  if not isinstance(meta, dict) or set(meta) != keys:
    raise ValueError("invalid auto metadata keys")
  for key in ("kernel_commit", "builder_commit", "baseline_kernel_commit"):
    if not isinstance(meta[key], str) or not re.fullmatch(r"[0-9a-f]{40}", meta[key]):
      raise ValueError(f"auto.{key} must be a Git commit id")
  for key in ("recipe_sha256", "patchset_sha256", "gate_version", "provenance_sha256"):
    if not isinstance(meta[key], str) or not re.fullmatch(r"[0-9a-f]{64}", meta[key]):
      raise ValueError(f"auto.{key} must be a SHA-256 hash")
  release_pattern = r"agnos-[0-9]+(?:\.[0-9]+)*-wpa3\.[1-9][0-9]*"
  for value in (pin["release_tag"], meta["baseline_release"]):
    if not isinstance(value, str) or not re.fullmatch(release_pattern, value):
      raise ValueError("invalid auto release tag")
  if not isinstance(meta["run_url"], str) or not re.fullmatch(r"https://github\.com/" + re.escape(repository) + r"/actions/runs/[0-9]+", meta["run_url"]):
    raise ValueError("invalid auto.run_url")
  utc_time(meta["published_at"])
  if "withdrawn" not in pin:
    raise ValueError("missing withdrawn")
  if pin["withdrawn"] is not None:
    withdrawal = pin["withdrawn"]
    if (not isinstance(withdrawal, dict) or set(withdrawal) != {"at", "by", "reason"}
        or any(not isinstance(withdrawal[k], str) or not withdrawal[k].strip() for k in withdrawal)):
      raise ValueError("withdrawn must be null or {at, by, reason}")
    utc_time(withdrawal["at"])
  revert = pin.get("revert")
  if not isinstance(revert, dict) or set(revert) != {"tag", "boot"}:
    raise ValueError("revert must contain tag and boot")
  if not isinstance(revert["boot"], dict) or set(revert["boot"]) != set(BOOT_KEYS):
    raise ValueError("unexpected boot keys in revert")
  validate_pin_values({**pin, **revert})
  number = int(pin["release_tag"].rsplit(".", 1)[1])
  if revert["tag"] != f"wpa3.sae={number + 1}":
    raise ValueError("revert tag must follow the release tag number")
  if pin["tag"] != f"wpa3.sae={number}" and not (pin["withdrawn"] and pin["tag"] == revert["tag"] and pin["boot"] == revert["boot"]):
    raise ValueError("auto tag must match release number (or its withdrawn revert)")
  for boot in (pin["boot"], revert["boot"]):
    expected = f'https://github.com/{repository}/releases/download/{pin["release_tag"]}/boot-{boot["hash_raw"]}.img.xz'
    if boot["url"] != expected:
      raise ValueError("auto boot URL must match repository, release tag and hash_raw")
  origin = pin["derived_from"]
  url = urlsplit(origin["boot_url"])
  if (url.scheme != "https" or url.netloc != "commadist.azureedge.net" or url.query or url.fragment
      or url.path != f'/agnosupdate/boot-{origin["boot_hash_raw"]}.img.xz'):
    raise ValueError("auto derived_from.boot_url must name its stock hash on commadist")


def validate_supplicant(supplicant):
  if not isinstance(supplicant, dict):
    raise ValueError("wpa_supplicant must be an object")
  keys = ("path", "sha256", "copyright", "stock_sha256")
  for key in keys:
    if key not in supplicant:
      raise ValueError(f"missing wpa_supplicant.{key}")
  if set(supplicant) != set(keys):
    raise ValueError("unexpected wpa_supplicant keys")
  for key in ("sha256", "stock_sha256"):
    if not isinstance(supplicant[key], str) or not re.fullmatch(r"[0-9a-f]{64}", supplicant[key]):
      raise ValueError(f"wpa_supplicant.{key} must be a SHA-256 hash")
  for key in ("path", "copyright"):
    repo_path(supplicant[key])


def agnos20(version):
  return tuple(map(int, version.split("."))) >= (20,)


def validate_modem(modem, init="systemd"):
  # The same three forms for both init systems; only the key naming the stock service differs (MODEM_SERVICE_KEY).
  if init not in MODEM_SERVICE_KEY:
    raise ValueError(f"init must be one of {', '.join(INITS)}")
  service = MODEM_SERVICE_KEY[init]
  if not isinstance(modem, dict):
    raise ValueError("modem must be an object")
  if "override" in modem:
    if set(modem) != MODEM_NONE_KEYS - {"service_sha256"} | {service} or modem["override"] != "none":
      raise ValueError(f'a modem object without an override must be exactly {{"override": "none", "stock_sha256", "{service}"}}')
    for key in ("stock_sha256", service):
      if not isinstance(modem[key], str) or not re.fullmatch(r"[0-9a-f]{64}", modem[key]):
        raise ValueError(f"modem.{key} must be a SHA-256 hash")
    return
  if "helper" in modem:
    if set(modem) != APN_HELPER_KEYS - {"service_sha256"} | {service} or modem["helper"] != "apn-auth":
      raise ValueError('an APN-auth helper object must be exactly {"helper": "apn-auth", "path", "sha256", "stock_sha256", '
                       f'"{service}"}}')
    for key in ("sha256", "stock_sha256", service):
      if not isinstance(modem[key], str) or not re.fullmatch(r"[0-9a-f]{64}", modem[key]):
        raise ValueError(f"modem.{key} must be a SHA-256 hash")
    repo_path(modem["path"])
    return
  # runit: the override is "reviewed stock + patch" (like networkd), so its block names the patch too
  keys = MODEM_RUNIT_KEYS if init == "runit" else {"path", "sha256", "stock_sha256", service}
  for key in sorted(keys):
    if key not in modem:
      raise ValueError(f"missing modem.{key}")
  if set(modem) != keys:
    raise ValueError("unexpected modem keys")
  for key in ("sha256", "stock_sha256", service):
    if not isinstance(modem[key], str) or not re.fullmatch(r"[0-9a-f]{64}", modem[key]):
      raise ValueError(f"modem.{key} must be a SHA-256 hash")
  repo_path(modem["path"])
  if init == "runit":
    repo_path(modem["patch"])


def validate_networkd(networkd):
  """A runit pin's networkd block: the override ({path, sha256, stock_sha256, patch, service_line_sha256}) or
  {"override": "none", "stock_sha256"}. Schema only; G10 decides whether it may ship."""
  if not isinstance(networkd, dict):
    raise ValueError("networkd must be an object")
  if "override" in networkd:
    if set(networkd) != NETWORKD_NONE_KEYS or networkd["override"] != "none":
      raise ValueError('a networkd object without an override must be exactly {"override": "none", "stock_sha256"}')
    hashes = ("stock_sha256",)
  else:
    for key in sorted(NETWORKD_KEYS):
      if key not in networkd:
        raise ValueError(f"missing networkd.{key}")
    if set(networkd) != NETWORKD_KEYS:
      raise ValueError("unexpected networkd keys")
    for key in ("path", "patch"):
      repo_path(networkd[key])
    hashes = ("sha256", "stock_sha256", "service_line_sha256")
  for key in hashes:
    if not isinstance(networkd[key], str) or not re.fullmatch(r"[0-9a-f]{64}", networkd[key]):
      raise ValueError(f"networkd.{key} must be a SHA-256 hash")


def runit_pin(resolved):
  """The pin (or native record) of a resolved tree when it was reviewed for runit, else None."""
  pin = resolved if resolved["mode"] == "native" else resolved["pin"]
  return pin if pin_init(pin) == "runit" else None


def networkd_override(pin):
  """A runit pin's networkd override block. A runit pin without one is refused: no degraded build."""
  networkd = pin.get("networkd")
  if networkd is None or "override" in networkd:
    raise ValueError("a runit pin needs a networkd override: stock /usr/comma/networkd.py joins with WPA-PSK only, "
                     "so WPA3-only networks would not work (a degraded build is not allowed)")
  validate_networkd(networkd)
  return networkd


def stock_reference(name, digest):
  """The reviewed stock /usr/comma/<name> with this SHA-256 in follow/reference."""
  for path in sorted((ROOT / "follow/reference").glob(f"*/{name}")):
    if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
      return path
  raise ValueError(f"no reviewed stock {name} with SHA-256 {digest} in follow/reference")


def networkd_reference(digest):
  """The reviewed stock /usr/comma/networkd.py with this SHA-256 in follow/reference."""
  return stock_reference("networkd.py", digest)


def reviewed_patched(name, block, target):
  """The reviewed stock /usr/comma/<name> with the pin block's patch applied (in a scratch repository of its own), as bytes.
  target is the file's path as the patch's a/ and b/ paths name it."""
  reference = stock_reference(name, block["stock_sha256"])
  patch_file = repo_path(block["patch"])
  with tempfile.TemporaryDirectory(prefix=f"wpa3-{name.split('.')[0]}-") as directory:
    path = Path(directory) / target
    path.parent.mkdir(parents=True)
    path.write_bytes(reference.read_bytes())
    for command in (["init", "-q"], ["apply", "--whitespace=nowarn", str(patch_file)]):
      subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *command], cwd=directory, check=True,
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return path.read_bytes()


def networkd_patched(networkd):
  """The reviewed stock networkd.py with the pin's patch applied, as bytes."""
  return reviewed_patched("networkd.py", networkd, NETWORKD_PATCH_TARGET)


def modem_patched(modem):
  """runit pins: the reviewed stock modem.py with the pin's patch applied, as bytes."""
  return reviewed_patched("modem.py", modem, MODEM_PATCH_TARGET)


def networkd_source(pin):
  """The pinned AGNOS networkd override's bytes, after checking them against the pin, against the reviewed stock reference
  plus the patch, against a stdlib import allowlist, and for the SAE change and the fork marker."""
  networkd = networkd_override(pin)
  try:
    data = repo_path(networkd["path"]).read_bytes()
  except OSError as error:
    raise ValueError(f"networkd override {networkd['path']}: {error.strerror or error}") from error
  if hashlib.sha256(data).hexdigest() != networkd["sha256"]:
    raise ValueError("networkd override SHA-256 differs from pin")
  if networkd_patched(networkd) != data:
    raise ValueError(f"networkd override is not the reviewed stock {networkd['stock_sha256'][:9]} + {Path(networkd['patch']).name}")
  for node in ast.walk(ast.parse(data)):
    if isinstance(node, ast.Import):
      modules = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
      modules = [node.module or ""] if not node.level else [""]
    else:
      continue
    if any(module not in NETWORKD_ALLOWED_IMPORTS for module in modules):
      raise ValueError(f"networkd import outside stdlib allowlist: {', '.join(modules)}")
  text = data.decode()
  missing = [marker for marker in NETWORKD_SAE_MARKERS if marker not in text]
  if not any(line == NETWORKD_FORK_MARKER or line.startswith(NETWORKD_FORK_MARKER + "  # ") for line in text.splitlines()):
    missing.append(NETWORKD_FORK_MARKER.strip())
  if missing:
    raise ValueError(f"networkd override lacks {', '.join(missing)}")
  return data


def networkd_row(pin):
  """The launcher's override table row for this pin: stock sha256, tree file, override sha256, service line sha256."""
  networkd = networkd_override(pin)
  return f"{networkd['stock_sha256']}:{NETWORKD_OVERRIDE_PATH}:{networkd['sha256']}:{networkd['service_line_sha256']}"


def runit_values(script, present=True):
  """The runit launcher's launch_env.sh values (RUNIT_VALUES); present=False asserts that none of their names occur."""
  text = script.decode("utf-8")
  if not present:
    if any(name in text for name, _ in RUNIT_VALUES):
      raise ValueError("launch_env.sh carries runit launcher values, but the pin is not for runit")
    return None
  values = []
  for name, pattern in RUNIT_VALUES:
    assignment = re.compile(r'^export ' + name + r'="(' + pattern + r')"$', re.M)
    matches = list(assignment.finditer(text))
    if len(matches) != 1 or name in assignment.sub("", text):
      raise ValueError(f"launch_env.sh requires exactly one literal {name}")
    values.append(matches[0][1])
  return tuple(values)


def apply_runit_bundle(repo, env, resolved):
  """runit pins: put wpa3/networkd.py and fill the runit launcher's values (its form is already applied). Else nothing."""
  pin = runit_pin(resolved)
  if pin is None:
    return
  data = networkd_source(pin)
  launch_env = git(repo, "show", ":launch_env.sh", env=env)
  for name, value in (("INIT", "runit"), ("NETWORKD_OVERRIDES", networkd_row(pin)),
                      ("SUPPLICANT_SHA256", pin.get("wpa_supplicant", {}).get("sha256", ""))):
    placeholder = f"__WPA3_{name}__".encode()
    if launch_env.count(placeholder) != 1:
      raise ValueError(f"expected exactly one {placeholder.decode()} placeholder")
    launch_env = launch_env.replace(placeholder, value.encode())
  put_blob(repo, env, "launch_env.sh", launch_env)
  put_blob(repo, env, NETWORKD_OVERRIDE_PATH, data, mode="100644")


def check_runit_bundle(repo, tree, resolved):
  """runit: the composed networkd override, launcher form, launcher values and UI marker form are the pinned ones.
  Any other tree: none of them ships."""
  pin = runit_pin(resolved)
  launch_env = blob(repo, tree, "launch_env.sh")
  launcher = blob(repo, tree, "launch_chffrplus.sh")
  listing = git(repo, "ls-tree", tree, "--", NETWORKD_OVERRIDE_PATH)
  if pin is None:
    if listing:
      raise ValueError(f"{NETWORKD_OVERRIDE_PATH} ships only with a runit pin")
    if b"function wpa3_networkd_override" in launcher:
      raise ValueError(f"{LAUNCHER_RUNIT_PATCH.name} ships only with a runit pin")
    if b"WPA3_MODEM_SERVICE_LINE_SHA256" in launch_env:
      raise ValueError(f"{MODEM_RUNIT_LAUNCHER_PATCH.name} ships only with a runit pin")
    if git(repo, "ls-tree", tree, "--", UI_AGNOS_NETWORKD_TEST):
      raise ValueError(f"{UI_AGNOS_NETWORKD_PATCH.name} ships only with a runit pin")
    runit_values(launch_env, present=False)
    return
  data = networkd_source(pin)
  if not listing.startswith(b"100644 blob ") or blob(repo, tree, NETWORKD_OVERRIDE_PATH) != data:
    raise ValueError(f"composed {NETWORKD_OVERRIDE_PATH} must be the pinned networkd override with mode 100644")
  if runit_values(launch_env) != ("runit", networkd_row(pin), pin.get("wpa_supplicant", {}).get("sha256", "")):
    raise ValueError("composed runit launch values differ from pin")
  if b"function wpa3_supplicant_override" in launcher or b"\n  wpa3_networkd_override\n" not in launcher:
    raise ValueError(f"a runit tree needs {LAUNCHER_RUNIT_PATCH.name}, without the systemd supplicant override")
  with temporary_index(repo, tree) as (env, _):
    if b"function wpa3_modem_override {\n" in launcher:
      # The runit modem launcher is stacked on this form: take it off first (check_modem_bundle checks it and its pin)
      try:
        git(repo, "apply", "--cached", "--reverse", "--include=launch_chffrplus.sh", str(MODEM_RUNIT_LAUNCHER_PATCH), env=env)
      except subprocess.CalledProcessError as error:
        raise ValueError(f"a runit tree's modem launcher must be {MODEM_RUNIT_LAUNCHER_PATCH.name} as composed: "
                         f"{error_text(error)}") from error
    for patch, include in ((LAUNCHER_RUNIT_PATCH, ["--include=launch_chffrplus.sh"]), (runit_ui_form(repo, tree), [])):
      try:
        git(repo, "apply", "--cached", "--reverse", "--check", *include, str(patch), env=env)
      except subprocess.CalledProcessError as error:
        raise ValueError(f"a runit tree needs {patch.name} as composed: {error_text(error)}") from error


def runit_ui_form(repo, tree):
  """The UI form a runit tree carries last: the marker form stacked on ui-wpa3-networkd.patch while openpilot ships
  networkd.py (#39719), else ui-wpa3-agnos-networkd.patch (networkd is in AGNOS, #39739)."""
  return UI_NETWORKD_MARKER_PATCH if git(repo, "ls-tree", tree, "--", NETWORKD_PATH) else UI_AGNOS_NETWORKD_PATCH


def boot_placeholder(pin):
  """True for a pin whose WPA3 boot is not built yet (a candidate in follow/candidates/): a boot hash is the placeholder."""
  boot = pin.get("boot")
  return isinstance(boot, dict) and any(boot.get(key) == PLACEHOLDER_SHA256 for key in ("hash", "hash_raw", "ondevice_hash"))


def modem_override_none(pin):
  """True when the pin records that this AGNOS ships no modem override ({"override": "none", ...})."""
  return isinstance(pin.get("modem"), dict) and "override" in pin["modem"]


def modem_helper(pin):
  """True when the pin ships the APN-auth helper ({"helper": "apn-auth", ...}) instead of a modem override."""
  return isinstance(pin.get("modem"), dict) and "helper" in pin["modem"]


def apn_ui_left_out(resolved, apn):
  """--apn auto on AGNOS >= 20 with a pin that ships no modem override: no APN-auth UI and no wpa3/modem.py.

  compose, --inputs-only and gates all take this decision here. The modem launcher patch is still applied, with
  empty pin values, so the launcher leaves stock modem.py running and reports "inactive unpinned".
  """
  pin = resolved if resolved["mode"] == "native" else resolved["pin"]
  return apn == "auto" and agnos20(resolved["version"]) and modem_override_none(pin)


def modem_source(pin):
  if "modem" not in pin:
    raise ValueError("AGNOS >= 20 APN auto requires a pinned modem override")
  modem = pin["modem"]
  init = pin_init(pin)
  validate_modem(modem, init)
  if modem_override_none(pin):
    raise ValueError("pin ships no modem override")
  if modem_helper(pin):
    raise ValueError("pin ships the APN-auth helper, not a modem override")
  data = repo_path(modem["path"]).read_bytes()
  if hashlib.sha256(data).hexdigest() != modem["sha256"]:
    raise ValueError("modem SHA-256 differs from pin")
  if init == "runit":
    # runit: the reviewed stock modem.py + the pin's patch, with the marker the runit launcher waits for
    if modem_patched(modem) != data:
      raise ValueError(f"modem override is not the reviewed stock {modem['stock_sha256'][:9]} + {Path(modem['patch']).name}")
    if MODEM_FORK_MARKER not in data.decode().splitlines():
      raise ValueError("modem override lacks the fork_apn_auth marker line")
  allowed = MODEM_RUNIT_ALLOWED_IMPORTS if init == "runit" else MODEM_ALLOWED_IMPORTS
  for node in ast.walk(ast.parse(data)):
    if isinstance(node, ast.Import):
      modules = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
      modules = [node.module or ""] if not node.level else [""]
    else:
      continue
    if any(module not in allowed for module in modules):
      raise ValueError(f"modem import outside stdlib allowlist: {', '.join(modules)}")
  return data


def helper_source(pin):
  """The pinned helper's bytes, after a static check of its imports, AT commands and literals."""
  if not modem_helper(pin):
    raise ValueError("pin ships no APN-auth helper")
  modem = pin["modem"]
  validate_modem(modem, pin_init(pin))
  data = repo_path(modem["path"]).read_bytes()
  if hashlib.sha256(data).hexdigest() != modem["sha256"]:
    raise ValueError("APN-auth helper SHA-256 differs from pin")
  tree = ast.parse(data)
  parts, literals = set(), set()
  for node in ast.walk(tree):
    if isinstance(node, ast.Import):
      modules = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom):
      modules = [node.module or ""] if not node.level else [""]
    else:
      modules = []
    if any(module not in APN_HELPER_ALLOWED_IMPORTS for module in modules):
      raise ValueError(f"APN-auth helper import outside its allowlist: {', '.join(modules)}")
    if isinstance(node, ast.JoinedStr):
      parts.update(id(value) for value in node.values)
      first = node.values[0] if node.values else None
      if (isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith("AT")
          and not first.value.startswith(APN_HELPER_AT_PREFIXES)):
        raise ValueError(f"APN-auth helper AT f-string outside its allowlist: {first.value!r}")
  for node in ast.walk(tree):
    if not isinstance(node, ast.Constant) or not isinstance(node.value, (str, bytes)):
      continue
    text = node.value if isinstance(node.value, str) else node.value.decode("latin-1")
    literals.add(text)
    found = [word for word in APN_HELPER_FORBIDDEN if word in text]
    if found:
      raise ValueError(f"APN-auth helper string contains forbidden {found[0]!r}")
    if id(node) not in parts and text.startswith("AT") and text not in APN_HELPER_AT:
      raise ValueError(f"APN-auth helper AT command outside its allowlist: {text!r}")
  missing = [literal for literal in APN_HELPER_LITERALS if literal not in literals]
  if missing:
    raise ValueError(f"APN-auth helper lacks {', '.join(missing)}")
  return data


def stock_contract(pin):
  """The reviewed stock modem.py the helper pin names must hold what the helper relies on, and no APN auth."""
  digest = pin["modem"]["stock_sha256"]
  for path in sorted((ROOT / "follow/reference").glob("*/modem.py")):
    if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
      text = path.read_text()
      break
  else:
    raise ValueError(f"no reviewed stock modem.py with SHA-256 {digest} in follow/reference")
  missing = [literal for literal in APN_HELPER_STOCK_LITERALS if literal not in text]
  if "DIAL_CID = 1" not in text.splitlines():
    missing.append("DIAL_CID = 1")
  if missing:
    raise ValueError(f"reviewed stock modem.py {digest[:9]} breaks the helper contract: lacks {', '.join(missing)}")
  for word in ("CGAUTH", "QICSGP"):
    if word in text:
      raise ValueError(f"reviewed stock modem.py {digest[:9]} handles APN auth itself ({word})")
  return path


def helper_values(script):
  values, text = [], script.decode("utf-8")
  for name in ("WPA3_APN_HELPER_SHA256", "WPA3_APN_HELPER_STOCK_SHA256"):
    assignment = re.compile(r'^export ' + name + r'="([0-9a-f]{64})"$', re.M)
    matches = list(assignment.finditer(text))
    if len(matches) != 1 or name in assignment.sub("", text):
      raise ValueError(f"launch_env.sh requires exactly one literal {name}")
    values.append(matches[0][1])
  return tuple(values)


def modem_values(script, empty=False):
  values = []
  text = script.decode("utf-8")
  for name in ("STOCK_SHA256", "SERVICE_SHA256", "SHA256"):
    name = "WPA3_MODEM_" + name
    assignment = re.compile(r'^export ' + name + (r'="()"$' if empty else r'="([0-9a-f]{64})"$'), re.M)
    matches = list(assignment.finditer(text))
    if len(matches) != 1 or name in assignment.sub("", text):
      raise ValueError(f"launch_env.sh requires exactly one {'empty' if empty else 'literal'} {name}")
    values.append(matches[0][1])
  return tuple(values)


def modem_runit_values(script):
  """The runit modem launcher's launch_env.sh values (MODEM_RUNIT_VALUES), each exactly once and literal."""
  values = []
  text = script.decode("utf-8")
  for name, _ in MODEM_RUNIT_VALUES:
    name = "WPA3_MODEM_" + name
    assignment = re.compile(r'^export ' + name + r'="([0-9a-f]{64})"$', re.M)
    matches = list(assignment.finditer(text))
    if len(matches) != 1 or name in assignment.sub("", text):
      raise ValueError(f"launch_env.sh requires exactly one literal {name}")
    values.append(matches[0][1])
  return tuple(values)


def apply_modem_bundle(repo, env, resolved):
  pin = resolved if resolved["mode"] == "native" else resolved["pin"]
  if pin_init(pin) == "runit" and modem_override_none(pin):
    # runit without a modem override: stock modem.py runs and the tree carries no modem launcher.
    return
  if pin_init(pin) == "runit" and not modem_helper(pin):
    # runit: launcher-modem-runit.patch (stacked on launcher-wpa3-runit.patch), its three pinned values, wpa3/modem.py.
    data = modem_source(pin)
    git(repo, "apply", "--cached", "--whitespace=error", str(MODEM_RUNIT_LAUNCHER_PATCH), env=env)
    launch_env = git(repo, "show", ":launch_env.sh", env=env)
    for name, key in MODEM_RUNIT_VALUES:
      placeholder = f"__WPA3_MODEM_{name}__".encode()
      if launch_env.count(placeholder) != 1:
        raise ValueError(f"expected exactly one {placeholder.decode()} placeholder")
      launch_env = launch_env.replace(placeholder, pin["modem"][key].encode())
    put_blob(repo, env, "launch_env.sh", launch_env)
    put_blob(repo, env, MODEM_PATH, data, mode="100644")
    return
  problem = launcher_init_problem((APN_HELPER_LAUNCHER_PATCH if modem_helper(pin) else MODEM_LAUNCHER_PATCH,), pin_init(pin))
  if problem:
    raise ValueError(f"AGNOS {resolved['version']} pin is for {pin_init(pin)} but {problem}")
  if modem_helper(pin):
    # The helper launcher, its two pinned values and wpa3/apn_auth.py; launcher-modem-agnos20.patch is not applied.
    data = helper_source(pin)
    git(repo, "apply", "--cached", "--whitespace=error", str(APN_HELPER_LAUNCHER_PATCH), env=env)
    launch_env = git(repo, "show", ":launch_env.sh", env=env)
    for name, key in (("SHA256", "sha256"), ("STOCK_SHA256", "stock_sha256")):
      placeholder = f"__WPA3_APN_HELPER_{name}__".encode()
      if launch_env.count(placeholder) != 1:
        raise ValueError(f"expected exactly one {placeholder.decode()} placeholder")
      launch_env = launch_env.replace(placeholder, pin["modem"][key].encode())
    put_blob(repo, env, "launch_env.sh", launch_env)
    put_blob(repo, env, APN_HELPER_PATH, data, mode="100644")
    return
  # A pin without an override gets the launcher with empty values ("inactive unpinned") and no wpa3/modem.py.
  none = modem_override_none(pin)
  data = None if none else modem_source(pin)
  git(repo, "apply", "--cached", "--whitespace=error", str(MODEM_LAUNCHER_PATCH), env=env)
  launch_env = git(repo, "show", ":launch_env.sh", env=env)
  for name, key in (("STOCK_SHA256", "stock_sha256"), ("SERVICE_SHA256", "service_sha256"), ("SHA256", "sha256")):
    placeholder = f"__WPA3_MODEM_{name}__".encode()
    if launch_env.count(placeholder) != 1:
      raise ValueError(f"expected exactly one {placeholder.decode()} placeholder")
    launch_env = launch_env.replace(placeholder, b"" if none else pin["modem"][key].encode())
  put_blob(repo, env, "launch_env.sh", launch_env)
  if not none:
    put_blob(repo, env, MODEM_PATH, data, mode="100644")


def check_modem_launcher(repo, tree, init="systemd"):
  launcher = blob(repo, tree, "launch_chffrplus.sh")
  if init == "runit":
    # One modem launcher, the runit form, called right after networkd's (before the update check)
    if (launcher.count(b"function wpa3_modem_override {\n") != 1 or b"function wpa3_supplicant_override" in launcher
        or not re.search(rb"\n  wpa3_networkd_override\n(?:  #[^\n]*\n)*  wpa3_modem_override\n", launcher)):
      raise ValueError(f"the APN UI on runit requires {MODEM_RUNIT_LAUNCHER_PATCH.name} in the same tree")
    patch = MODEM_RUNIT_LAUNCHER_PATCH
  else:
    if b"function wpa3_modem_override {\n" not in launcher or b"  wpa3_supplicant_override\n  wpa3_modem_override\n" not in launcher:
      raise ValueError("AGNOS-20 APN UI requires launcher-modem patch in the same tree")
    patch = MODEM_LAUNCHER_PATCH
  # Verify the complete launcher addition, not just a function-name marker.
  with temporary_index(repo, tree) as (env, _):
    git(repo, "apply", "--cached", "--reverse", "--check", "--include=launch_chffrplus.sh", str(patch), env=env)


def check_modem_bundle(repo, tree, resolved, required=False):
  if not agnos20(resolved["version"]):
    return
  has_ui = bool(git(repo, "ls-tree", tree, "--", "openpilot/common/hardware/comma/apn_auth_store.py"))
  pin = resolved if resolved["mode"] == "native" else resolved["pin"]
  has_helper = bool(git(repo, "ls-tree", tree, "--", APN_HELPER_PATH))
  if modem_helper(pin):
    check_helper_bundle(repo, tree, resolved, pin, has_ui, has_helper, required)
    return
  if has_helper:
    raise ValueError(f"{APN_HELPER_PATH} ships only with an APN-auth helper pin")
  if modem_override_none(pin):
    # Assert absence: stock modem.py runs, so neither the APN-auth UI nor an override may ship.
    if has_ui:
      raise ValueError(f"AGNOS {resolved['version']} pins no modem override; the APN-auth UI must not ship")
    if git(repo, "ls-tree", tree, "--", MODEM_PATH):
      raise ValueError(f"AGNOS {resolved['version']} pins no modem override; {MODEM_PATH} must not ship")
    if required and pin_init(pin) == "runit":
      if b"function wpa3_modem_override" in blob(repo, tree, "launch_chffrplus.sh"):
        raise ValueError(f"AGNOS {resolved['version']} is for runit and pins no modem override; no modem launcher may ship")
      if b"WPA3_MODEM_" in blob(repo, tree, "launch_env.sh"):
        raise ValueError(f"AGNOS {resolved['version']} is for runit and pins no modem override; no modem launch values may ship")
    elif required:
      check_modem_launcher(repo, tree)
      modem_values(blob(repo, tree, "launch_env.sh"), empty=True)
    return
  if not required and not has_ui:
    return
  data = modem_source(pin)
  if not git(repo, "ls-tree", tree, "--", MODEM_PATH) or blob(repo, tree, MODEM_PATH) != data:
    raise ValueError("AGNOS-20 APN UI requires the pinned modem override in the same tree")
  if not git(repo, "ls-tree", tree, "--", MODEM_PATH).startswith(b"100644 blob "):
    raise ValueError("composed modem override must have mode 100644")
  modem = pin["modem"]
  if pin_init(pin) == "runit":
    check_modem_launcher(repo, tree, "runit")
    if modem_runit_values(blob(repo, tree, "launch_env.sh")) != tuple(modem[key] for _, key in MODEM_RUNIT_VALUES):
      raise ValueError("composed runit modem launch values differ from pin")
    return
  check_modem_launcher(repo, tree)
  if modem_values(blob(repo, tree, "launch_env.sh")) != (modem["stock_sha256"], modem["service_sha256"], modem["sha256"]):
    raise ValueError("composed modem launch values differ from pin")


def check_helper_bundle(repo, tree, resolved, pin, has_ui, has_helper, required):
  version = resolved["version"]
  if not required and not has_ui and not has_helper:
    return
  if not has_ui or not has_helper:
    raise ValueError(f"AGNOS {version}: the APN UI and the APN-auth helper must ship together")
  data = helper_source(pin)
  listing = git(repo, "ls-tree", tree, "--", APN_HELPER_PATH)
  if blob(repo, tree, APN_HELPER_PATH) != data or not listing.startswith(b"100644 blob "):
    raise ValueError(f"composed {APN_HELPER_PATH} must be the pinned helper with mode 100644")
  if git(repo, "ls-tree", tree, "--", MODEM_PATH):
    raise ValueError(f"{MODEM_PATH} must not ship with the APN-auth helper")
  launcher = blob(repo, tree, "launch_chffrplus.sh")
  if b"function wpa3_modem_override" in launcher:
    raise ValueError("the modem override launcher must not ship with the APN-auth helper")
  if b"function wpa3_apn_helper {\n" not in launcher or b"  wpa3_supplicant_override\n  wpa3_apn_helper\n" not in launcher:
    raise ValueError("the APN-auth helper requires launcher-apn-helper patch in the same tree")
  with temporary_index(repo, tree) as (env, _):
    git(repo, "apply", "--cached", "--reverse", "--check", "--include=launch_chffrplus.sh", str(APN_HELPER_LAUNCHER_PATCH), env=env)
  launch_env = blob(repo, tree, "launch_env.sh")
  if helper_values(launch_env) != (pin["modem"]["sha256"], pin["modem"]["stock_sha256"]):
    raise ValueError("composed APN-auth helper launch values differ from pin")
  if b"WPA3_MODEM_" in launch_env:
    raise ValueError("launch_env.sh must not carry modem override values with the APN-auth helper")
  store = blob(repo, tree, "openpilot/common/hardware/comma/apn_auth_store.py")
  if b"/run/wpa3_apn_helper_state" not in store or b"/run/wpa3_modem_state" in store:
    raise ValueError("the APN-auth helper requires the helper form of the APN UI")
  stock_contract(pin)


def repo_path(value):
  if (not isinstance(value, str) or not value or "\0" in value or Path(value).is_absolute()
      or ".." in Path(value).parts or Path(value) == Path(".")):
    raise ValueError("wpa_supplicant paths must be relative files inside the repo")
  path = (ROOT / value).resolve()
  if not path.is_relative_to(ROOT.resolve()) or path == ROOT.resolve():
    raise ValueError("wpa_supplicant paths must stay inside the repo")
  return path


def supplicant_files(pin):
  if "wpa_supplicant" not in pin:
    return {}
  supplicant = pin["wpa_supplicant"]
  binary = repo_path(supplicant["path"]).read_bytes()
  if hashlib.sha256(binary).hexdigest() != supplicant["sha256"]:
    raise ValueError("wpa_supplicant SHA-256 differs from pin")
  return {
    path: (mode, binary if key == "path" else repo_path(supplicant[key]).read_bytes())
    for path, (key, mode) in SUPPLICANT_FILES.items()
  }


def load_pin(repo, upstream, pin_file):
  version = launch_values(blob(repo, upstream, "launch_env.sh"))[0]
  resolved = json.loads(Path(pin_file).read_text())
  if resolved["mode"] not in ("pinned", "derived", "native"):
    raise ValueError("unknown resolved pin mode")
  if resolved["version"] != version:
    raise ValueError(f"resolved pin version {resolved['version']!r} does not match upstream AGNOS {version!r}")
  if resolved["mode"] == "native":
    if "wpa_supplicant" in resolved:
      validate_supplicant(resolved["wpa_supplicant"])
    if "modem" in resolved:
      validate_modem(resolved["modem"])
    return resolved
  if resolved["mode"] == "derived" and not resolved.get("base"):
    raise ValueError("derived pin has no base version")
  # A derived pin carries its base's review, including an implied init system; G10 checks it against the image.
  validate_pin(version, resolved["pin"], reviewed=resolved["base"] if resolved["mode"] == "derived" else None)
  if boot_placeholder(resolved["pin"]):
    raise ValueError(f"pin {version}: the WPA3 boot is a placeholder (not built yet); fill in the released boot first")
  # Match upstream's field order even if resolved JSON has been reordered.
  resolved["pin"]["boot"] = {key: resolved["pin"]["boot"][key] for key in BOOT_KEYS}
  return resolved


def inputs_hash(upstream, resolved, launcher_patch, tether="off", apn="off", apn_patch=None, apn_family="nightly", ui_patch=UI_PATCH,
                tether_patch=None):
  # Hash the entire resolved pin as canonical JSON, independent of file formatting.
  if tether_patch is None:
    tether_patch = TETHER_PATCH
  left_out = apn_ui_left_out(resolved, apn)
  pin = resolved if resolved["mode"] == "native" else resolved["pin"]
  helper = agnos20(resolved["version"]) and apn == "auto" and modem_helper(pin)
  runit = runit_pin(resolved) is not None
  compose_sha256 = LEGACY_COMPOSE_SHA256
  if agnos20(resolved["version"]):
    compose_sha256 = PYRAY_COMPOSE_SHA256
    if apn == "auto" and apn_patch is not None and apn_patch.name.endswith("-agnos20-nb.patch"):
      compose_sha256 = RAYLIB_NB_COMPOSE_SHA256
      if launcher_patch.name == "launcher-wpa3-snd.patch":
        compose_sha256 = SND_COMPOSE_SHA256
  no_tether_form = tether == "apply" and tether_patch in (TETHER_NETWORKD, TETHER_AGNOS_NETWORKD)
  if ui_patch.name != "ui-wpa3.patch" or (tether == "apply" and not no_tether_form and tether_patch.name != "tethering-nat.patch"):
    compose_sha256 = WORKER_COMPOSE_SHA256
  if apn == "auto" and apn_patch is not None and apn_patch.name == APN_RELEASE_EXPMODE_PATCH.name:
    compose_sha256 = EXPMODE_COMPOSE_SHA256
  if launcher_patch.name == LAUNCHER_NOPERM_PATCH.name:
    compose_sha256 = NOPERM_COMPOSE_SHA256
  if left_out:
    compose_sha256 = MODEM_NONE_COMPOSE_SHA256
  if helper:
    compose_sha256 = HELPER_COMPOSE_SHA256
  if ui_patch.name == UI_NETWORKD_PATCH.name:
    compose_sha256 = NETWORKD_COMPOSE_SHA256
  ui_patches = (ui_patch,)
  if runit:
    # runit forms (AGNOS networkd override, launcher-wpa3-runit.patch, the UI marker form): the live composer digest, to be
    # frozen like NETWORKD_COMPOSE_SHA256 by the next composer change after the first runit publish.
    compose_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    ui_patches = (ui_patch, UI_NETWORKD_MARKER_PATCH) if ui_patch.name == UI_NETWORKD_PATCH.name else (ui_patch,)
    networkd_source(pin)
  inputs = {
    "upstream": upstream,
    "patches": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (launcher_patch, *ui_patches)},
    "pin": identity_pin(resolved),
    "compose.py": compose_sha256,
  }
  if no_tether_form:
    # No form: the upstream commit fixes networkd.py, or the pin fixes AGNOS's networkd override, whose NAT lines were
    # checked.
    inputs.update(tether=tether, tether_patch=tether_patch)
  elif tether == "apply":
    inputs.update(tether=tether, tether_patch=hashlib.sha256(tether_patch.read_bytes()).hexdigest())
    if tether_patch.name != "tethering-nat.patch":
      # Only later forms name themselves; tethering-nat.patch keeps its original two keys.
      inputs["tether_patch_name"] = tether_patch.name
  if apn == "auto" and left_out:
    if apn_patch is not None:
      raise ValueError("a pin without a modem override takes no APN patch")
    # Unlike --apn off, the tree carries the modem launcher; the pin's modem object is in the pin identity.
    inputs.update(apn=apn, apn_patch=None)
  elif apn == "auto":
    if apn_patch is None:
      raise ValueError("APN auto requires a selected patch")
    inputs.update(apn=apn, apn_patch=apn_patch.name, apn_patch_sha256=hashlib.sha256(apn_patch.read_bytes()).hexdigest())
  if agnos20(resolved["version"]):
    if apn_family not in APN_AGNOS20_PATCHES:
      raise ValueError("unknown APN family")
    inputs["apn_family"] = apn_family
  if helper:
    # The helper's bytes are in the pin (modem.sha256); its launcher replaces the modem launcher.
    helper_source(pin)
    stock_contract(pin)
    inputs["launcher-apn-helper-agnos20.patch"] = hashlib.sha256(APN_HELPER_LAUNCHER_PATCH.read_bytes()).hexdigest()
  elif agnos20(resolved["version"]) and apn == "auto":
    if not left_out:
      modem_source(pin)
    if runit:
      if not left_out:  # runit without a modem override carries no modem launcher
        inputs[MODEM_RUNIT_LAUNCHER_PATCH.name] = hashlib.sha256(MODEM_RUNIT_LAUNCHER_PATCH.read_bytes()).hexdigest()
    else:
      inputs["launcher-modem-agnos20.patch"] = hashlib.sha256(MODEM_LAUNCHER_PATCH.read_bytes()).hexdigest()
  if "wpa_supplicant" in pin:
    # The binary digest is in the pin; the accompanying license also affects the tree.
    copyright_file = repo_path(pin["wpa_supplicant"]["copyright"])
    inputs["wpa_supplicant.copyright"] = hashlib.sha256(copyright_file.read_bytes()).hexdigest()
  return hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def identity_pin(resolved):
  # The two review fields constrain publication and do not affect the composed tree.
  if resolved["mode"] == "native":
    return resolved
  origin = resolved["pin"]["derived_from"].copy()
  origin.pop(AGNOS_PY_REVIEWED, None)
  origin.pop("other_partitions", None)
  return {**resolved, "pin": {**resolved["pin"], "derived_from": origin}}


@contextmanager
def temporary_index(repo, upstream):
  # Scratch blobs for syntax checks are not an upstream working tree.
  with tempfile.TemporaryDirectory(prefix="wpa3-", dir=repo) as directory:
    scratch = Path(directory)
    env = {"GIT_INDEX_FILE": str(scratch / "index")}
    git(repo, "read-tree", upstream, env=env)
    yield env, scratch


def select_launcher_patch(repo, upstream, init="systemd"):
  # Exactly one form of those written for the pin's init system must apply.
  matches, diagnostics = [], []
  with temporary_index(repo, upstream) as (env, _):
    for patch in (RUNIT_LAUNCHER_PATCHES if init == "runit" else LAUNCHER_PATCHES):
      try:
        git(repo, "apply", "--cached", "--check", str(patch), env=env)
      except subprocess.CalledProcessError as error:
        diagnostics.append(f"{patch.name}: {error_text(error)}")
      else:
        matches.append(patch)
        diagnostics.append(f"{patch.name}: applies cleanly")
  if len(matches) != 1:
    reason = "no launcher patch applies" if not matches else "more than one launcher patch applies"
    raise ValueError(f"{reason}: {'; '.join(diagnostics)}")
  return matches[0]


def select_ui_patch(repo, env):
  # Exactly one UI form must fit the index, counting a form that is already applied.
  found, diagnostics = [], []
  for patch in UI_PATCHES:
    try:
      git(repo, "apply", "--cached", "--reverse", "--check", str(patch), env=env)
    except subprocess.CalledProcessError:
      pass
    else:
      found.append((patch, "already applied"))
      diagnostics.append(f"{patch.name}: already applied")
      continue
    try:
      git(repo, "apply", "--cached", "--check", "--whitespace=error", str(patch), env=env)
    except subprocess.CalledProcessError as error:
      diagnostics.append(f"{patch.name}: {error_text(error)}")
    else:
      found.append((patch, "applies cleanly"))
      diagnostics.append(f"{patch.name}: applies cleanly")
  if len(found) != 1:
    reason = "no UI patch applies" if not found else "more than one UI patch applies"
    raise ValueError(f"{reason}: {'; '.join(diagnostics)}")
  return found[0]


def apply_ui(repo, env, check=False, init="systemd"):
  patch, state = select_ui_patch(repo, env)
  if patch == UI_AGNOS_NETWORKD_PATCH and init != "runit":
    raise ValueError(f"{patch.name} is for runit pins: only the pinned AGNOS networkd override joins with SAE")
  if check:
    return state
  if state != "already applied":
    git(repo, "apply", "--cached", "--whitespace=error", str(patch), env=env)
  if init == "runit" and patch == UI_NETWORKD_PATCH:
    # Stacked on it: WPA3-only networks only while the fork's networkd runs. Another UI form on a runit pin is held by
    # check_runit_bundle (G10, post_checks), which needs this form in the tree.
    try:
      git(repo, "apply", "--cached", "--reverse", "--check", str(UI_NETWORKD_MARKER_PATCH), env=env)
    except subprocess.CalledProcessError:
      git(repo, "apply", "--cached", "--whitespace=error", str(UI_NETWORKD_MARKER_PATCH), env=env)
  return state if state == "already applied" else "applied"


class NoTetherPatchApplies(subprocess.CalledProcessError):
  # git apply --check failed for every form; still a CalledProcessError, as with the single form.
  def __init__(self, diagnostics):
    super().__init__(1, ["git", "apply", "--check"], stderr=f"no tethering patch applies: {'; '.join(diagnostics)}".encode())


def networkd_nat(repo, env):
  # True for a networkd tree whose hotspot NAT is the reviewed one. Any other networkd tree needs a human.
  tree = git(repo, "write-tree", env=env).decode().strip()
  if not git(repo, "ls-tree", tree, "--", NETWORKD_PATH):
    return False
  lines = blob(repo, tree, NETWORKD_PATH).decode().splitlines()
  if not all(line in lines for line in NETWORKD_NAT_LINES) or not agnos20(launch_values(blob(repo, tree, "launch_env.sh"))[0]):
    raise ValueError(f"{NETWORKD_PATH} hotspot NAT is not the reviewed plain iptables on AGNOS >= 20; human review required")
  return True


def agnos_networkd_nat(pin):
  # True when the runit pin's AGNOS networkd override has the reviewed hotspot lines (AGNOS_NETWORKD_NAT_LINES).
  text = networkd_source(pin).decode()
  lines = text.splitlines()
  return all(line in lines for line in AGNOS_NETWORKD_NAT_LINES) and AGNOS_NETWORKD_NAT_BLOCK in text


def select_tether_patch(repo, env, resolved=None):
  # Looked up at call time, so a substituted TETHER_PATCH is the form that is checked and hashed.
  # None: networkd adds the NAT rule itself, so no form is needed. TETHER_AGNOS_NETWORKD: a runit tree with a manual
  # (pinned) runit pin whose AGNOS networkd override has the reviewed hotspot lines.
  found, already_upstream, diagnostics = [], [], []
  for patch in (TETHER_PATCH, TETHER_WORKER_PATCH):
    try:
      git(repo, "apply", "--cached", "--reverse", "--check", str(patch), env=env)
    except subprocess.CalledProcessError:
      pass
    else:
      already_upstream.append(patch)
      diagnostics.append(f"{patch.name}: already upstream")
      continue
    try:
      git(repo, "apply", "--cached", "--check", "--whitespace=error", str(patch), env=env)
    except subprocess.CalledProcessError as error:
      diagnostics.append(f"{patch.name}: {error_text(error)}")
    else:
      found.append(patch)
      diagnostics.append(f"{patch.name}: applies cleanly")
  if already_upstream:
    raise ValueError(f"tethering patch already upstream; human review required: {'; '.join(diagnostics)}")
  if len(found) > 1:
    raise ValueError(f"more than one tethering patch applies: {'; '.join(diagnostics)}")
  # A runit image runs AGNOS's networkd (the pin's override), never openpilot/system/networkd.py: decide by the pin even
  # when the tree still has that file.
  pin = runit_pin(resolved) if resolved is not None else None
  if pin is not None:
    if found:
      raise ValueError(f"tethering patch applies to a tree whose networkd is in AGNOS; human review required: {'; '.join(diagnostics)}")
    if resolved["mode"] != "pinned":
      raise ValueError(f"the hotspot NAT of a {resolved['mode']} runit pin is not known: /etc/iptables/rules.v4 and boot.sh "
                       f"are not probed, so a {resolved['mode']} runit pin needs a manual pin; human review required")
    if not agnos_networkd_nat(pin):
      raise ValueError("the pinned AGNOS networkd override's hotspot NAT is not the reviewed one (hotspot address, forwarding, "
                       "AGNOS's iptables rules); human review required")
    return TETHER_AGNOS_NETWORKD
  if networkd_nat(repo, env):
    if found:
      raise ValueError(f"tethering patch applies to a networkd tree; human review required: {'; '.join(diagnostics)}")
    return None
  if not found:
    raise NoTetherPatchApplies(diagnostics)
  return found[0]


def apply_tether(repo, env, check=False, resolved=None):
  patch = select_tether_patch(repo, env, resolved)
  if patch is None:
    return TETHER_NETWORKD_RESULT
  if patch == TETHER_AGNOS_NETWORKD:
    return TETHER_AGNOS_NETWORKD_RESULT
  if check:
    return "applies cleanly"
  git(repo, "apply", "--cached", "--whitespace=error", str(patch), env=env)
  return "applied"


def select_apn_patch(repo, upstream, apn_family="nightly", helper=False):
  # upstream is the stacked tree from the caller's UI/tether scratch index. The helper forms add the same new files
  # as the nb forms, so "exactly one applies" cannot choose between them: the pin does (helper=modem_helper(pin)).
  matches, already_upstream, diagnostics = [], [], []
  modern = agnos20(launch_values(blob(repo, upstream, "launch_env.sh"))[0])
  if modern and apn_family not in APN_AGNOS20_PATCHES:
    raise ValueError("unknown APN family")
  candidates = (APN_HELPER_PATCHES if helper else APN_AGNOS20_PATCHES)[apn_family] if modern else APN_PATCHES
  registered = (tuple(p for registry in (APN_AGNOS20_PATCHES, APN_HELPER_PATCHES) for family in registry.values() for p in family)
                if modern else APN_PATCHES)
  with temporary_index(repo, upstream) as (env, _):
    for patch in registered:
      try:
        git(repo, "apply", "--cached", "--reverse", "--check", str(patch), env=env)
      except subprocess.CalledProcessError:
        pass
      else:
        already_upstream.append(patch)
        diagnostics.append(f"{patch.name}: already upstream")
        continue
      if patch not in candidates:
        continue
      try:
        git(repo, "apply", "--cached", "--check", "--whitespace=error", str(patch), env=env)
      except subprocess.CalledProcessError as error:
        diagnostics.append(f"{patch.name}: {error_text(error)}")
      else:
        matches.append(patch)
        diagnostics.append(f"{patch.name}: applies cleanly")
  if already_upstream:
    raise ValueError(f"APN patch already upstream; human review required: {'; '.join(diagnostics)}")
  if len(matches) != 1:
    reason = "no APN patch applies" if not matches else "more than one APN patch applies"
    raise ValueError(f"{reason}: {'; '.join(diagnostics)}")
  return matches[0]


def compose_inputs(repo, upstream, resolved, tether="off", apn="off", apn_family="nightly"):
  init = pin_init(resolved if resolved["mode"] == "native" else resolved["pin"])
  launcher_patch = select_launcher_patch(repo, upstream, init)
  apn_patch = tether_patch = None
  with temporary_index(repo, upstream) as (env, _):
    ui_patch = select_ui_patch(repo, env)[0]
  if tether == "apply" or apn == "auto":
    with temporary_index(repo, upstream) as (env, _):
      apply_ui(repo, env, init=init)
      if tether == "apply":
        tether_patch = select_tether_patch(repo, env, resolved) or TETHER_NETWORKD
        apply_tether(repo, env, resolved=resolved)
      left_out = apn_ui_left_out(resolved, apn)
      if apn == "auto" and not left_out:
        apn_patch = select_apn_patch(repo, git(repo, "write-tree", env=env).decode().strip(), apn_family,
                                     helper=modem_helper(resolved if resolved["mode"] == "native" else resolved["pin"]))
      if agnos20(resolved["version"]):
        git(repo, "apply", "--cached", "--whitespace=error", str(launcher_patch), env=env)
        if apn == "auto":
          apply_modem_bundle(repo, env, resolved)
          if not left_out:
            git(repo, "apply", "--cached", "--whitespace=error", str(apn_patch), env=env)
        check_modem_bundle(repo, git(repo, "write-tree", env=env).decode().strip(), resolved, required=apn == "auto")
  elif agnos20(resolved["version"]):
    check_modem_bundle(repo, upstream, resolved)
  return inputs_hash(upstream, resolved, launcher_patch, tether, apn, apn_patch, apn_family, ui_patch, tether_patch)


def put_blob(repo, env, path, data, mode=None):
  if mode is None:
    mode = git(repo, "ls-files", "--stage", "--", path, env=env).split()[0].decode()
  if mode not in ("100644", "100755"):
    raise ValueError(f"refusing to replace non-regular file {path} (mode {mode})")
  oid = git(repo, "hash-object", "-w", "--stdin", data=data).decode().strip()
  git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{oid},{path}", env=env)


def manifest_bytes(entries, *, trailing_newline=True):
  return (json.dumps(entries, indent=2) + ("\n" if trailing_newline else "")).encode()


def release_notice(resolved):
  pin = resolved.get("pin", {})
  if "auto" not in pin:
    return b""
  if pin["withdrawn"] is not None:
    text = (f"WPA3 kernel {pin['release_tag']} was withdrawn; this update installs "
            f"comma's kernel for AGNOS {resolved['version']}.")
  else:
    text = (f"WPA3 kernel {pin['release_tag']} was built automatically and has NOT been tested on any device, "
            "and never on a comma 3X. Details and how to undo: github.com/shunnag/openpilot")
  return (text + "\n").encode()


def post_checks(repo, upstream, tree, resolved, scratch, tether_result="off", apn_result="off"):
  native = resolved["mode"] == "native"
  pin = resolved if native else resolved["pin"]
  allowed = NATIVE_ALLOWED if native else ALLOWED
  if runit_pin(resolved) is not None:
    allowed = allowed | {NETWORKD_OVERRIDE_PATH}
  check_runit_bundle(repo, tree, resolved)
  if tether_result == "applied":
    allowed = allowed | TETHER_ALLOWED
  if apn_result == "applied":
    allowed = allowed | (APN_ALLOWED - {"openpilot/common/hardware/comma/modem.py"} if agnos20(resolved["version"]) else APN_ALLOWED)
    if agnos20(resolved["version"]):
      allowed = allowed | {APN_HELPER_PATH if modem_helper(pin) else MODEM_PATH}
  # "left-out": APN auto with a pin that ships no modem override; only the modem launcher is added.
  check_modem_bundle(repo, tree, resolved, required=apn_result in ("applied", "left-out"))
  notice = release_notice(resolved)
  if notice:
    allowed = allowed | {"RELEASES.md"}
    if blob(repo, tree, "RELEASES.md") != notice + blob(repo, upstream, "RELEASES.md"):
      raise ValueError("RELEASES.md must contain exactly the one prepended notice line")
    if git(repo, "ls-tree", tree, "--", "RELEASES.md").split()[:1] != git(repo, "ls-tree", upstream, "--", "RELEASES.md").split()[:1]:
      raise ValueError("RELEASES.md mode changed")
  if "wpa_supplicant" not in pin:
    allowed = allowed - SUPPLICANT_FILES.keys()
  changed = git(repo, "diff-tree", "--no-commit-id", "-r", "--name-only", "-z", upstream, tree).decode().split("\0")
  for path in filter(None, changed):
    if path not in allowed and not path.startswith(".github/workflows/"):
      raise ValueError(f"unexpected composed change: {path}")
    if path.endswith(".py") and path in allowed:
      source = scratch / Path(path).name
      source.write_bytes(blob(repo, tree, path))
      py_compile.compile(str(source), cfile=str(source) + "c", doraise=True)
  if git(repo, "ls-tree", "-r", tree, "--", ".github/workflows"):
    raise ValueError("composed tree still contains upstream workflows")
  version = resolved["version"]
  for path in ("launch_chffrplus.sh", "launch_env.sh"):
    subprocess.run(["bash", "-n"], input=blob(repo, tree, path), check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
  launch_env = blob(repo, tree, "launch_env.sh")
  if b"__WPA3_" in launch_env:
    raise ValueError("unfilled launch_env.sh placeholders")
  stock_sha256 = pin.get("wpa_supplicant", {}).get("stock_sha256", "")
  tag, boot_hash = ("", "") if native else (pin["tag"], pin["boot"]["hash_raw"])
  if launch_values(launch_env) != (version, tag, boot_hash, stock_sha256):
    raise ValueError("composed launch_env.sh values do not match the pin")
  for path, (mode, data) in supplicant_files(pin).items():
    oid = git(repo, "hash-object", "--stdin", data=data).decode().strip()
    if git(repo, "ls-tree", tree, "--", path).decode().strip() != f"{mode} blob {oid}\t{path}":
      raise ValueError(f"composed {path} must match the pinned file with mode {mode}")

  original = blob(repo, upstream, MANIFEST)
  if native:
    if blob(repo, tree, MANIFEST) != original or git(repo, "ls-tree", tree, "--", STOCK_MANIFEST):
      raise ValueError("native mode must retain the upstream manifest without agnos.stock.json")
    return
  if blob(repo, tree, STOCK_MANIFEST) != original:
    raise ValueError("stock manifest differs from upstream manifest bytes")
  if not git(repo, "ls-tree", tree, "--", STOCK_MANIFEST).startswith(b"100644 blob "):
    raise ValueError("stock manifest must have mode 100644")
  old_entries = json.loads(original)
  trailing_newline = original.endswith(b"\n")
  new_data = blob(repo, tree, MANIFEST)
  new_entries = json.loads(new_data)
  if new_data != manifest_bytes(new_entries, trailing_newline=trailing_newline):
    raise ValueError("composed manifest is not canonical upstream formatting")
  if [p for p in new_entries if p["name"] == "boot"] != [pin["boot"]]:
    raise ValueError("composed boot entry does not match the pin")
  old_boot = next(p for p in old_entries if p["name"] == "boot")
  restored = [old_boot if p["name"] == "boot" else p for p in new_entries]
  if manifest_bytes(restored, trailing_newline=trailing_newline) != original:
    raise ValueError("non-boot manifest bytes changed")


def apn_left_out_text(resolved):
  return f"off (AGNOS {resolved['version']} pins no modem override)"


def compose(repo, upstream, resolved, tether="off", apn="off", apn_family="nightly"):
  native = resolved["mode"] == "native"
  pin = resolved if native else resolved["pin"]
  files = supplicant_files(pin)
  init = pin_init(pin)
  launcher_patch = select_launcher_patch(repo, upstream, init)
  with temporary_index(repo, upstream) as (env, scratch):
    notice = release_notice(resolved)
    if notice:
      releases = blob(repo, upstream, "RELEASES.md")
      if not re.match(rb"(?:#+ )?Version [^\n]+\n", releases):
        raise ValueError("RELEASES.md must start with the upstream Version heading")
      put_blob(repo, env, "RELEASES.md", notice + releases)
    git(repo, "apply", "--cached", "--whitespace=error", str(launcher_patch), env=env)
    if agnos20(resolved["version"]) and apn == "auto":
      apply_modem_bundle(repo, env, resolved)
    apply_runit_bundle(repo, env, resolved)
    launch_env = git(repo, "show", ":launch_env.sh", env=env)
    for name, value in (("BOOT_TAG", "" if native else pin["tag"]), ("BOOT_HASH", "" if native else pin["boot"]["hash_raw"]),
                        ("SUPPLICANT_STOCK_SHA256", pin.get("wpa_supplicant", {}).get("stock_sha256", ""))):
      placeholder = f"__WPA3_{name}__".encode()
      if launch_env.count(placeholder) != 1:
        raise ValueError(f"expected exactly one {placeholder.decode()} placeholder")
      launch_env = launch_env.replace(placeholder, value.encode())
    put_blob(repo, env, "launch_env.sh", launch_env)
    for path, (mode, data) in files.items():
      put_blob(repo, env, path, data, mode=mode)

    if not native:
      original = blob(repo, upstream, MANIFEST)
      entries = json.loads(original)
      trailing_newline = original.endswith(b"\n")
      assert manifest_bytes(entries, trailing_newline=trailing_newline) == original, "upstream manifest no longer round-trips byte-for-byte"
      if len([p for p in entries if p["name"] == "boot"]) != 1:
        raise ValueError("upstream manifest must have exactly one boot entry")
      put_blob(repo, env, MANIFEST, manifest_bytes([pin["boot"] if p["name"] == "boot" else p for p in entries],
                                                trailing_newline=trailing_newline))
      put_blob(repo, env, STOCK_MANIFEST, original, mode="100644")

    workflows = git(repo, "ls-files", "-z", "--", ".github/workflows", env=env)
    if workflows:
      removals = b"".join(b"0 " + b"0" * len(upstream) + b"\t" + path + b"\0" for path in workflows.split(b"\0") if path)
      git(repo, "update-index", "-z", "--index-info", data=removals, env=env)
    ui_patch = select_ui_patch(repo, env)[0]
    apply_ui(repo, env, init=init)
    tether_patch = (select_tether_patch(repo, env, resolved) or TETHER_NETWORKD) if tether == "apply" else None
    tether_result = apply_tether(repo, env, resolved=resolved) if tether == "apply" else "off"
    apn_patch = None
    left_out = apn_ui_left_out(resolved, apn)
    if apn == "auto" and not left_out:
      apn_patch = select_apn_patch(repo, git(repo, "write-tree", env=env).decode().strip(), apn_family, helper=modem_helper(pin))
      git(repo, "apply", "--cached", "--whitespace=error", str(apn_patch), env=env)
    inputs = inputs_hash(upstream, resolved, launcher_patch, tether, apn, apn_patch, apn_family, ui_patch, tether_patch)
    tree = git(repo, "write-tree", env=env).decode().strip()
    post_checks(repo, upstream, tree, resolved, scratch, tether_result, "applied" if apn_patch else "left-out" if left_out else "off")

  date = git(repo, "show", "-s", "--format=%cI", upstream).decode().strip()
  subject = git(repo, "show", "-s", "--format=%s", upstream).decode().strip()
  identity = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
              for key, value in (("NAME", "openpilot-wpa3-bot"), ("EMAIL", "shunnag@users.noreply.github.com"), ("DATE", date))}
  message = (f"{subject} + WPA3\n\nUpstream-Commit: {upstream}\n"
             f"WPA3-Inputs: {inputs}\nWPA3-AGNOS: {'none' if native else resolved['pin']['release_tag']}\n"
             f"WPA3-Pin: {pin_description(resolved)}\nWPA3-Launcher-Patch: {launcher_patch.name}\n"
             f"WPA3-Tethering-Patch: {tether_result}\n"
             f"WPA3-APN-Patch: {apn_patch.name + ' applied' if apn_patch else apn_left_out_text(resolved) if left_out else 'off'}\n"
             f"WPA3-Boot-Build: {'auto' if 'auto' in pin else 'manual'}\n")
  commit = git(repo, "-c", "commit.gpgsign=false", "commit-tree", tree, "-p", upstream,
               data=message.encode(), env=identity).decode().strip()
  return commit, inputs


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--repo", required=True, type=Path, help="local bare repository")
  parser.add_argument("--upstream", required=True, help="already fetched upstream commit")
  parser.add_argument("--pin-file", required=True, type=Path, help="resolved JSON from pins.py")
  parser.add_argument("--inputs-only", action="store_true", help="print only WPA3-Inputs, without composing")
  parser.add_argument("--tether", choices=("apply", "off"), default="off", help="fork tethering NAT patch")
  parser.add_argument("--apn", choices=("auto", "off"), default="off", help="select the matching APN authentication patch")
  parser.add_argument("--apn-family", choices=("nightly", "release"), default="nightly", help="APN UI family for AGNOS >= 20")
  args = parser.parse_args()
  try:
    repo = args.repo.resolve()
    upstream = resolve_commit(repo, args.upstream)
    resolved = load_pin(repo, upstream, args.pin_file)
    if args.inputs_only:
      print(compose_inputs(repo, upstream, resolved, args.tether, args.apn, args.apn_family))
    else:
      commit, inputs = compose(repo, upstream, resolved, args.tether, args.apn, args.apn_family)
      print(f"{commit}\n{inputs}")
  except (OSError, ValueError, AssertionError, KeyError, subprocess.CalledProcessError, py_compile.PyCompileError) as error:
    print(f"compose: FAIL: {error_text(error)}", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
