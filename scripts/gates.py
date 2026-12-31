#!/usr/bin/env python3
"""Fail closed when the upstream tree or the pinned boot image has drifted."""
import argparse
import json
import os
from pathlib import Path
import sys

from boot_download import fetch_boot
from compose import AGNOS_PY, MANIFEST, apply_tether, apply_ui, blob, error_text, git, launch_values, load_pin, resolve_commit, select_apn_patch, select_launcher_patch, supplicant_files, temporary_index
from compose import agnos20, agnos_py_blobs, apn_ui_left_out, apply_modem_bundle, check_modem_bundle, check_other_partitions, select_tether_patch, select_ui_patch
from compose import APN_HELPER_LAUNCHER_PATCH, MODEM_LAUNCHER_PATCH, MODEM_PATH, MODEM_RUNIT_LAUNCHER_PATCH, NETWORKD_OVERRIDE_PATH, NETWORKD_PATH
from compose import NETWORKD_SAE_MARKERS
from compose import UI_NETWORKD_MARKER_PATCH, UI_NETWORKD_PATCH, apply_runit_bundle, check_runit_bundle, init_implied, launcher_init_problem
from compose import TETHER_AGNOS_NETWORKD, runit_ui_form
from compose import modem_helper, modem_override_none, networkd_override, pin_init
from follow_state import load, mode_value, resolve_supplicant, service_line_sha256


def check_download(boot):
  fetch_boot(boot["url"], boot["hash_raw"], boot["size"])


def check_supplicant(pin):
  data = supplicant_files(pin)["wpa3/wpa_supplicant"][1]
  if (len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01" or data[18:20] != b"\xb7\x00"
      or int.from_bytes(data[16:18], "little") not in (2, 3)):
    raise ValueError("wpa_supplicant must be an ELF64 little-endian aarch64 executable")


def check_g8(resolved, system_hash, state, mode="off", revoke=False):
  mode_value(mode)
  pin = resolved if resolved['mode'] == 'native' else resolved['pin']
  advisory = mode in ('off', 'dryrun') or revoke or pin.get('withdrawn') is not None
  try:
    checked = resolve_supplicant(resolved, system_hash, state, mode)
    if checked != resolved:
      raise ValueError('resolved supplicant does not match G8 probe data')
  except ValueError as error:
    if not advisory:
      raise
    print(f"G8: WARN: {error_text(error)}", flush=True)
  else:
    level = 'WARN' if advisory else 'OK'
    print(f"G8: {level}: probed stock wpa_supplicant and override agree", flush=True)


