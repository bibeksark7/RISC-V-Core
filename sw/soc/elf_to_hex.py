"""Write the RAM contents of a program for the system on chip (docs/spec.md, section 2.1).

The output has one 32-bit word in hexadecimal per line for the whole RAM, 0 where the program has
nothing. Both the simulation and the FPGA build load this file.

Usage:
    python sw/soc/elf_to_hex.py OBJCOPY RAM_BYTES program.elf program.hex
"""

import subprocess
import sys
import tempfile
from pathlib import Path


def main() -> int:
    objcopy, size, elf, out = sys.argv[1], int(sys.argv[2], 0), sys.argv[3], Path(sys.argv[4])
    with tempfile.TemporaryDirectory() as folder:
        image = Path(folder) / "image.bin"
        # At load addresses, from the first one, which is the start of the RAM.
        subprocess.run([objcopy, "-O", "binary", elf, image], check=True)
        data = image.read_bytes()
    if len(data) > size:
        sys.exit(f"{elf}: {len(data)} bytes do not fit in {size}")
    data = data.ljust(size, b"\0")
    words = (int.from_bytes(data[i : i + 4], "little") for i in range(0, size, 4))
    out.write_text("".join(f"{word:08x}\n" for word in words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
