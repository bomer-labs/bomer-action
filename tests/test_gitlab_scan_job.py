#!/usr/bin/env python3
"""Tests for the scan job in examples/gitlab/depproof.gitlab-ci.yml.

The scan script is extracted from the template and run with `sh` against a stub `java` that plays the
Scanner: it writes (or does not write) depproof-summary.md and exits with a chosen gate code. What is tested
is only the wrapper's half: the findings reach the job log whatever the gate decided, a missing summary is
reported as an incomplete scan rather than silence, and the gate's exit code comes back unchanged.

Run: python3 tests/test_gitlab_scan_job.py   (needs PyYAML, as the CI step that parses the template does)
"""
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "examples" / "gitlab" / "depproof.gitlab-ci.yml"
SUMMARY = "## depproof — ❌ Failed\n\n**Vulnerabilities** — **1** critical\n"

passed = failed = 0


def check(name, condition, why):
    global passed, failed
    if condition:
        print(f"  ok   {name}")
        passed += 1
    else:
        print(f"  FAIL {name} — {why}")
        failed += 1


def run(gate: int, write_summary: bool):
    spec = yaml.safe_load(TEMPLATE.read_text())
    script = spec[".depproof"]["script"][0]
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as bin_dir:
        java = Path(bin_dir) / "java"
        body = f"printf '%s' '{SUMMARY}' > depproof-summary.md\n" if write_summary else ""
        java.write_text(f"#!/bin/sh\n{body}exit {gate}\n")
        java.chmod(java.stat().st_mode | stat.S_IEXEC)
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", **spec[".depproof"]["variables"]}
        env.pop("DEPPROOF_REPORT_TO", None)
        p = subprocess.run(["sh", "-c", script], cwd=work, env=env, capture_output=True, text=True, timeout=30)
        return p.returncode, p.stdout


def main():
    spec = yaml.safe_load(TEMPLATE.read_text())
    image = spec[".depproof"]["image"]
    check("the image's entrypoint is emptied", isinstance(image, dict) and image.get("entrypoint") == [""],
          f"GitLab's Docker executor would hand `sh -c` to the scanner as files to scan: {image!r}")

    rc, out = run(1, True)
    check("a failed gate still prints the findings", "1** critical" in out, out)
    check("a failed gate keeps its exit code", rc == 1, f"exit {rc}")
    check("the findings sit in a named log section",
          "section_start:" in out and ":depproof_summary" in out and "section_end:" in out, out)

    rc, out = run(0, True)
    check("a clean gate prints the summary and exits 0", rc == 0 and "depproof —" in out, f"exit {rc}: {out}")

    rc, out = run(2, False)
    check("no summary is reported as an incomplete scan", "not a clean result" in out, out)
    check("a scan error keeps its exit code", rc == 2, f"exit {rc}")

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