def check_g10(repo, env, resolved, launcher_patch, apn, state, system_hash):
  """G10: the overrides can activate on this image. Enforced in every follow mode and for pinned, derived and native
  trees alike; env is the scratch index with the UI patch (and on AGNOS >= 20 the launcher forms) applied."""
  version = resolved["version"]
  native = resolved["mode"] == "native"
  pin = resolved if native else resolved["pin"]
  init = pin_init(pin)
  label = "the native tree" if native else f"pin {pin['release_tag']}"
  probe = state["system_probe"].get(system_hash)
  found = None if probe is None else probe.get("init")
  # 1. The image runs the init system the pin was reviewed for. Only AGNOS up to 20.8 (all systemd) may go without a
  # v3 record, and only for a pin that leaves its init system implied.
  if "init" in pin or not init_implied(version):
    if probe is None:
      raise ValueError(f"AGNOS {version} system {system_hash} has not been probed; {label} is for {init}, and only a "
                       "system_probe.py v3 record shows what the image runs")
    if found is None:
      raise ValueError(f"AGNOS {version} system {system_hash} was probed without the init system ({probe['probed_by']}); "
                       f"{label} is for {init} and needs a system_probe.py v3 record")
  if found is not None and found != init:
    raise ValueError(f"AGNOS {version} image runs {found} but {label} is for {init}")
  seen = (f"image runs {init} (probe v3)" if found else
          f"runs systemd (AGNOS up to 20.8; {probe['probed_by'] if probe else 'not probed'})")
  # 2. What the overrides attach to on that init system.
  if init == "systemd":
    if found and not probe["wpa_supplicant_unit"]:
      raise ValueError(f"AGNOS {version} image has no wpa_supplicant.service: the launcher's drop-in has nothing to attach to")
  else:
    networkd = pin.get("networkd")
    if networkd is None or "override" in networkd:
      raise ValueError(f"{label} is for runit but ships no networkd override: stock /usr/comma/networkd.py joins with WPA-PSK only, "
                       "so WPA3-only networks would not work (a degraded build is not allowed)")
    lines = probe["service_lines"] or {}
    checks = [("stock /usr/comma/networkd.py", probe["stock_networkd_sha256"] == networkd["stock_sha256"]),
              ("networkd service line", lines.get("networkd") is not None
               and service_line_sha256(lines["networkd"]) == networkd["service_line_sha256"]),
              ("services.sh frame", probe["service_frame_sha256"] is not None and probe["service_frame_sha256"] == pin["service_frame_sha256"])]
    if "modem" in pin:
      # On the pinned path too (pins.py checks them only for a derived pin): the stock modem.py and its service line the
      # modem block was reviewed with, whether it ships an override or records that it ships none
      checks.append(("stock /usr/comma/modem.py", probe["stock_modem_sha256"] == pin["modem"]["stock_sha256"]))
      checks.append(("modem service line", lines.get("modem") is not None
                     and service_line_sha256(lines["modem"]) == pin["modem"]["service_line_sha256"]))
    changed = [name for name, same in checks if not same]
    if changed:
      raise ValueError(f"AGNOS {version} image differs from {label}: {', '.join(changed)}")
  # 3. The launcher forms selected for this tree are written for that init system.
  forms = [launcher_patch]
  if agnos20(version) and apn == "auto" and not (init == "runit" and modem_override_none(pin)):
    forms.append(APN_HELPER_LAUNCHER_PATCH if modem_helper(pin) else MODEM_RUNIT_LAUNCHER_PATCH if init == "runit"
                 else MODEM_LAUNCHER_PATCH)
  problem = launcher_init_problem(forms, init)
  if problem:
    raise ValueError(f"AGNOS {version} {'image runs' if found else label + ' is for'} {init} but {problem}")
  # 4. The SAE change is in the copy of networkd that will run.
  tree = git(repo, "write-tree", env=env).decode().strip()
  if init == "systemd":
    if git(repo, "ls-tree", tree, "--", NETWORKD_PATH):
      text = blob(repo, tree, NETWORKD_PATH).decode()
      if not all(marker in text for marker in NETWORKD_SAE_MARKERS):
        raise ValueError(f"the SAE change is not in {NETWORKD_PATH}, the networkd this tree runs on {init}")
      where = f"SAE change in {NETWORKD_PATH}"
    else:
      where = "no networkd.py in the tree (NetworkManager)"
  else:
    # runit: AGNOS runs /usr/comma/networkd.py, so the SAE change must be in the override the launcher binds over it:
    # composed as the pin says, equal to the reviewed stock + patch, with the SAE lines and the fork marker, and named in
    # the launcher's table for the probed stock hash.
    check_runit_bundle(repo, tree, resolved)
    networkd = networkd_override(pin)
    ui_form = runit_ui_form(repo, tree)
    where = (f"SAE change in {NETWORKD_OVERRIDE_PATH} {networkd['sha256'][:9]} = reviewed stock {networkd['stock_sha256'][:9]} + "
             f"{networkd['patch'].rsplit('/', 1)[-1]}, launcher row for it, "
             f"{ui_form.name + ' stacked' if ui_form == UI_NETWORKD_MARKER_PATCH else ui_form.name}")
  return f"G10: OK: AGNOS {version} {seen}; {', '.join(p.name for p in forms)} for {init}; {where}"


