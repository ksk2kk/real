#!/usr/bin/env python3
"""Single-source version bumper for `real`. Atomically updates VERSION and all plugin manifests.

Usage: python3 scripts/bump_version.py <semver>
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
MANIFESTS = [
    "plugin.json",
    ".antigravity-plugin/plugin.json",
    ".claude-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
]


def bump(new_version: str, root: Path = ROOT) -> None:
    if not SEMVER_RE.match(new_version):
        raise ValueError(f"invalid semver: {new_version!r}")
    parsed = []
    for rel in MANIFESTS:
        path = root / rel
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{rel}: root must be a JSON object")
        data["version"] = new_version
        parsed.append((path, data))
    # Write only after every manifest loaded and parsed cleanly.
    (root / "VERSION").write_text(new_version + "\n", encoding="utf-8")
    for path, data in parsed:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print("Usage: python3 scripts/bump_version.py <major.minor.patch>")
        return 0 if args and args[0] in ("-h", "--help") else 2
    try:
        bump(args[0])
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Updated VERSION and {len(MANIFESTS)} manifests to {args[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
