#!/usr/bin/env python3
"""Resolve a pinned, equivalent-kernel derived, or native-SAE AGNOS nightly."""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from boot_download import check_boot_url, fetch_boot
from compose import AGNOS_PY, AGNOS_PY_REVIEWED, MANIFEST, ROOT, agnos_py_blobs, blob, boot_placeholder, check_other_partitions, error_text, launch_values, pin_description, pin_init, resolve_commit, validate_pin
from follow_state import FollowNeeded, check_activation_probe, check_modem_probe, check_networkd_probe, follow_exit, load, merged_pins, mode_value, resolve_supplicant, validate
from kernel_equiv import equivalent, has_rsnxe, native_sae


def version_key(version):
  if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
    raise ValueError(f"invalid numeric AGNOS base version {version!r}")
  return tuple(map(int, version.split(".")))


def partition(manifest, name):
  entries = [entry for entry in manifest if entry["name"] == name]
  if len(entries) != 1:
    raise ValueError(f"upstream manifest must have exactly one {name} entry")
  return entries[0]


def download(fetch, label, url, hash_raw, size):
  try:
    return fetch(url, hash_raw, size)
  except Exception as error:
    raise ValueError(f"{label} boot download failed: {error_text(error)}") from error


def git_blob_id(data):
  return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def resolve(reader, pins, fetch, *, state=None, mode="off", branch=None, now=None, warn=None):
  """Resolve using only reader(path) -> bytes and the injected boot fetcher."""
  mode_value(mode)
  state = deepcopy(load() if state is None else state)
  state['manual'] = deepcopy(pins)
  validate(state)  # Validate even ignored automatic state, before any download.
  pins = merged_pins(pins, state['pins'], mode, branch, state['policy']['allowed_branches'], now,
                     repository=state['policy']['repository'])

  def finish(resolved, system_hash):
    pin = resolved if resolved['mode'] == 'native' else resolved['pin']
    advisory = mode in ('off', 'dryrun') or pin.get('withdrawn') is not None
    try:
      checked = resolve_supplicant(resolved, system_hash, state, mode)
    except ValueError as error:
      if not advisory:
        raise
      if warn:
        warn(f"G8: WARN: {error_text(error)}")
    else:
      if not advisory:
        return checked
      if warn:
        warn("G8: WARN: advisory only; probed supplicant matches")
    return resolved

  version = launch_values(reader("launch_env.sh"))[0]
  if version in pins:
    if boot_placeholder(pins[version]):
      raise ValueError(f"pin {version}: the WPA3 boot is a placeholder (not built yet); fill in the released boot first")
    pinned_system = pins[version]["derived_from"]["system_hash_raw"]
    try:
      return finish({"mode": "pinned", "version": version, "pin": pins[version]}, pinned_system)
    except FollowNeeded as needed:
      # A probe of the pin's own system is what state/on wait for. When upstream ships another system under the same
      # version (an AGNOS rebuilt before release), that probe never comes: hold, and say that a new pin is needed.
      upstream_system = partition(json.loads(reader(MANIFEST)), "system")["hash_raw"]
      if needed.kind != "probe" or upstream_system == pinned_system:
        raise
      raise ValueError(f"pin {version} is for system {pinned_system}, but upstream AGNOS {version} ships system "
                       f"{upstream_system}: a manual pin for that system is needed (a probe of the pinned one would not "
                       "help)") from needed

  manifest = json.loads(reader(MANIFEST))
  boot = partition(manifest, "boot")
  # The manifest is upstream data: name only comma's own boot image before any request.
  try:
    check_boot_url(boot["url"], stock=True)
  except ValueError as error:
    raise ValueError(f"upstream AGNOS {version} {error}") from error
  stock = download(fetch, f"upstream AGNOS {version}", boot["url"], boot["hash_raw"], boot["size"])
  # A revoke must not wait on an unrelated newer base's expired stock URL.
  # Within each group keep the existing numeric descending preference.
  bases = sorted(pins, key=lambda version: (pins[version].get('withdrawn') is not None, version_key(version)), reverse=True)
  sae, counts = native_sae(stock)
  if sae == "all":
    if not has_rsnxe(stock):
      raise ValueError("stock kernel has SAE but no RSNXE (H2E); add a pin")
    resolved = {"mode": "native", "version": version}
    if bases:
      resolved["base"] = bases[0]
      if mode in ("off", "dryrun") and "wpa_supplicant" in pins[bases[0]]:
        resolved["wpa_supplicant"] = deepcopy(pins[bases[0]]["wpa_supplicant"])
    return finish(resolved, partition(manifest, "system")["hash_raw"])
  if sae == "partial":
    raise ValueError(f"partial SAE markers in AGNOS {version}: {counts}")

  reasons = []
  for base in bases:
    pin = pins[base]
    origin = pin["derived_from"]
    base_stock = download(fetch, f"base AGNOS {base}", origin["boot_url"], origin["boot_hash_raw"], None)
    same, why = equivalent(base_stock, stock)
    if not same:
      reasons.append(f"{base}: {'; '.join(why)}")
      continue
    # As on the pinned path: a base whose WPA3 boot is not built yet cannot lend it to a derived pin.
    if boot_placeholder(pin):
      raise ValueError(f"base pin {base}: the WPA3 boot is a placeholder (not built yet)")
    # Partition drift on this base needs review even if an older kernel also matches.
    if "other_partitions" not in origin:
      raise ValueError(f"base AGNOS {base} has no reviewed derived_from.other_partitions")
    check_other_partitions(manifest, origin["other_partitions"])
    agnos_py = git_blob_id(reader(AGNOS_PY))
    if agnos_py not in agnos_py_blobs(origin):
      raise ValueError(f"agnos.py changed since {base}: {agnos_py}")
    system_hash = partition(manifest, "system")["hash_raw"]
    # Every base, with or without a modem block: an image that runs another init system holds here, deliberately.
    check_activation_probe(base, pin, version, system_hash, state)
    if "stock_sha256" in pin.get("modem", {}):
      check_modem_probe(pin["modem"], system_hash, state, pin_init(pin), pin.get("service_frame_sha256"))
    if "networkd" in pin:
      check_networkd_probe(pin["networkd"], system_hash, state, pin.get("service_frame_sha256"))
    derived = deepcopy(pin)
    derived["derived_from"] = {
      "boot_hash_raw": boot["hash_raw"],
      "boot_url": boot["url"],
      "system_hash_raw": system_hash,
      "other_partitions": deepcopy(origin["other_partitions"]),
      "agnos_py_blob": agnos_py,
    }
    # The derived pin accepts the same reviewed agnos.py blobs as its base.
    reviewed = [oid for oid in agnos_py_blobs(origin) if oid != agnos_py]
    if reviewed:
      derived["derived_from"][AGNOS_PY_REVIEWED] = reviewed
    if mode in ("state", "on") and derived.get('withdrawn') is None:
      # An inherited override is not an explicit manual pin for this new system.
      derived.pop("wpa_supplicant", None)
    return finish({"mode": "derived", "version": version, "base": base, "pin": derived}, system_hash)
  raise FollowNeeded("kernel", boot["hash_raw"], f"kernel changed since {', '.join(bases) or '(no base pins)'}: "
                   f"{'; '.join(reasons) or 'no stock boot available for comparison'}")


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--repo", type=Path, help="local bare repository")
  parser.add_argument("--upstream")
  parser.add_argument("--out", type=Path)
  parser.add_argument("--validate-state", action="store_true")
  parser.add_argument("--state-root", type=Path, help="data root, only with --validate-state")
  parser.add_argument("--follow-mode", default=os.environ.get("WPA3_FOLLOW_MODE", "off"))
  parser.add_argument("--branch")
  parser.add_argument("--now", help="UTC timestamp for deterministic tests")
  args = parser.parse_args()
  follow_needed = None
  try:
    mode_value(args.follow_mode)
    if args.state_root is not None and not args.validate_state:
      raise ValueError("--state-root is only for --validate-state")
    state = load(args.state_root or ROOT)
    if args.validate_state:
      print("PIN: OK: state valid")
      return 0
    if args.repo is None or args.upstream is None or args.out is None:
      raise ValueError("--repo, --upstream and --out are required for resolution")
    upstream = resolve_commit(args.repo, args.upstream)
    try:
      resolved = resolve(lambda path: blob(args.repo, upstream, path), state['manual'], fetch_boot,
                         state=state, mode=args.follow_mode, branch=args.branch, now=args.now,
                         warn=lambda line: print(line, file=sys.stderr))
    except FollowNeeded as needed:
      follow_needed = needed
      rc = follow_exit(needed, args.follow_mode, state['policy'], state['status'])
      if rc == 3:
        print(f"PIN: FOLLOW: {needed.kind} {needed.key} {needed.detail}", file=sys.stderr)
        return 3
      raise ValueError(needed.detail) from needed
    args.out.write_text(json.dumps(resolved, sort_keys=True, indent=2) + "\n")
    print(f"PIN: OK: {pin_description(resolved)}")
  except Exception as error:
    print(f"PIN: FAIL: {error_text(error)}", file=sys.stderr)
    if follow_needed is not None and args.follow_mode in ('state', 'on'):
      print(f"PIN: KEY: {follow_needed.kind} {follow_needed.key} {follow_needed.detail}", file=sys.stderr)
    return 1
  return 0


if __name__ == "__main__":
  sys.exit(main())
