"""0ics: the Mac Studio release of the fork — ci/costruisci-mac.sh and .github/workflows/rilascio-mac-0ics.yml.

ci/costruisci-mac.sh <out> runs `make package` at SPLASH_0ICS_VERSIONE and writes the archive and its SHA256SUMS into
<out>, the file ubuntu-ai's stack.sh checks before it installs the engine. The workflow builds it from a tag on
mac-studio-0ics and publishes what SHA256SUMS lists; it is the branch's only workflow."""

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "ci/costruisci-mac.sh"
WORKFLOWS = ROOT / ".github/workflows"
WORKFLOW = WORKFLOWS / "rilascio-mac-0ics.yml"
VERSION = "1.7.7-mac-0ics.1"
ARCHIVE = f"splash-{VERSION}-arm64-macos26.tar.gz"

# A make that logs its arguments beside the tree and, for `package`, writes the archive the real one names after
# RELEASE_VERSION; FAKE_MAKE=fail fails, FAKE_MAKE=empty writes no archive.
FAKE_MAKE = """#!/bin/bash
echo "$*" >> "$FAKE_MAKE_LOG"
[ "${FAKE_MAKE:-}" = fail ] && exit 3
version=
for argument in "$@"; do
  case "$argument" in RELEASE_VERSION=*) version=${argument#RELEASE_VERSION=};; esac
done
mkdir -p dist
[ "${FAKE_MAKE:-}" = empty ] && exit 0
printf 'archive of %s\\n' "$version" > "dist/splash-$version-arm64-macos26.tar.gz"
"""


class CostruisciMacTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        # The script runs from a copy of its tree: the fake make writes dist/ there, never in the real tree.
        self.tree = self.base / "tree"
        (self.tree / "ci").mkdir(parents=True)
        shutil.copy(SCRIPT, self.tree / "ci/costruisci-mac.sh")
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        make = bin_dir / "make"
        make.write_text(FAKE_MAKE)
        make.chmod(0o755)
        self.log = self.base / "make.log"
        self.out = self.base / "uscita"
        self.environ = {
            key: value
            for key, value in os.environ.items()
            if key
            not in (
                "SPLASH_0ICS_VERSIONE",
                "FAKE_MAKE",
                "MAKEFLAGS",
                "MFLAGS",
                "MAKELEVEL",
            )
        }
        self.environ.update(
            PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            FAKE_MAKE_LOG=str(self.log),
        )

    def run_script(
        self, *arguments: str, **environ: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.tree / "ci/costruisci-mac.sh"), *arguments],
            cwd=self.base,
            env={**self.environ, **environ},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_the_archive_and_its_sha256sums_are_written_in_the_out_folder(self) -> None:
        done = self.run_script(str(self.out), SPLASH_0ICS_VERSIONE=VERSION)
        self.assertEqual(done.returncode, 0, done.stderr)
        archive = self.out / ARCHIVE
        self.assertTrue(archive.is_file())
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(
            (self.out / "SHA256SUMS").read_text(), f"{digest}  {ARCHIVE}\n"
        )

    def test_make_package_takes_the_version_of_splash_0ics_versione(self) -> None:
        done = self.run_script(str(self.out), SPLASH_0ICS_VERSIONE=VERSION)
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = [line.split() for line in self.log.read_text().splitlines()]
        self.assertIn(["package", f"RELEASE_VERSION={VERSION}"], calls)

    def test_without_splash_0ics_versione_it_exits_2_naming_it_and_calls_no_make(
        self,
    ) -> None:
        done = self.run_script(str(self.out))
        self.assertEqual(done.returncode, 2)
        self.assertIn("SPLASH_0ICS_VERSIONE", done.stderr)
        self.assertFalse(self.log.exists())

    def test_a_failed_make_or_no_archive_leaves_no_sha256sums(self) -> None:
        for mode in ("fail", "empty"):
            with self.subTest(make=mode):
                out = self.base / f"uscita-{mode}"
                done = self.run_script(
                    str(out), SPLASH_0ICS_VERSIONE=VERSION, FAKE_MAKE=mode
                )
                self.assertNotEqual(done.returncode, 0)
                self.assertFalse((out / "SHA256SUMS").exists())

    def test_without_an_argument_it_exits_2_with_the_usage(self) -> None:
        done = self.run_script(SPLASH_0ICS_VERSIONE=VERSION)
        self.assertEqual(done.returncode, 2)
        self.assertIn("usage", done.stderr)
        self.assertFalse(self.log.exists())


def top_level_block(text: str, key: str) -> str:
    """The lines of the workflow's top-level `key:` up to the next top-level key."""
    match = re.search(rf"^{key}:\n((?:[ #].*\n|\n)*)", text, re.MULTILINE)
    if match is None:
        raise AssertionError(f"the workflow has no top-level {key}")
    return match.group(1)


class RilascioWorkflowTests(unittest.TestCase):
    def test_the_branch_has_one_workflow_only_the_release(self) -> None:
        self.assertEqual(
            sorted(path.name for path in WORKFLOWS.iterdir()), ["rilascio-mac-0ics.yml"]
        )

    def test_it_starts_only_from_a_mac_0ics_tag_and_builds_on_macos_26(self) -> None:
        text = WORKFLOW.read_text()
        trigger = [
            line.strip()
            for line in top_level_block(text, "on").splitlines()
            if line.strip()
        ]
        self.assertEqual(trigger, ["push:", 'tags: ["v*-mac-0ics.*"]'])
        self.assertIn("runs-on: macos-26", text)

    def test_it_checks_the_tag_is_on_mac_studio_0ics(self) -> None:
        self.assertIn(
            'git merge-base --is-ancestor "$GITHUB_SHA" origin/mac-studio-0ics',
            WORKFLOW.read_text(),
        )

    def test_it_builds_with_the_script_at_the_tag_without_its_v(self) -> None:
        text = WORKFLOW.read_text()
        self.assertRegex(
            text,
            r'SPLASH_0ICS_VERSIONE="\$\{GITHUB_REF_NAME#v\}"[^\n]*\\?\n?\s*bash ci/costruisci-mac\.sh',
        )

    def test_the_release_publishes_what_sha256sums_lists_and_sha256sums(self) -> None:
        text = WORKFLOW.read_text()
        self.assertIn("gh release create", text)
        self.assertIn("$(awk '{print $2}' SHA256SUMS) SHA256SUMS", text)

    def test_every_action_is_pinned_to_a_full_sha(self) -> None:
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", WORKFLOW.read_text(), re.MULTILINE)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
