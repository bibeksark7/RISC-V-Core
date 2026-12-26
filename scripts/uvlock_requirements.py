"""Turn a uv.lock file into a pip requirements file with a sha256 for every download.

Lists what the projects built from the locked sources need when they run on this Python,
directly or indirectly: for each package `name==version` and the sha256 of each of its
wheels in the lock file. Development tools and packages for other systems or other Python
versions are left out. With --require-hashes, pip installs nothing that is not listed.

A package without a wheel is an error. Building it from source would need more packages,
which the lock file does not have.

Usage: python uvlock_requirements.py path/to/uv.lock > requirements.txt
"""

import sys
import tomllib

# pip's own copy, so that a new environment needs nothing else to run this.
from pip._vendor.packaging.markers import Marker


def applies(marker: str | None) -> bool:
    return marker is None or Marker(marker).evaluate()


def requirements(lock: dict) -> list[str]:
    packages = {(p["name"], p["version"]): p for p in lock["package"]}
    versions: dict[str, list[str]] = {}
    for name, version in packages:
        versions.setdefault(name, []).append(version)
    waiting = [key for key, p in packages.items() if "editable" in p["source"]]
    if not waiting:
        sys.exit("uvlock_requirements: the lock file has no project of its own")
    seen = set(waiting)
    lines = []
    while waiting:
        package = packages[waiting.pop()]
        if "editable" not in package["source"]:
            name = f"{package['name']}=={package['version']}"
            wheels = package.get("wheels", [])
            if not wheels or not all(w["hash"].startswith("sha256:") for w in wheels):
                sys.exit(f"uvlock_requirements: no wheels with a sha256 for {name}")
            lines.append(" ".join([name, *(f"--hash={w['hash']}" for w in wheels)]))
        for needed in package.get("dependencies", []):
            if not applies(needed.get("marker")):
                continue
            # The lock file gives the version only where it has more than one.
            name = needed["name"]
            [version] = [needed["version"]] if "version" in needed else versions[name]
            if (name, version) not in seen:
                seen.add((name, version))
                waiting.append((name, version))
    return sorted(lines)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    with open(sys.argv[1], "rb") as f:
        lock = tomllib.load(f)
    print("\n".join(requirements(lock)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
