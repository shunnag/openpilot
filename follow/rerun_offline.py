#!/usr/bin/env python3
"""Rerun the publish pipeline offline on one upstream commit, with a scratch follow state holding a given probe.

For each branch and follow mode this runs what scripts/publish_branch.sh runs, in its order: pins.py, then (when the
pin resolves) compose.py --inputs-only, gates.py --skip-download and compose.py, with the branch's --tether/--apn
flags from publish_branch.sh. Each run ends in one verdict line:
  => would publish        pins.py, gates.py and compose.py returned 0, and compose.py's WPA3-Inputs equal
                          compose.py --inputs-only's
  => HOLD (pins.py)       pins.py returned 1 (or another code but 0 and 3)
  => WAIT (follow state)  pins.py returned 3 ("PIN: FOLLOW:")
  => HOLD (gate)          gates.py returned non-zero (a gate FAIL)
  => HOLD (compose)       the gates passed but compose.py returned non-zero
  => HOLD (inputs)        compose.py passed, but --inputs-only failed or printed other inputs than compose.py

--pin FILE adds candidate manual pins ({"VERSION": {pin}}, e.g. scripts/fixtures/agnos-21-wpa3.9-fixture-boot.json) to the export's
agnos/pins.json before the runs, so a pin that is not committed can be checked against the whole pipeline. It refuses a
version that agnos/pins.json already has, and validates each pin with compose.validate_pin first.

Nothing outside --out is written, and nothing is pushed, posted or published:
  * the fork tree this script belongs to (tracked and untracked, not ignored files) is exported to OUT/tree, and the
    probe record is added to that export's agnos/auto/system_probe.json, which follow_state.load then validates;
  * OUT/repo.git borrows the objects of --repo (alternates) and takes the commits compose.py writes, so --repo is only
    read; GIT_NO_LAZY_FETCH=1 keeps a partial clone from fetching. A shallow --repo's shallow file is copied too, so a
    commit fetched with --depth 1 reads as a root there instead of a commit with missing parents;
  * --repo must hold the upstream commit with its blobs: a --depth 1 fetch is enough, a partial clone
    (--filter=blob:none) is not, since GIT_NO_LAZY_FETCH=1 keeps it from fetching them. Before writing anything the tool
    checks that it can read the upstream's agnos.json and wifi_manager.py from --repo, and exits with a message if not;
  * G4 is skipped (--skip-download). pins.py still downloads the stock and WPA3 boot images it compares (commadist and
    GitHub release assets, SHA-256 checked); they are kept in --boot-cache (default OUT/boot-cache) between runs.

Example (the AGNOS 21 hold, comma nightly 271fb794f with the system_probe.py v3 record of its system image d47194b1):
  python3 follow/rerun_offline.py --repo /path/to/repo.git \\
    --upstream 271fb794ffc04900da0abdc0d11729b0d0642394 --probe scripts/fixtures/agnos21-system-probe-v3-d47194b1.json \\
    --branch nightly --out /path/to/empty/scratch
With --pin follow/candidates/agnos-21-runit.json (the AGNOS 21 candidate, its WPA3 boot built but not released yet)
every mode ends in "=> would publish", though a real publish fails G4 until the release holds that boot; with --pin
scripts/fixtures/agnos-21-wpa3.9-fixture-boot.json (the same pin with a test-only boot) the verdicts are the same.

Exit status: 0 when every run was carried out, whatever its verdict (read the "=>" lines); non-zero, with a message,
only when the tool itself cannot run (bad arguments, a non-empty --out, an upstream commit --repo cannot read, a probe
of another system, an invalid or already pinned --pin).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from compose import MANIFEST, validate_pin  # noqa: E402
import follow_state  # noqa: E402

MODES = ("off", "dryrun", "state", "on")
# Upstream files every run reads; a repository without their blobs cannot rerun anything.
UPSTREAM_FILES = (MANIFEST, "openpilot/system/ui/lib/wifi_manager.py")
# scripts/publish_branch.sh: TETHER, APN and APN_FAMILY by branch.
BRANCH_FLAGS = {
  "nightly": ("apply", "auto", "nightly"),
  "nightly-chestnut": ("apply", "auto", "nightly"),
  "release-mici-staging": ("apply", "auto", "release"),
  "release-tizi-staging": ("apply", "auto", "release"),
}
# pins.py with fetch_boot behind a SHA-256-checked cache directory (argv: cache dir, then pins.py's arguments).
PINS_WITH_CACHE = """
import hashlib, sys
from pathlib import Path
cache = Path(sys.argv[1])
sys.argv = ["pins.py", *sys.argv[2:]]
sys.path.insert(0, "scripts")
import pins
fetch = pins.fetch_boot
def cached(url, digest, size=None):
  path = cache / f"{digest}.img"
  if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
    return path.read_bytes()
  data = fetch(url, digest, size)
  path.write_bytes(data)
  return data
