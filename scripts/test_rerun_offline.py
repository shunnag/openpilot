#!/usr/bin/env python3
"""follow/rerun_offline.py: the verdict of each run follows publish_branch.sh (pins.py, gates.py, compose.py under set -e),
so a tree whose compose.py fails, or whose composed WPA3-Inputs differ from --inputs-only's, never reads "would publish"."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

import compose

spec = importlib.util.spec_from_file_location("rerun_offline", compose.ROOT / "follow/rerun_offline.py")
rerun_offline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rerun_offline)

COMMIT, INPUTS = "b" * 40, "8" * 64


def result(returncode=0, stdout="", stderr=""):
  return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


class TestScratchRepository(unittest.TestCase):
  def test_a_shallow_repository_keeps_its_boundary(self):
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    git = lambda *args: subprocess.run(["git", *args], check=True, capture_output=True, text=True, env=env).stdout.strip()
    with tempfile.TemporaryDirectory() as directory:
      root = Path(directory)
      git("init", "-q", str(root / "source"))
      for n in (1, 2):
        git("-C", str(root / "source"), "commit", "-q", "--allow-empty", "-m", str(n))
      head = git("-C", str(root / "source"), "rev-parse", "HEAD")
      git("clone", "-q", "--bare", "--depth", "1", f"file://{root / 'source'}", str(root / "shallow.git"))
      for repo, shallow in ((root / "shallow.git", True), (root / "source", False)):
        scratch = root / f"scratch-{shallow}.git"
        objects = Path(git("-C", str(repo), "rev-parse", "--path-format=absolute", "--git-path", "objects"))
        rerun_offline.scratch_repository(repo, objects, scratch, env)
        with self.subTest(shallow=shallow):
          self.assertEqual((scratch / "objects/info/alternates").read_text(), f"{objects}\n")
          self.assertEqual((scratch / "shallow").exists(), shallow)
          if shallow:
            self.assertEqual((scratch / "shallow").read_text(), f"{head}\n")
          # the commit reads as a root at the boundary, or with its parent from the full repository
          self.assertEqual(git("--git-dir", str(scratch), "rev-list", "--count", head), "1" if shallow else "2")


class TestUpstreamReadable(unittest.TestCase):
  """The upstream's agnos.json and wifi_manager.py must be readable from --repo before anything runs: a partial clone
  (blobs fetched on demand) cannot rerun with GIT_NO_LAZY_FETCH=1, and says how to fetch the commit instead."""

  def test_a_repository_without_the_blobs_is_refused_with_how_to_fetch(self):
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_LAZY_FETCH": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    git = lambda *args: subprocess.run(["git", *args], check=True, capture_output=True, text=True, env=env).stdout.strip()
    how = "fetch the upstream commit with --depth 1 into a repository that has its blobs"
    with tempfile.TemporaryDirectory() as directory:
      root = Path(directory)
      source = root / "source"
      git("init", "-q", str(source))
      git("-C", str(source), "config", "uploadpack.allowFilter", "true")
      for path in rerun_offline.UPSTREAM_FILES:
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        (source / path).write_text(f"{path}\n")
      git("-C", str(source), "add", ".")
      git("-C", str(source), "commit", "-q", "-m", "upstream")
      head = git("-C", str(source), "rev-parse", "HEAD")
      git("clone", "-q", "--bare", "--depth", "1", f"file://{source}", str(root / "full.git"))
      git("clone", "-q", "--bare", "--depth", "1", "--filter=blob:none", f"file://{source}", str(root / "partial.git"))
      self.assertIsNone(rerun_offline.unreadable_upstream(root / "full.git", head, env))
      for repo, commit, path in ((root / "partial.git", head, compose.MANIFEST), (root / "full.git", "e" * 40, compose.MANIFEST)):
        with self.subTest(repo=repo.name, commit=commit):
          message = rerun_offline.unreadable_upstream(repo, commit, env)
          self.assertIn(f"cannot read {commit}:{path} ", message)
          self.assertIn(how, message)
      # Only the manifest's blob there: wifi_manager.py's is checked too
      blob = git("--git-dir", str(source / ".git"), "rev-parse", f"HEAD:{compose.MANIFEST}")
      subprocess.run(["git", "--git-dir", str(root / "partial.git"), "unpack-objects", "-q"], check=True, env=env,
                     input=subprocess.run(["git", "-C", str(source), "pack-objects", "--stdout", "-q"], check=True, env=env,
                                          input=f"{blob}\n".encode(), capture_output=True).stdout)
      message = rerun_offline.unreadable_upstream(root / "partial.git", head, env)
      self.assertIn(f"cannot read {head}:openpilot/system/ui/lib/wifi_manager.py ", message)
      # The command line exits non-zero with that message and writes nothing
      out = root / "out"
      result = subprocess.run([sys.executable, str(compose.ROOT / "follow/rerun_offline.py"), "--repo", str(root / "partial.git"),
                               "--upstream", head, "--probe", str(root / "unused.json"), "--out", str(out)],
                              env=env, capture_output=True, text=True)
      self.assertNotEqual(result.returncode, 0)
      self.assertIn(how, result.stderr)
      self.assertFalse(out.exists())


class TestVerdict(unittest.TestCase):
  def run_one(self, **results):
    """rerun() with the four steps answered from results (pins, inputs, gates, compose); the verdict, lines and steps run."""
    steps = []

    def run(command, cwd, env, log):
      step = ("pins" if command[1] == "-c" else "inputs" if "--inputs-only" in command else
              "gates" if command[1] == "scripts/gates.py" else "compose")
      steps.append(step)
      log.write_text("")
      return results[step]

    with tempfile.TemporaryDirectory() as directory:
      lines, verdict = rerun_offline.rerun("nightly", "on", Path(directory), Path(directory), {}, ["--repo", "r"],
                                           Path(directory), run=run)
    return verdict, lines, steps

  def passing(self):
    return {"pins": result(0, "PIN: OK: pinned 21\n"), "inputs": result(0, INPUTS + "\n"), "gates": result(0, "G10: OK: x\n"),
            "compose": result(0, f"{COMMIT}\n{INPUTS}\n")}

  def test_would_publish_only_when_every_step_passes(self):
    verdict, lines, steps = self.run_one(**self.passing())
    self.assertEqual((verdict, steps), ("would publish", ["pins", "inputs", "gates", "compose"]))
    self.assertIn(f"  compose.py rc=0: {COMMIT} {INPUTS}", lines)

  def test_compose_forced_to_fail_holds(self):
    results = {**self.passing(), "compose": result(1, "", "compose: FAIL: check_runit_bundle: forced\n")}
    verdict, lines, steps = self.run_one(**results)
    self.assertEqual((verdict, steps), ("HOLD (compose)", ["pins", "inputs", "gates", "compose"]))
    self.assertIn("  compose.py rc=1: ", lines)
    self.assertIn("    compose: FAIL: check_runit_bundle: forced", lines)
    # A composer that exits 0 but prints no inputs is not a published tree either.
    verdict, _, _ = self.run_one(**{**self.passing(), "compose": result(0, COMMIT + "\n")})
    self.assertEqual(verdict, "HOLD (inputs)")

  def test_inputs_must_equal_the_composed_inputs(self):
    for inputs in (result(0, "9" * 64 + "\n"), result(1, "", "compose: FAIL: x\n"), result(0, "")):
      with self.subTest(inputs=inputs):
        verdict, _, _ = self.run_one(**{**self.passing(), "inputs": inputs})
        self.assertEqual(verdict, "HOLD (inputs)")

  def test_earlier_steps_stop_it(self):
    verdict, _, steps = self.run_one(**{**self.passing(), "gates": result(1, "", "G10: FAIL: x\n")})
    self.assertEqual((verdict, steps), ("HOLD (gate)", ["pins", "inputs", "gates"]))
    for code, expected in ((1, "HOLD (pins.py)"), (3, "WAIT (follow state)"), (2, "HOLD (pins.py)")):
      with self.subTest(pins=code):
        verdict, _, steps = self.run_one(pins=result(code, "PIN: FAIL: x\n"))
        self.assertEqual((verdict, steps), (expected, ["pins"]))

  def test_help_names_every_verdict_and_the_exit_status(self):
    for text in ("=> would publish", "=> HOLD (pins.py)", "=> WAIT (follow state)", "=> HOLD (gate)", "=> HOLD (compose)",
                 "=> HOLD (inputs)", "Exit status: 0 when every run was carried out, whatever its verdict"):
      with self.subTest(text=text):
        self.assertIn(text, rerun_offline.__doc__)


if __name__ == "__main__":
  unittest.main()
