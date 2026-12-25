"""Run the ACT4 framework with the assembler of this project's compiler package.

`act` refuses every GCC older than 15, the only release that its authors test. This project uses
the GCC of the Ubuntu packages (14.2). The selected tests are assembly files, so of the compiler
package only the assembler and the linker matter. This script lowers that one limit. Every other
check of the framework still applies, including the version of Sail and whether the assembler knows
the extensions of a test.

  build ARGUMENTS          run `act` with these arguments
  selection GENERATED WORK SUITE ...
                           for each test file that testgen wrote for the suites, print
                           "built SUITE TEST" or "not-built SUITE TEST MISSING", where MISSING are
                           the extensions that the configuration does not have

Usage (in the environment of act4_offline, see scripts/build_act4_tests.sh):
    $ACT4_VENV/bin/python scripts/act4_framework.py build CONFIG [act options]
"""

import ast
import re
import sys
from pathlib import Path

import act.config

MIN_GCC = 14
# The folders of testgen's output with tests for RV32I and for the privileged architecture.
FOLDERS = ("rv32i", "priv")


def missing(source: str, implemented: set[str]) -> str:
    """The extensions that a test needs and the core does not have. "A|B" means A or B."""
    header = re.search(r"^# REQUIRED_EXTENSIONS: (.*)$", source, re.MULTILINE)
    needs = [n if isinstance(n, list) else [n] for n in ast.literal_eval(header[1])]
    return " ".join("|".join(n) for n in needs if not implemented & set(n))


def selection(generated: Path, work: Path, suites: list[str]) -> None:
    built = {elf.stem for elf in (work / "elfs").rglob("*.elf")}
    implemented = set((work / "env" / "extensions.txt").read_text().split())
    for suite in suites:
        files = [f for folder in FOLDERS for f in (generated / folder / suite).glob("*.S")]
        if not files:
            sys.exit(f"act4_framework: testgen wrote no test for {suite}")
        for file in sorted(files):
            if file.stem in built:
                print("built", suite, file.stem)
            else:
                reason = missing(file.read_text(), implemented) or "(another-reason)"
                print("not-built", suite, file.stem, reason)


def main() -> None:
    command = sys.argv.pop(1)
    if command == "selection":
        generated, work, *suites = sys.argv[1:]
        selection(Path(generated), Path(work), suites)
        return
    act.config.REQUIRED_GCC_MAJOR_VERSION = MIN_GCC
    from act.act import act_app

    act_app()


if __name__ == "__main__":
    main()