pins.fetch_boot = cached
sys.exit(pins.main())
"""


def run(command, cwd, env, log):
  result = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True)
  log.write_text(result.stdout + result.stderr)
  return result


def verdict(pins, inputs=None, gates=None, composed=None):
  """What publish_branch.sh would do with these results. It runs pins.py, then gates.py, then compose.py under
  set -e: "would publish" needs all three to pass and compose.py's WPA3-Inputs to equal --inputs-only's (the value
  the nightly records before it composes); otherwise the step that stops it."""
  if pins.returncode != 0:
    return "WAIT (follow state)" if pins.returncode == 3 else "HOLD (pins.py)"
  if gates.returncode != 0:
    return "HOLD (gate)"
  if composed is None or composed.returncode != 0:
    return "HOLD (compose)"
  printed = composed.stdout.split()  # "<commit>\n<inputs>"
  if inputs.returncode != 0 or len(printed) != 2 or printed[1] != inputs.stdout.strip():
    return "HOLD (inputs)"
  return "would publish"


def rerun(branch, mode, work, tree, env, common, cache, run=run):
  """One branch and follow mode: the output lines and the verdict."""
  tether, apn, family = BRANCH_FLAGS[branch]
  flags = ["--tether", tether, "--apn", apn, "--apn-family", family]
  pin_file = work / "pin.json"
  pins = run([sys.executable, "-c", PINS_WITH_CACHE, str(cache), *common, "--out", str(pin_file), "--follow-mode", mode,
              "--branch", branch], tree, env, work / "pins.log")
  lines = [f"{branch} {mode}: pins.py rc={pins.returncode}", *("  " + line for line in (pins.stdout + pins.stderr).splitlines())]
  if pins.returncode != 0:
    return lines, verdict(pins)
  resolved = ["--pin-file", str(pin_file), *flags]
  inputs = run([sys.executable, "scripts/compose.py", *common, *resolved, "--inputs-only"], tree, env, work / "inputs.log")
  gates = run([sys.executable, "scripts/gates.py", *common, *resolved, "--skip-download", "--follow-mode", mode], tree, env,
              work / "gates.log")
  lines += [f"  compose.py --inputs-only rc={inputs.returncode}: {inputs.stdout.strip()}", f"  gates.py rc={gates.returncode}",
            *("    " + line for line in (gates.stdout + gates.stderr).splitlines())]
  composed = None
  if gates.returncode == 0:
    composed = run([sys.executable, "scripts/compose.py", *common, *resolved], tree, env, work / "compose.log")
    lines += [f"  compose.py rc={composed.returncode}: {' '.join(composed.stdout.split())}",
              *("    " + line for line in composed.stderr.splitlines())]
  return lines, verdict(pins, inputs, gates, composed)


def scratch_repository(repo, objects, scratch_repo, env):
  """A bare repository over --repo's objects (alternates), with --repo's shallow file when it has one: without it, a
  commit at a shallow boundary has parents that are not there."""
  subprocess.run(["git", "init", "-q", "--bare", str(scratch_repo)], check=True, env=env)
  (scratch_repo / "objects/info/alternates").write_text(f"{objects}\n")
  shallow = Path(subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-path", "shallow"],
                                check=True, text=True, capture_output=True).stdout.strip())
  if shallow.is_file():
    (scratch_repo / "shallow").write_bytes(shallow.read_bytes())


def unreadable_upstream(repo, upstream, env):
  """None when --repo can read every file of UPSTREAM_FILES at upstream (without fetching: env has GIT_NO_LAZY_FETCH=1),
  else the message to exit with."""
  for path in UPSTREAM_FILES:
    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{upstream}:{path}"], env=env, capture_output=True).returncode:
      return (f"--repo {repo} cannot read {upstream}:{path} (the commit is missing, or the repository lacks its blobs, as a "
              "partial clone does): fetch the upstream commit with --depth 1 into a repository that has its blobs, "
              f"e.g. git -C <repo> fetch --depth 1 <openpilot remote> {upstream}")
  return None


def main():
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  parser.add_argument("--repo", required=True, type=Path, help="git directory that holds the upstream commit (read only)")
  parser.add_argument("--upstream", required=True, help="upstream openpilot commit")
  parser.add_argument("--probe", required=True, type=Path, help="system_probe.py JSON output (hash, hash_raw and the record)")
  parser.add_argument("--out", required=True, type=Path, help="new or empty scratch directory")
  parser.add_argument("--branch", action="append", choices=sorted(BRANCH_FLAGS), help="default: nightly")
  parser.add_argument("--mode", action="append", choices=MODES, help="follow mode; default: all four")
  parser.add_argument("--boot-cache", type=Path, help="default: OUT/boot-cache")
  parser.add_argument("--pin", type=Path, help="candidate manual pins to add to the export's agnos/pins.json")
  args = parser.parse_args()
  out = args.out.resolve()
  if out.exists() and any(out.iterdir()):
    parser.error(f"{out} is not empty")
  repo = args.repo.resolve()
  objects = Path(subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-path", "objects"],
                                check=True, text=True, capture_output=True).stdout.strip())
  cache = (args.boot_cache or out / "boot-cache").resolve()
  tree, scratch_repo = out / "tree", out / "repo.git"
  env = {key: value for key, value in os.environ.items() if key != "WPA3_FOLLOW_MODE"}
  env.update(GIT_LFS_SKIP_SMUDGE="1", GIT_LFS_SKIP_PUSH="1", GIT_NO_LAZY_FETCH="1", GIT_CONFIG_NOSYSTEM="1",
             GIT_CONFIG_GLOBAL=os.devnull, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", LC_ALL="C")
  problem = unreadable_upstream(repo, args.upstream, env)
  if problem:
    sys.exit(problem)
  for path in (tree, cache):
    path.mkdir(parents=True, exist_ok=True)

  # The fork tree, as checked out (uncommitted work included), and a scratch repository over --repo's objects.
  files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-co", "--exclude-standard", "-z"], check=True,
                         capture_output=True).stdout.decode().split("\0")
  for name in filter(None, files):
    source = ROOT / name
    if source.is_file():
      target = tree / name
      target.parent.mkdir(parents=True, exist_ok=True)
      target.write_bytes(source.read_bytes())
      target.chmod(source.stat().st_mode & 0o777)
  scratch_repository(repo, objects, scratch_repo, env)

  # The probe goes into the scratch state under the system hash it was taken of, which must be the upstream's.
  probe = json.loads(args.probe.read_text())
  system_hash = probe["hash_raw"]
  manifest = json.loads(subprocess.run(["git", "--git-dir", str(scratch_repo), "show",
                                        f"{args.upstream}:{MANIFEST}"],
                                       check=True, capture_output=True, env=env).stdout)
  upstream_system = [entry["hash_raw"] for entry in manifest if entry["name"] == "system"]
  if upstream_system != [system_hash]:
    sys.exit(f"probe is of system {system_hash}, upstream {args.upstream[:9]} names {upstream_system}")
  if args.pin is not None:
    candidates = json.loads(args.pin.read_text())
    pins_file = tree / "agnos/pins.json"
    manual = json.loads(pins_file.read_text())
    if not isinstance(candidates, dict) or not candidates:
      sys.exit(f"{args.pin}: expected an object of version -> pin")
    for version, pin in candidates.items():
      if version in manual:
        sys.exit(f"{args.pin}: AGNOS {version} is already pinned in agnos/pins.json")
      validate_pin(version, pin)
      manual[version] = pin
      print(f"candidate pin {version} ({pin.get('init', 'systemd')}, {pin['release_tag']}) from {args.pin} in {pins_file}")
    pins_file.write_text(json.dumps(manual, indent=2) + "\n")
  state_file = tree / "agnos/auto/system_probe.json"
  records = json.loads(state_file.read_text())
  records[system_hash] = {key: value for key, value in probe.items() if key not in ("hash", "hash_raw")}
  state_file.write_text(json.dumps(records, sort_keys=True, indent=2, allow_nan=False) + "\n")
  follow_state.load(tree)
  print(f"probe {system_hash[:12]} ({probe.get('probed_by')}, init {probe.get('init')}) in {state_file}")
  print(f"gate_version {follow_state.gate_version(tree)}")

  common = ["--repo", str(scratch_repo), "--upstream", args.upstream]
  for branch in args.branch or ["nightly"]:
    for mode in args.mode or MODES:
      work = out / f"{branch}-{mode}"
      work.mkdir()
      lines, verdict = rerun(branch, mode, work, tree, env, common, cache)
      print("\n".join(lines) + f"\n  => {verdict}")
  return 0  # whatever the verdicts: see "Exit status" above


if __name__ == "__main__":
  sys.exit(main())
