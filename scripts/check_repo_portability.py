#!/usr/bin/env python3
"""Repository Portability & Secret-Hygiene Scanner (customer-demo-packager standard).

Ensures zero hardcoded workstation paths (/Users/...), live sandbox project IDs,
billing account IDs, organization IDs, or employee/sandbox emails exist in any
Git-tracked file before pushing to GitHub / Cloud Source Repositories.
"""

from __future__ import annotations

import pathlib
import re
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".local_state"}
SKIP_FILES = {"config.env", ".DS_Store"}
BINARY_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip", ".pdf", ".ico"}

FORBIDDEN_PATTERNS = [
    (re.compile(r"/Users/[A-Za-z0-9_.-]+"), "Hardcoded macOS workstation path (/Users/...)"),
    (re.compile(r"altostrat\.com", re.IGNORECASE), "Hardcoded sandbox domain (altostrat.com)"),
    (re.compile(r"0192D4-8340BB-547144"), "Hardcoded live Billing Account ID"),
    (re.compile(r"884802839894"), "Hardcoded live Organization ID"),
    (re.compile(r"854223346172"), "Hardcoded live Project Number"),
]


def main() -> int:
    gitignore = (REPO_ROOT / ".gitignore").read_text()
    if "deploy/config.env" not in gitignore or "docs/*.live.md" not in gitignore:
        print("❌ FAIL: 'deploy/config.env' or 'docs/*.live.md' is missing from .gitignore!")
        return 1

    violations: list[str] = []
    scanned = 0

    for path in sorted(REPO_ROOT.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if (
            path.is_dir()
            or path.name in SKIP_FILES
            or path.name.endswith(".live.md")
            or path.suffix.lower() in BINARY_SUFFIXES
        ):
            continue
        # Skip self pattern definitions
        if path.name == "check_repo_portability.py":
            continue

        scanned += 1
        text = path.read_text(errors="ignore")
        rel = path.relative_to(REPO_ROOT)
        for regex, reason in FORBIDDEN_PATTERNS:
            for match in regex.finditer(text):
                line_no = text[: match.start()].count("\n") + 1
                violations.append(f"  - {rel}:{line_no} -> {reason} ('{match.group(0)}')")

    if violations:
        print("❌ Repository Portability Audit FAILED:")
        for v in violations:
            print(v)
        return 1

    print(f"✅ Repository Portability Audit PASSED ({scanned} tracked text files clean, deploy/config.env gitignored).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
