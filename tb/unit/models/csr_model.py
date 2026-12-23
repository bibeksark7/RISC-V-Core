"""Python model of the CSRs, traps and counters (spec sections 1.1, 4 and 5).

TABLE is the table of spec section 4. tb/unit/csr_file/test_csr_table.py
checks it against the committed probe of Spike's CSRs.
"""

from dataclasses import dataclass, field

M32, M64 = 0xFFFF_FFFF, 0xFFFF_FFFF_FFFF_FFFF

# address: (name, reset value, writable bits)
TABLE: dict[int, tuple[str, int, int]] = {
    0x300: ("mstatus", 0x0000_1800, 0x0000_0088),
    0x301: ("misa", 0x4000_1100, 0),
    0x304: ("mie", 0, 0x0000_0888),
    0x305: ("mtvec", 0, 0xFFFF_FFFD),
    0x310: ("mstatush", 0, 0),
    0x320: ("mcountinhibit", 0, 0),
    **{0x320 + n: (f"mhpmevent{n}", 0, 0) for n in range(3, 32)},
    0x340: ("mscratch", 0, M32),
    0x341: ("mepc", 0, 0xFFFF_FFFC),
    0x342: ("mcause", 0, M32),
    0x343: ("mtval", 0, M32),
    0x344: ("mip", 0, 0),
    0x7A0: ("tselect", 0, 0),
    0x7A1: ("tdata1", 0, 0),
    0x7A2: ("tdata2", 0, 0),
    0x7A3: ("tdata3", 0, 0),
    0x7A4: ("tinfo", 0, 0),
    0x7A8: ("mcontext", 0, 0x0000_003F),
    0xB00: ("mcycle", 0, M32),
    0xB02: ("minstret", 0, M32),
    **{0xB00 + n: (f"mhpmcounter{n}", 0, 0) for n in range(3, 32)},
    0xB80: ("mcycleh", 0, M32),
    0xB82: ("minstreth", 0, M32),
    **{0xB80 + n: (f"mhpmcounter{n}h", 0, 0) for n in range(3, 32)},
    0xF11: ("mvendorid", 0, 0),
    0xF12: ("marchid", 0, 0),
    0xF13: ("mimpid", 0, 0),
    0xF14: ("mhartid", 0, 0),
    0xF15: ("mconfigptr", 0, 0),
}

MSTATUS, MTVEC, MEPC, MCAUSE, MTVAL = 0x300, 0x305, 0x341, 0x342, 0x343
MIE_BIT, MPIE_BIT = 1 << 3, 1 << 7


def legal(addr: int, write: bool) -> bool:
    return addr in TABLE and not (write and addr >> 10 == 3)


@dataclass
class CsrModel:
    num_hpm: int = 6
    values: dict[int, int] = field(default_factory=lambda: {a: t[1] for a, t in TABLE.items()})

    def __post_init__(self) -> None:
        self.masks = {a: t[2] for a, t in TABLE.items()}
        for i in range(self.num_hpm):
            self.values[0x323 + i] = i + 1
            self.masks[0xB03 + i] = self.masks[0xB83 + i] = M32

    def counter(self, low: int) -> int:
        return self.values[low + 0x80] << 32 | self.values[low]

    def written_value(self, op: str, addr: int, operand: int) -> int:
        old = self.values[addr]
        return {"write": operand, "set": old | operand, "clear": old & ~operand & M32}[op]

    def step(self, access=None, trap=None, mret=False, retired=0, events=0) -> None:
        """One clock cycle. access is (op, addr, operand) for a CSR write and
        trap is (pc, cause, tval)."""
        written = access[1] if access else -1
        new = self.written_value(*access) if access else 0
        amounts = {0xB00: 1, 0xB02: retired}
        amounts |= {0xB03 + i: events >> i & 1 for i in range(self.num_hpm)}
        for low, amount in amounts.items():
            if written not in (low, low + 0x80):
                total = (self.counter(low) + amount) & M64
                self.values[low], self.values[low + 0x80] = total & M32, total >> 32
        if access:
            mask = self.masks[written]
            self.values[written] = self.values[written] & ~mask | new & mask
        status = self.values[MSTATUS]
        if trap:
            pc, cause, tval = trap
            self.values |= {MEPC: pc & ~3, MCAUSE: cause, MTVAL: tval}
            self.values[MSTATUS] = 0x1800 | (MPIE_BIT if status & MIE_BIT else 0)
        if mret:
            self.values[MSTATUS] = 0x1800 | MPIE_BIT | (MIE_BIT if status & MPIE_BIT else 0)
