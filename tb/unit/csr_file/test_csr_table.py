"""Checks the CSR table of the Python model against the probe of Spike."""

import re

from csr_model import M32, TABLE
from unit_util import ROOT

# Differences between the core and Spike that spec section 4 lists.
ADVANCED = {0xB00, 0xB02}  # counted before the probe's first read
MTIP_FROM_CLINT = {0x344}
SPIKE_ID = {0xF12}
MISA = {0x301}  # Spike lets M be turned off


def test_table_matches_spike():
    text = (ROOT / "reports" / "spike_csr_map.txt").read_text()
    row = re.compile(r"^0x(\w{3})\s+(\S+)\s+(\w{8})\s+(\w{8})\s+(\w{8})\s+(ok|trap)", re.MULTILINE)
    spike = {
        int(a, 16): (name, int(first, 16), int(ones, 16) ^ int(zero, 16), write)
        for a, name, first, ones, zero, write in row.findall(text)
    }
    assert set(spike) == set(TABLE)
    different = set()
    for addr, (name, reset, mask) in TABLE.items():
        spike_name, first, writable, write = spike[addr]
        assert name == spike_name
        assert (write == "trap") == (addr >> 10 == 3), name
        if (reset, mask & M32) != (first, writable):
            different.add(addr)
    assert different == ADVANCED | MTIP_FROM_CLINT | SPIKE_ID | MISA
    print(f"  {len(spike)} CSRs compared with Spike; {len(different)} expected differences")
