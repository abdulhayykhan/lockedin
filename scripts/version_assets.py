#!/usr/bin/env python3
"""Bump the shared ?v= cache-busting version on frontend JS and CSS URLs.

Every JavaScript and CSS URL in the frontend HTML pages and in ES module
imports carries the same ?v=<version> query string, so the CDN and browsers
may cache those assets immutably and a version bump is a new URL. Run this
after changing any frontend JS or CSS, before committing:

    python3 scripts/version_assets.py 20261218-1

Use --check to verify that exactly one shared version is present without
changing anything (exit code 1 when versions are mixed or missing).
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# Only versioned asset URLs: a .js or .css path followed by ?v=<version>.
# Other query strings (API calls, page parameters) are never touched.
ASSET_VERSION_RE = re.compile(r"(\.(?:js|css))\?v=([A-Za-z0-9][A-Za-z0-9._-]*)")


def frontend_files(root: Path) -> list[Path]:
    """HTML pages and JS modules under frontend/, in stable order."""
    frontend = root / "frontend"
    files = sorted(frontend.glob("*.html")) + sorted(frontend.rglob("*.js"))
    return [path for path in files if path.is_file()]


def collect_versions(root: Path) -> Counter:
    """Count every ?v= asset version currently present in the frontend."""
    counts: Counter = Counter()
    for path in frontend_files(root):
        text = path.read_text(encoding="utf-8")
        counts.update(match.group(2) for match in ASSET_VERSION_RE.finditer(text))
    return counts


def bump(root: Path, version: str) -> tuple[int, int]:
    """Set every asset ?v= to ``version``. Returns (files changed, URLs)."""
    if not VERSION_RE.match(version):
        raise ValueError(
            f"Invalid version {version!r}: use letters, digits, dot, dash, underscore."
        )
    changed_files = 0
    replacements = 0
    for path in frontend_files(root):
        text = path.read_text(encoding="utf-8")
        new_text, count = ASSET_VERSION_RE.subn(rf"\g<1>?v={version}", text)
        if count and new_text != text:
            path.write_text(new_text, encoding="utf-8")
            changed_files += 1
            replacements += count
    return changed_files, replacements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", nargs="?", help="new shared version, e.g. 20261218-1")
    parser.add_argument(
        "--check",
        action="store_true",
        help="only verify one shared version is present; change nothing",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="repository root (default: parent of scripts/)",
    )
    args = parser.parse_args(argv)

    if args.check:
        counts = collect_versions(args.root)
        for version, count in sorted(counts.items()):
            print(f"{version}: {count} asset URLs")
        if len(counts) == 1:
            print("One shared asset version. OK.")
            return 0
        print("Asset versions are mixed or missing; run a bump.", file=sys.stderr)
        return 1

    if not args.version:
        parser.error("give a version to bump to, or use --check")
    try:
        changed_files, replacements = bump(args.root, args.version)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(
        f"Set ?v={args.version} on {replacements} asset URLs "
        f"in {changed_files} files."
    )
    counts = collect_versions(args.root)
    if set(counts) != {args.version}:
        print(f"Unexpected versions remain: {dict(counts)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
