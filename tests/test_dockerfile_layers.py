"""The image is laid out so a deploy ships only what changed (docs/decisions/2026-12.md).

Three things keep that true, and each one fails quietly otherwise:

* every tracked path is either copied into the image by exactly one COPY of the
  runtime stage or deliberately left out — a new top-level directory that
  nobody adds to the Dockerfile would ship as a 500 on the live site;
* the runtime stage has no RUN (the platform injects a different ARG list into
  each app's build; a RUN would take it into its cache key and into
  `docker history`) and the commit argument comes after the last COPY;
* the pinned base image (`scripts/base-image.ref`) was built from the very
  requirements.txt / apt list / Python pin this checkout carries, and the
  Dockerfile itself stays self-contained (no registry of ours in it) because
  the municipality builds salud.pinamar.gob.ar from the repository alone.
"""

import fnmatch
import hashlib
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Tracked at the root or below, and deliberately NOT in the image.
NOT_SHIPPED_DIRS = ("docs/", "tests/", ".claude/", ".github/", "stories/", ".storybook/", "charts/")
NOT_SHIPPED_FILES = {
    ".dockerignore", ".gitattributes", ".gitignore", ".gitlab-ci.yml", ".gitleaks.toml",
    ".gitleaksignore", ".local-ci.json", ".ui-text-density-allow", "AGENTS.md", "CLAUDE.md",
    "CODE_OF_CONDUCT.md", "CONTRIBUTING.md", "Dockerfile", "ROADMAP.md", "SECURITY.md",
    "docker-compose.release.yml", "docker-compose.yml", "install.sh", "package-lock.json",
    "playwright.config.mjs",
}
# In the image through the `base` stage, not a runtime COPY.
IN_BASE = {"requirements.txt"}


def _dockerfile() -> str:
    return (ROOT / "Dockerfile").read_text(encoding="utf-8")


def _runtime_lines() -> list[str]:
    text = _dockerfile()
    marker = "FROM ${BASE_IMAGE} AS runtime"
    assert marker in text, "the runtime stage must start FROM ${BASE_IMAGE}"
    body = text.split(marker, 1)[1]
    # Join continuation lines, drop comments and blanks.
    joined = re.sub(r"\\\n\s*", " ", body)
    return [ln.strip() for ln in joined.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def _copy_sources() -> list[str]:
    out = []
    for ln in _runtime_lines():
        if ln.startswith("COPY "):
            args = [a for a in ln.split()[1:] if not a.startswith("--")]
            out.extend(args[:-1])
    return out


def _tracked() -> list[str]:
    try:
        res = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        raise unittest.SkipTest("no git checkout")
    return [p for p in res.stdout.splitlines() if p]


def _covers(source: str, path: str) -> bool:
    if any(ch in source for ch in "*?["):
        # A Dockerfile glob never crosses a "/" with "*".
        return fnmatch.fnmatchcase(path, source) and path.count("/") == source.count("/")
    return path == source or path.startswith(source.rstrip("/") + "/")


class TestEveryTrackedPathHasOnePlace(unittest.TestCase):
    def test_each_path_is_copied_by_exactly_one_layer_or_left_out(self):
        sources = _copy_sources()
        self.assertTrue(sources, "no COPY found in the runtime stage")
        problems = []
        for path in _tracked():
            if path in IN_BASE or path in NOT_SHIPPED_FILES or path.startswith(NOT_SHIPPED_DIRS):
                if any(_covers(s, path) for s in sources):
                    problems.append(f"{path}: listed as not shipped, but a COPY takes it")
                continue
            hits = [s for s in sources if _covers(s, path)]
            if len(hits) != 1:
                problems.append(f"{path}: {len(hits)} COPY sources match ({hits})")
        self.assertEqual(problems, [], "\n".join(problems[:20]))

    def test_every_copy_source_exists(self):
        for source in _copy_sources():
            with self.subTest(source=source):
                if any(ch in source for ch in "*?["):
                    self.assertTrue(list(ROOT.glob(source)), source)
                else:
                    self.assertTrue((ROOT / source).exists(), source)

    def test_dockerignore_keeps_out_what_is_not_shipped(self):
        ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        for d in ("docs/", "tests/", ".claude/", ".github/", "stories/", ".storybook/"):
            self.assertIn(d, ignore)


class TestRuntimeStageShape(unittest.TestCase):
    def test_no_run_in_the_runtime_stage(self):
        runs = [ln for ln in _runtime_lines() if ln.startswith("RUN ")]
        self.assertEqual(runs, [])

    def test_the_commit_argument_comes_after_the_last_copy(self):
        lines = _runtime_lines()
        last_copy = max(i for i, ln in enumerate(lines) if ln.startswith("COPY "))
        arg = next(i for i, ln in enumerate(lines) if ln.startswith("ARG SOURCE_COMMIT"))
        self.assertGreater(arg, last_copy)

    def test_the_heaviest_media_layer_comes_before_the_code(self):
        sources = _copy_sources()
        self.assertLess(sources.index("static/humor"), sources.index("app"))
        self.assertLess(sources.index("packs"), sources.index("app"))

    def test_the_default_build_is_self_contained(self):
        text = _dockerfile()
        self.assertIn("ARG BASE_IMAGE=base\n", text)
        self.assertNotIn("brieflysites", text)
        self.assertIn("@sha256:", re.search(r"^ARG PYTHON_IMAGE=(.*)$", text, re.M).group(1))


class TestBasePinMatchesItsInputs(unittest.TestCase):
    def test_the_pinned_reference_was_built_from_these_inputs(self):
        ref = (ROOT / "scripts/base-image.ref").read_text(encoding="utf-8").strip()
        py_line = next(ln for ln in _dockerfile().splitlines() if ln.startswith("ARG PYTHON_IMAGE="))
        h = hashlib.sha256()
        h.update((ROOT / "requirements.txt").read_bytes())
        h.update((ROOT / "scripts/base-packages.txt").read_bytes())
        h.update((py_line + "\n").encode())
        want = h.hexdigest()[:12]
        m = re.fullmatch(r"[\w./:-]+/turnos-base:([0-9a-f]{12})@sha256:[0-9a-f]{64}", ref)
        self.assertIsNotNone(m, f"scripts/base-image.ref is not a pinned reference: {ref!r}")
        self.assertEqual(
            m.group(1), want,
            "requirements.txt, scripts/base-packages.txt or the Python pin changed: run "
            "scripts/build-base-image.sh, write its last line to scripts/base-image.ref and "
            "update the BASE_IMAGE variable of both Coolify apps (docs/architecture/deploy.md)")


if __name__ == "__main__":
    unittest.main()
