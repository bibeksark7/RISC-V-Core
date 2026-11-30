"""Turn a uv.lock file into a pip constraints file with exact versions.

Every package that comes from a package index is written as `name==version`.
When the lock file resolves a package differently for different Python
versions, each entry carries its environment marker, so pip applies only the
one that matches the running interpreter. Packages built from the locked
project itself (editable or virtual sources) are skipped.

Usage: python uvlock_constraints.py path/to/uv.lock > constraints.txt
"""

import sys
import tomllib


def constraints(lock: dict) -> list[str]:
    lines = []
    for pkg in lock.get("package", []):
        if "registry" not in pkg.get("source", {}):
            continue
        line = f"{pkg['name']}=={pkg['version']}"
        markers = pkg.get("resolution-markers")
        if markers:
            line += " ; " + " or ".join(f"({m})" for m in markers)
        lines.append(line)
    return sorted(lines)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    with open(sys.argv[1], "rb") as f:
        lock = tomllib.load(f)
    print("\n".join(constraints(lock)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