def run_gates(repo, upstream, pin_file, skip_download=False, published=None, follow_mode=None, revoke=False, tether="off", apn="off", apn_family="nightly"):
  gate = "G1"
  try:
    upstream = resolve_commit(repo, upstream)
    resolved = load_pin(repo, upstream, pin_file)
    version = resolved["version"]
    native = resolved["mode"] == "native"
    pin = resolved if native else resolved["pin"]
    if native:
      print(f"G1: OK: AGNOS {version}: native SAE/H2E in stock boot", flush=True)
      print("G2: SKIP: native stock manifest is retained", flush=True)
      print("G4: SKIP: native stock boot was download-verified by the pin resolver", flush=True)
    else:
      print(f"G1: OK: AGNOS {version} has pin {pin['release_tag']}", flush=True)

      gate = "G2"
      manifest = json.loads(blob(repo, upstream, MANIFEST))
      for name in ("boot", "system"):
        entries = [entry for entry in manifest if entry["name"] == name]
        expected = pin["derived_from"][f"{name}_hash_raw"]
        if len(entries) != 1 or entries[0]["hash_raw"] != expected:
          raise ValueError(f"upstream {name}.hash_raw differs from derived_from ({expected})")
      message = "stock boot/system hashes match derived_from"
      if "other_partitions" in pin["derived_from"]:
        check_other_partitions(manifest, pin["derived_from"]["other_partitions"])
        message += " and other partitions match the reviewed pin"
      print(f"G2: OK: {message}", flush=True)

      gate = "G3"
      oid = git(repo, "rev-parse", f"{upstream}:{AGNOS_PY}").decode().strip()
      if oid not in agnos_py_blobs(pin["derived_from"]):
        raise ValueError(f"upstream agnos.py blob changed: {oid}")
      matched = "matches" if oid == pin["derived_from"]["agnos_py_blob"] else f"{oid} is a reviewed blob"

    gate = "G3"
    launcher_patch = select_launcher_patch(repo, upstream, pin_init(pin))
    with temporary_index(repo, upstream) as (env, _):
      if native:
        print(f"G3: SKIP: pinned agnos.py check in native mode; launcher patch {launcher_patch.name} applies", flush=True)
      else:
        print(f"G3: OK: agnos.py blob {matched} and launcher patch {launcher_patch.name} applies", flush=True)

        gate = "G4"
        if skip_download:
          print("G4: SKIP: --skip-download (offline test only)", flush=True)
        else:
          check_download(pin["boot"])
          print("G4: OK: downloaded xz boot image matches raw hash and size", flush=True)

      gate = "G5"
      ui_patch = select_ui_patch(repo, env)[0]
      ui_result = apply_ui(repo, env, init=pin_init(pin))
      stacked = f" with {UI_NETWORKD_MARKER_PATCH.name}" if pin_init(pin) == "runit" and ui_patch == UI_NETWORKD_PATCH else ""
      print(f"G5: OK: UI patch {ui_patch.name}{stacked} {'applies cleanly' if ui_result == 'applied' else ui_result}", flush=True)
      if tether == "apply":
        tether_patch = select_tether_patch(repo, env, resolved)
        tether_result = apply_tether(repo, env, resolved=resolved)
        print(f"G5: OK: tethering patch {tether_patch.name + ' applies cleanly' if tether_patch not in (None, TETHER_AGNOS_NETWORKD) else tether_result}",
              flush=True)
      left_out = apn_ui_left_out(resolved, apn)
      if left_out:
        print(f"G5: SKIP: APN-auth UI left out: AGNOS {version} pins no modem override", flush=True)
      elif apn == "auto":
        apn_patch = select_apn_patch(repo, git(repo, "write-tree", env=env).decode().strip(), apn_family, helper=modem_helper(pin))
        print(f"G5: OK: APN patch {apn_patch.name} applies cleanly", flush=True)
      if agnos20(version):
        gate = "G9"
        git(repo, "apply", "--cached", "--whitespace=error", str(launcher_patch), env=env)
        if apn == "auto":
          apply_modem_bundle(repo, env, resolved)
          if not left_out:
            git(repo, "apply", "--cached", "--whitespace=error", str(apn_patch), env=env)
        if pin_init(pin) == "runit" and "override" not in pin.get("networkd", {"override": "none"}):
          apply_runit_bundle(repo, env, resolved)  # without a networkd override, G10 holds the tree
        check_modem_bundle(repo, git(repo, "write-tree", env=env).decode().strip(), resolved, required=apn == "auto")
        if left_out and pin_init(pin) == "runit":
          print(f"G9: OK: AGNOS {version} pins no modem override: no APN-auth UI, wpa3/modem.py or modem launcher "
                f"({MODEM_RUNIT_LAUNCHER_PATCH.name} ships only with one)", flush=True)
        elif left_out:
          print(f"G9: OK: AGNOS {version} pins no modem override: no APN-auth UI or wpa3/modem.py; "
                "the modem launcher has empty pins (inactive unpinned)", flush=True)
        elif apn == "auto" and pin_init(pin) == "runit" and not modem_helper(pin):
          modem = pin["modem"]
          print(f"G9: OK: AGNOS {version} APN UI, stdlib modem override {MODEM_PATH} {modem['sha256'][:9]} = reviewed stock "
                f"{modem['stock_sha256'][:9]} + {modem['patch'].rsplit('/', 1)[-1]}, and {MODEM_RUNIT_LAUNCHER_PATCH.name} "
                "verified", flush=True)
        elif apn == "auto" and modem_helper(pin):
          line = (f"G9: OK: AGNOS {version} APN UI with pinned APN-auth helper {pin['modem']['sha256'][:9]}; "
                  f"stock modem.py contract holds on reviewed {pin['modem']['stock_sha256'][:9]}")
          if resolved["mode"] == "derived":
            service = "modem.service" if pin_init(pin) == "systemd" else "modem service line and services.sh frame"
            line += f"; derived pin: pins.py derives it only when the probed stock modem.py and {service} are the base pin's"
          print(line, flush=True)
        else:
          print("G9: OK: AGNOS-20 APN UI, stdlib modem override and pinned launcher bundle verified" if apn == "auto"
                else "G9: OK: no unbundled AGNOS-20 APN UI", flush=True)

      gate = "G10"
      if native:
        systems = [entry for entry in json.loads(blob(repo, upstream, MANIFEST)) if entry["name"] == "system"]
        if len(systems) != 1:
          raise ValueError("upstream manifest must have exactly one system entry")
        system_hash = systems[0]["hash_raw"]
      else:
        system_hash = pin["derived_from"]["system_hash_raw"]
      print(check_g10(repo, env, resolved, launcher_patch, apn, load(), system_hash), flush=True)

    gate = "G6"
    if native:
      print("G6: SKIP: native mode has no WPA3 boot tag/hash", flush=True)
    elif not published:
      print("G6: SKIP: no published commit", flush=True)
    else:
      published = resolve_commit(repo, published)
      _, old_tag, old_hash, _ = launch_values(blob(repo, published, "launch_env.sh"))
      if not old_tag:
        print("G6: SKIP: published build has no WPA3 boot tag", flush=True)
      else:
        tag, digest = pin["tag"], pin["boot"]["hash_raw"]
        if (old_tag == tag) != (old_hash == digest):
          raise ValueError(f"published {published} tag/hash {old_tag!r}/{old_hash} conflicts with AGNOS {version} {tag!r}/{digest}")
        print("G6: OK: published and resolved WPA3 tag/hash identities are consistent", flush=True)

    gate = "G7"
    if "wpa_supplicant" not in pin:
      print("G7: SKIP: pin has no wpa_supplicant", flush=True)
    else:
      check_supplicant(pin)
      print("G7: OK: pinned wpa_supplicant SHA-256, aarch64 ELF and copyright verified", flush=True)

    gate = "G8"
    state = load()
    mode = os.environ.get('WPA3_FOLLOW_MODE', 'off') if follow_mode is None else follow_mode
    manifest = json.loads(blob(repo, upstream, MANIFEST))
    systems = [entry for entry in manifest if entry['name'] == 'system']
    if len(systems) != 1:
      raise ValueError('upstream manifest must have exactly one system entry')
    check_g8(resolved, systems[0]['hash_raw'], state, mode, revoke)
  except Exception as error:
    print(f"{gate}: FAIL: {error_text(error)}", file=sys.stderr, flush=True)
    return 1
  return 0


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--repo", required=True, type=Path)
  parser.add_argument("--upstream", required=True)
  parser.add_argument("--pin-file", required=True, type=Path, help="resolved JSON from pins.py")
  parser.add_argument("--published", help="currently published fork commit, if the branch exists")
  parser.add_argument("--skip-download", action="store_true", help="skip G4 for offline tests; never use when publishing")
  parser.add_argument("--follow-mode", default=os.environ.get("WPA3_FOLLOW_MODE", "off"))
  parser.add_argument("--revoke", action="store_true", help="G8 is advisory for a withdrawal publish")
  parser.add_argument("--tether", choices=("apply", "off"), default="off", help="fork tethering NAT patch")
  parser.add_argument("--apn", choices=("auto", "off"), default="off", help="select the matching APN authentication patch")
  parser.add_argument("--apn-family", choices=("nightly", "release"), default="nightly", help="APN UI family for AGNOS >= 20")
  args = parser.parse_args()
  return run_gates(args.repo.resolve(), args.upstream, args.pin_file, args.skip_download, args.published, args.follow_mode, args.revoke, args.tether, args.apn, args.apn_family)


if __name__ == "__main__":
  sys.exit(main())
