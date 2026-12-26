"""Generate a random RV32IM_Zicsr_Zifencei machine-mode program in assembly.

Written from the RISC-V manual (volume I for the instructions, volume II for traps
and CSRs) and from the platform in docs/spec.md: the RAM region (section 2), the CSR
addresses (section 4) and the exit through tohost (section 6). It predicts no
results: Spike runs in lockstep and decides what is right. It only makes sure that
the program ends and does not leave its own code:

  - the main loop and every inner loop count down in a register that nothing else
    writes, and inner loops do not nest;
  - every other backward jump or branch is taken once each time it is passed;
  - a trap handler continues behind the instruction that trapped or, after a jump to
    an address where nothing can be fetched, at the address in a reserved register;
  - while mtvec does not point to a handler, no instruction can trap;
  - stores go to the data area and to the first and last bytes of RAM, which hold no
    code that runs later without being written again.

A program is made of snippets, short sequences around one feature. A profile is a set
of weights for the kinds of snippets. The profile and the seed determine the program.
--without leaves out kinds of snippets, to show that coverage misses them.

Usage: python tb/random/generate.py PROFILE SEED [--without KIND ...] > program.S
"""

import argparse
import random
import sys
from collections.abc import Callable

RAM_BASE = 0x8000_0000
RAM_END = 0x8100_0000
TAIL_WORDS = 4  # the last words of RAM, for programs that run past its end
DATA_BYTES = 2048

ALU_RR = ("add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and")
ALU_RI = ("addi", "slti", "sltiu", "xori", "ori", "andi")
SHIFT_RI = ("slli", "srli", "srai")
MULDIV = ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")
BRANCHES = ("beq", "bne", "blt", "bge", "bltu", "bgeu")
LOADS = {"lb": 1, "lbu": 1, "lh": 2, "lhu": 2, "lw": 4}
STORES = {"sb": 1, "sh": 2, "sw": 4}
CSR_REG = ("csrrw", "csrrs", "csrrc")
CSR_IMM = ("csrrwi", "csrrsi", "csrrci")
CORNERS = (0, 0xFFFF_FFFF, 0x8000_0000, 0x7FFF_FFFF)

# Every CSR of the specification (section 4) that a program may write at any time. mtvec
# has a snippet of its own.
MTVEC = 0x305
CSRS_READ_ONLY = (0xF11, 0xF12, 0xF13, 0xF14, 0xF15)
CSRS = (
    (0x300, 0x301, 0x304, 0x310, 0x340, 0x341, 0x342, 0x343, 0x344)  # mstatus to mip
    + (0x320, *range(0x323, 0x340))  # mcountinhibit, mhpmevent3 to 31
    + (0x7A0, 0x7A1, 0x7A2, 0x7A3, 0x7A4, 0x7A8)  # triggers, mcontext
    + (0xB00, 0xB02, *range(0xB03, 0xB20))  # mcycle, minstret, mhpmcounter3 to 31
    + (0xB80, 0xB82, *range(0xB83, 0xBA0))  # their high halves
)
# 30% of the accesses go to these alone.
CSRS_COMMON = (0x300, 0x304, 0x340, 0x341, 0x342, 0x343, 0xB00, 0xB02, 0xB80, 0xB82)
CSRS_ALL = {MTVEC, *CSRS_READ_ONLY, *CSRS}
# Every CSR instruction with every CSR, and every one that writes with every read-only CSR,
# in a mixed order. A program goes through them from a place that depends on its seed.
# Independent choices would leave some of the 642 pairs out of a hundred programs.
CSR_PAIRS = [(op, address) for op in CSR_REG + CSR_IMM for address in CSRS]
CSR_TRAPS = [(op, address) for op in CSR_REG + CSR_IMM for address in CSRS_READ_ONLY]
random.Random("CSR pairs").shuffle(CSR_PAIRS)
random.Random("CSR traps").shuffle(CSR_TRAPS)

# Kinds that are a single instruction with no jump and no trap.
SIMPLE = ("alu", "alu_imm", "upper", "muldiv", "load", "store")

COMMON = {
    "alu": 10,
    "alu_imm": 8,
    "upper": 1,
    "load": 5,
    "store": 4,
    "muldiv": 1,
    "branch": 2,
    "loop": 1,
    "fence": 0.2,
}
PROFILES: dict[str, dict[str, float]] = {
    "hazard": COMMON
    | {"alu": 20, "alu_imm": 10, "load": 14, "store": 6, "muldiv": 3, "alu_corner": 5}
    | {"indexed": 4, "pointer": 3, "jump_register": 2, "call": 1, "csr": 0.5},
    "branch": COMMON
    | {"alu_imm": 10, "branch": 25, "back_branch": 8, "jump": 6, "back_jump": 3}
    | {"jump_register": 8, "call": 5, "misaligned_jump": 4, "loop": 2, "fence_i": 0.3},
    "memory": COMMON
    | {"load": 20, "store": 20, "indexed": 12, "pointer": 3, "boundary": 3, "fence": 1}
    | {"self_modify": 1, "fence_i": 0.5, "misaligned_access": 1, "outside_ram": 0.5},
    "trap": COMMON
    | {"illegal": 6, "misaligned_access": 6, "misaligned_jump": 3, "outside_ram": 5}
    | {"boundary": 4, "environment": 4, "jump_outside": 2, "run_off_end": 1.5}
    | {"csr_illegal": 2, "csr": 3, "return": 2, "change_handler": 1, "wait": 1, "muldiv": 3},
    "csr": COMMON
    | {"csr": 30, "csr_read_only": 4, "csr_illegal": 3, "csr_mtvec": 2, "return": 2}
    | {"change_handler": 1, "counter_carry": 2, "counter_read": 2, "wait": 0.5},
    "muldiv": COMMON
    | {"muldiv": 20, "muldiv_corner": 12, "alu": 12, "load": 6, "indexed": 1, "return": 0.2},
}
# Registers that the operands of one stretch of the program are chosen from, and how
# often an operand is one of the last three results.
POOL = {"hazard": (3, 6), "branch": (4, 12), "memory": (4, 16), "muldiv": (3, 8)}
POOL_DEFAULT = (6, 20)
RECENT = {"hazard": 0.6, "muldiv": 0.5}
RECENT_DEFAULT = 0.3
# The memory window that loads and stores use, in bytes: small ones alias often.
WINDOW = {"memory": (8, 16, 32, 64), "hazard": (32, 256)}
WINDOW_DEFAULT = (64, 1024, DATA_BYTES)

SNIPPETS = 900  # in the main loop
# About as many as a program of the profile "csr" has, so that the next seed goes on there.
CSR_PAIRS_PER_PROGRAM = 240
CSR_TRAPS_PER_PROGRAM = 24
# Passes of the main loop, for about 45,000 instructions in a program.
PASSES = {"hazard": 26, "branch": 12, "memory": 18, "trap": 7, "csr": 19, "muldiv": 24}
FUNCTIONS = 6
TEMPLATES = 64  # instructions that programs copy over their own code


def fields(opcode: int, funct3: int, rest: int) -> int:
    """An instruction word with random bits, but these two fields fixed."""
    return rest & ~0x707F | funct3 << 12 | opcode


class Generator:
    def __init__(self, profile: str, seed: int, without: tuple[str, ...] = ()):
        self.profile = profile
        self.rng = random.Random(f"{profile} {seed}")
        self.weights = {k: w for k, w in PROFILES[profile].items() if k not in without}
        self.lines: list[str] = []
        self.labels = 0
        self.in_loop = False
        self.next_pair = seed * CSR_PAIRS_PER_PROGRAM
        self.next_trap = seed * CSR_TRAPS_PER_PROGRAM
        # Reserved registers; each program chooses its own.
        self.link = self.rng.choice((1, 5))
        free = [r for r in range(1, 32) if r != self.link]
        self.rng.shuffle(free)
        self.base = free.pop()  # the middle of the data area
        self.outer, self.inner = free.pop(), free.pop()  # loop counters
        self.t0, self.t1 = free.pop(), free.pop()  # temporaries of a snippet
        self.h0, self.h1 = free.pop(), free.pop()  # temporaries of the handlers
        self.resume = free.pop()  # where a handler continues after a fetch fault
        self.free = free
        self.pool = free
        self.recent: list[int] = []
        self.window = DATA_BYTES
        self.new_stretch()

    # ------------------------------------------------------------- helpers

    def emit(self, text: str) -> None:
        self.lines.append(f"    {text}")

    def label(self) -> str:
        self.labels += 1
        return f".L{self.labels}"

    def place(self, label: str) -> None:
        self.lines.append(f"{label}:")

    def new_stretch(self) -> None:
        """Choose the registers and the memory window of the next snippets."""
        low, high = POOL.get(self.profile, POOL_DEFAULT)
        self.pool = self.rng.sample(self.free, self.rng.randint(low, high))
        self.window = self.rng.choice(WINDOW.get(self.profile, WINDOW_DEFAULT))
        self.window_start = 4 * self.rng.randrange((DATA_BYTES - self.window) // 4 + 1)

    def rs(self) -> int:
        r = self.rng.random()
        if self.recent and r < RECENT.get(self.profile, RECENT_DEFAULT):
            return self.rng.choice(self.recent)
        return self.rng.randrange(32) if r > 0.95 else self.rng.choice(self.pool)

    def rd(self) -> int:
        if self.rng.random() < 0.04:
            return 0
        reg = self.rng.choice(self.pool)
        self.recent = [*self.recent[-2:], reg]
        return reg

    def value(self) -> int:
        """A 32-bit value: a corner value, a small one, a power of two or any."""
        kind = self.rng.randrange(5)
        if kind == 0:
            return self.rng.choice(CORNERS)
        if kind == 1:
            return self.rng.randrange(-32, 32) & 0xFFFF_FFFF
        if kind == 2:
            return 1 << self.rng.randrange(32)
        return self.rng.getrandbits(32)

    def imm12(self) -> int:
        if self.rng.random() < 0.3:
            return self.rng.choice((0, 1, -1, 2047, -2048, 4))
        return self.rng.randrange(-2048, 2048)

    def offset(self, size: int) -> int:
        """An offset from the base register, a multiple of size, in the window."""
        at = self.window_start + self.rng.randrange(self.window // size) * size
        return at - DATA_BYTES // 2

    def chosen(self, weights: dict[str, float]) -> str:
        return self.rng.choices(list(weights), list(weights.values()))[0]

    def simple(self, count: int) -> None:
        """Instructions without a jump or a trap."""
        weights = {k: w for k, w in self.weights.items() if k in SIMPLE}
        for _ in range(count):
            getattr(self, self.chosen(weights))()

    def junk(self) -> None:
        """Words that are fetched but never executed."""
        for _ in range(self.rng.randint(1, 3)):
            if self.rng.random() < 0.5:
                self.emit(f".word {self.rng.getrandbits(32):#x}")
            else:
                self.simple(1)

    def address_in(self, reg: int, target: str) -> None:
        """Load a code address into reg, so that it arrives in different ways."""
        way = self.rng.randrange(5)
        if way == 0:
            other = self.t1 if reg == self.t0 else self.t0
            self.emit(f"la x{other}, {target}")
            self.emit(f"mv x{reg}, x{other}")
            return
        self.emit(f"la x{reg}, {target}")
        if way == 1:
            self.simple(1)
        elif way >= 3:
            at = self.offset(4)
            self.emit(f"sw x{reg}, {at}(x{self.base})")
            self.emit(f"lw x{reg}, {at}(x{self.base})")
            if way == 4:
                self.emit("nop")

    # ------------------------------------------------------ single instructions

    def alu(self) -> None:
        a, b = self.rs(), self.rs()
        self.emit(f"{self.rng.choice(ALU_RR)} x{self.rd()}, x{a}, x{b}")

    def alu_imm(self) -> None:
        a = self.rs()
        if self.rng.random() < 0.3:
            shamt = self.rng.choice((0, 1, 31, self.rng.randrange(32)))
            self.emit(f"{self.rng.choice(SHIFT_RI)} x{self.rd()}, x{a}, {shamt}")
        else:
            self.emit(f"{self.rng.choice(ALU_RI)} x{self.rd()}, x{a}, {self.imm12()}")

    def upper(self) -> None:
        op = self.rng.choice(("lui", "auipc"))
        self.emit(f"{op} x{self.rd()}, {self.rng.getrandbits(20):#x}")

    def muldiv(self) -> None:
        a, b = self.rs(), self.rs()
        self.emit(f"{self.rng.choice(MULDIV)} x{self.rd()}, x{a}, x{b}")

    def load(self) -> None:
        op = self.rng.choice(list(LOADS))
        self.emit(f"{op} x{self.rd()}, {self.offset(LOADS[op])}(x{self.base})")

    def store(self) -> None:
        op = self.rng.choice(list(STORES))
        reg = self.base if self.rng.random() < 0.03 else self.rs()
        self.emit(f"{op} x{reg}, {self.offset(STORES[op])}(x{self.base})")

    # ------------------------------------------------------------ operands

    def corner(self, ops: tuple[str, ...], immediate_ops: tuple[str, ...] = ()) -> None:
        a, b = self.rng.sample(self.free, 2)
        self.emit(f"li x{a}, {self.rng.choice(CORNERS):#x}")
        if immediate_ops and self.rng.random() < 0.3:
            op = self.rng.choice(immediate_ops)
            imm = self.rng.randrange(32) if op in SHIFT_RI else self.imm12()
            self.emit(f"{op} x{self.rd()}, x{a}, {imm}")
            return
        self.emit(f"li x{b}, {self.rng.choice(CORNERS):#x}")
        self.emit(f"{self.rng.choice(ops)} x{self.rd()}, x{a}, x{b}")

    def alu_corner(self) -> None:
        self.corner(ALU_RR, ALU_RI + SHIFT_RI)

    def muldiv_corner(self) -> None:
        self.corner(MULDIV)

    # -------------------------------------------------------------- memory

    def indexed(self) -> None:
        """An address that depends on a register, close to the last accesses."""
        op = self.rng.choice([*LOADS, *STORES])
        size = (LOADS | STORES)[op]
        mask = min(self.window, 256) - size
        self.emit(f"andi x{self.t0}, x{self.rs()}, {mask}")
        self.emit(f"add x{self.t0}, x{self.t0}, x{self.base}")
        at = self.window_start - DATA_BYTES // 2
        reg = self.rd() if op in LOADS else self.rs()
        self.emit(f"{op} x{self.rng.choice((reg, reg, self.t0))}, {at}(x{self.t0})")

    def pointer(self) -> None:
        """An address that comes from memory just before it is used."""
        op = self.rng.choice([*LOADS, *STORES])
        slot, to = self.offset(4), self.offset((LOADS | STORES)[op])
        self.emit(f"addi x{self.t0}, x{self.base}, {to}")
        self.emit(f"sw x{self.t0}, {slot}(x{self.base})")
        self.emit(f"lw x{self.t0}, {slot}(x{self.base})")
        self.simple(self.rng.randint(0, 1))
        reg = self.rd() if op in LOADS else self.rs()
        self.emit(f"{op} x{reg}, 0(x{self.t0})")

    def access(self, address: int) -> None:
        """A load or store of any size at an address, which may trap."""
        op = self.rng.choice([*LOADS, *STORES])
        imm = self.imm12()
        self.emit(f"li x{self.t0}, {(address - imm) & 0xFFFF_FFFF:#x}")
        self.simple(self.rng.randint(0, 2))
        reg = self.rd() if op in LOADS else self.rs()
        self.emit(f"{op} x{reg}, {imm}(x{self.t0})")

    def boundary(self) -> None:
        edge = self.rng.choice((RAM_BASE, RAM_END))
        # Not further than one word into the first instructions of the program.
        self.access(edge + self.rng.choice((-4, -2, -1, 0, 1, 2, 3)))

    def outside_ram(self) -> None:
        address = self.rng.getrandbits(32)
        if RAM_BASE <= address < RAM_END:
            address ^= 0x4000_0000
        self.access(address & self.rng.choice((~0, ~1, ~3)))

    def misaligned_access(self) -> None:
        op = self.rng.choice(("lh", "lhu", "lw", "sh", "sw"))
        size = (LOADS | STORES)[op]
        at = self.offset(4) + (self.rng.randrange(1, 4) if size == 4 else self.rng.choice((1, 3)))
        reg = self.rd() if op in LOADS else self.rs()
        self.emit(f"{op} x{reg}, {at}(x{self.base})")

    def fence(self) -> None:
        """Any FENCE: the manual tells simple cores to ignore the fields that it reserves."""
        any_fence = f".word {fields(0x0F, 0, self.rng.getrandbits(32)):#010x}"
        self.emit(self.rng.choice(("fence", "fence rw, w", "fence.tso", any_fence)))

    def fence_i(self) -> None:
        self.emit(f".word {fields(0x0F, 1, self.rng.getrandbits(32)):#010x}")

    def self_modify(self) -> None:
        """Replace an instruction, by another one in each pass of the main loop, and
        execute it after FENCE.I."""
        slot = self.label()
        self.emit(f"andi x{self.t0}, x{self.outer}, 7")
        self.emit(f"slli x{self.t0}, x{self.t0}, 2")
        self.emit(f"la x{self.t1}, templates + {4 * self.rng.randrange(TEMPLATES - 7)}")
        self.emit(f"add x{self.t0}, x{self.t0}, x{self.t1}")
        self.emit(f"lw x{self.t0}, 0(x{self.t0})")
        self.emit(f"la x{self.t1}, {slot}")
        self.emit(f"sw x{self.t0}, 0(x{self.t1})")
        self.emit("fence.i")
        self.simple(self.rng.randint(0, 2))
        self.place(slot)
        self.emit("nop")

    # ----------------------------------------------------- branches and jumps

    def compare(self, target: str) -> None:
        a, b = self.rs(), self.rs()
        if self.rng.random() < 0.3:
            b = a
        self.emit(f"{self.rng.choice(BRANCHES)} x{a}, x{b}, {target}")

    def branch(self) -> None:
        over = self.label()
        self.compare(over)
        self.simple(self.rng.randint(1, 5))
        self.place(over)

    def diamond(self, jump_back: Callable[[str], None]) -> None:
        """A backward jump or branch that is passed once."""
        back, start, end = self.label(), self.label(), self.label()
        self.emit(f"j {start}")
        self.place(back)
        self.simple(self.rng.randint(1, 3))
        self.emit(f"j {end}")
        self.place(start)
        jump_back(back)
        self.simple(self.rng.randint(0, 2))
        self.place(end)

    def back_branch(self) -> None:
        self.diamond(self.compare)

    def back_jump(self) -> None:
        self.diamond(lambda target: self.emit(f"jal x{self.rd()}, {target}"))

    def jump(self) -> None:
        target = self.label()
        self.emit(f"jal x{self.rd()}, {target}")
        self.junk()
        self.place(target)

    def jump_register(self) -> None:
        """JALR ignores bit 0 of the sum, so an odd target is as good as an even one."""
        target = self.label()
        imm = self.imm12()
        self.address_in(self.t0, f"{target} - ({imm}) + {self.rng.randrange(2)}")
        self.emit(f"jalr x{self.rng.choice((self.rd(), self.t0))}, {imm}(x{self.t0})")
        self.junk()
        self.place(target)

    def call(self) -> None:
        self.emit(f"jal x{self.link}, function{self.rng.randrange(FUNCTIONS)}")

    def loop(self) -> None:
        if self.in_loop:
            self.simple(2)
            return
        self.in_loop = True
        top = self.label()
        self.emit(f"li x{self.inner}, {self.rng.randint(2, 6)}")
        self.place(top)
        self.body(self.rng.randint(1, 8))
        self.emit(f"addi x{self.inner}, x{self.inner}, -1")
        self.simple(self.rng.randint(0, 1))
        test = self.rng.choice(("bne x{0}, x0", "blt x0, x{0}", "bltu x0, x{0}"))
        self.emit(f"{test.format(self.inner)}, {top}")
        self.in_loop = False

    def misaligned_jump(self) -> None:
        """A target that is not a multiple of 4 traps, but only when it is taken."""
        target = self.label()
        kind = self.rng.randrange(8)
        if kind == 0:
            self.emit(f"jal x{self.rd()}, {target} + 2")
        elif kind == 1:
            self.address_in(self.t0, f"{target} + {self.rng.randint(2, 3)}")
            self.emit(f"jalr x{self.rd()}, 0(x{self.t0})")
        else:
            self.compare(f"{target} + 2")
        self.simple(self.rng.randint(1, 2))
        self.place(target)
        self.simple(1)

    # --------------------------------------------------------------- traps

    def illegal_word(self) -> int:
        """A word that the manual does not define for RV32IM_Zicsr_Zifencei."""
        any_word = self.rng.getrandbits(32)
        kind = self.rng.randrange(9)
        if kind == 0:  # 16-bit encodings, for the C extension
            return any_word & ~3 | self.rng.randrange(3)
        if kind == 1:  # prefixes of longer encodings, and the defined illegal words
            return self.rng.choice((any_word | 0x1F, any_word | 0x7F, 0, 0xFFFF_FFFF))
        if kind == 2:  # custom and reserved opcodes; F, D, A and RV64 opcodes
            opcodes = (0x0B, 0x2B, 0x5B, 0x7B, 0x6B, 0x57, 0x77)
            opcodes += (0x07, 0x27, 0x43, 0x47, 0x4B, 0x4F, 0x53, 0x2F, 0x1B, 0x3B)
            return any_word & ~0x7F | self.rng.choice(opcodes)
        if kind == 3:  # reserved widths of loads and stores (RV64: 3 and 6)
            opcode, widths = self.rng.choice(((0x03, (3, 6, 7)), (0x23, (3, 4, 5, 6, 7))))
            return fields(opcode, self.rng.choice(widths), any_word)
        if kind == 4:  # reserved funct3 of branches, JALR and MISC-MEM
            opcode, reserved = self.rng.choice(
                ((0x63, (2, 3)), (0x67, (1, 2, 3, 4, 5, 6, 7)), (0x0F, (3, 4, 5, 6, 7)))
            )
            return fields(opcode, self.rng.choice(reserved), any_word)
        if kind == 5:  # shifts by 32 or more, or with a wrong upper part
            word = fields(0x13, self.rng.choice((1, 5)), any_word) & 0x01FF_FFFF
            return word | self.rng.choice((0x01, 0x21, 0x02, 0x08, 0x40)) << 25
        if kind == 6:  # OP with a funct7 that has no meaning
            word = fields(0x33, self.rng.randrange(8), any_word) & 0x01FF_FFFF
            return word | self.rng.choice((0x02, 0x03, 0x08, 0x21, 0x40, 0x41, 0x7F)) << 25
        if kind == 7:  # SYSTEM: SRET, hypervisor loads and other reserved words
            return self.rng.choice(
                (0x1020_0073, 0x0020_0073, 0x7020_0073, 0x1200_0073, 0x0000_4073, 0x0030_0073)
            )
        return fields(0x33, self.rng.choice((1, 2, 3, 4, 6, 7)), any_word) & 0x01FF_FFFF | 1 << 30

    def illegal(self) -> None:
        self.emit(f".word {self.illegal_word():#010x}")

    def environment(self) -> None:
        call = self.rng.choice(("ecall", "ebreak"))
        if self.rng.random() < 0.7:
            self.emit(call)
            return
        target = self.label()  # a jump behind it, which the trap has to drop
        self.address_in(self.t0, target)
        self.emit(call)
        self.emit(f"jalr x{self.rd()}, 0(x{self.t0})")
        self.junk()
        self.place(target)

    def jump_outside(self) -> None:
        """A jump to an address where nothing can be fetched."""
        after = self.label()
        near = (RAM_END, RAM_END + 4, RAM_BASE - 4, RAM_BASE - 8)
        far = self.rng.getrandbits(31) & ~3  # below RAM
        target = self.rng.choice((*near, far, far | 0xC000_0000))
        self.emit(f"la x{self.resume}, {after}")
        self.emit(f"li x{self.t0}, {target:#x}")
        self.emit(f"jalr x{self.rd()}, 0(x{self.t0})")
        self.junk()
        self.place(after)

    def run_off_end(self) -> None:
        """Execute the last words of RAM and go on behind them. The words are written
        first, because the snippet boundary may have changed them."""
        after = self.label()
        tail = RAM_END - 4 * TAIL_WORDS
        for word in range(TAIL_WORDS):
            self.emit(f"la x{self.t0}, templates + {4 * self.rng.randrange(TEMPLATES)}")
            self.emit(f"lw x{self.t0}, 0(x{self.t0})")
            self.emit(f"li x{self.t1}, {tail + 4 * word:#x}")
            self.emit(f"sw x{self.t0}, 0(x{self.t1})")
        self.emit("fence.i")
        self.emit(f"la x{self.resume}, {after}")
        self.emit(f"li x{self.t0}, {tail + 4 * self.rng.randrange(TAIL_WORDS):#x}")
        self.emit(f"jr x{self.t0}")
        self.junk()
        self.place(after)

    def wait(self) -> None:
        self.emit("wfi")

    # ---------------------------------------------------------------- CSRs

    def csr_access(self, address: int, op: str = "", zero: float = 0.2) -> None:
        """zero: how often the operand is x0 or 0, with which most forms only read."""
        op = op or self.rng.choice(CSR_REG + CSR_IMM)
        if self.rng.random() < zero:
            operand = 0
        elif op in CSR_REG:
            operand = self.rs() or self.base
        else:
            operand = self.rng.randrange(1, 32)
        self.emit(f"{op} x{self.rd()}, {address:#x}, {'x' * (op in CSR_REG)}{operand}")

    def csr(self) -> None:
        if self.rng.random() < 0.3:
            self.csr_access(self.rng.choice(CSRS_COMMON))
            return
        op, address = CSR_PAIRS[self.next_pair % len(CSR_PAIRS)]
        self.next_pair += 1
        self.csr_access(address, op)

    def csr_read_only(self) -> None:
        """Reads, which are legal only without a write; and writes, which trap."""
        if self.rng.random() < 0.5:
            address = self.rng.choice(CSRS_READ_ONLY)
            op, zero = self.rng.choice(
                (("csrrs", "x0"), ("csrrc", "x0"), ("csrrsi", 0), ("csrrci", 0))
            )
            self.emit(f"{op} x{self.rd()}, {address:#x}, {zero}")
        else:
            op, address = CSR_TRAPS[self.next_trap % len(CSR_TRAPS)]
            self.next_trap += 1
            self.csr_access(address, op, zero=0)

    def csr_illegal(self) -> None:
        """A CSR that does not exist."""
        address = self.rng.randrange(4096)
        while address in CSRS_ALL:
            address = self.rng.randrange(4096)
        self.csr_access(address)

    def csr_mtvec(self) -> None:
        """Any value in mtvec, put right before the next instruction that can trap."""
        self.emit(f"csrr x{self.t0}, mtvec")
        self.csr_access(MTVEC)
        if self.rng.random() < 0.5:
            self.emit(f"csrr x{self.rd()}, mtvec")
        self.emit(f"csrw mtvec, x{self.t0}")

    def change_handler(self) -> None:
        """Another handler. The vectored mode changes only where interrupts go."""
        self.emit(f"la x{self.t0}, handler{self.rng.randrange(3)}")
        if self.rng.random() < 0.5:
            self.emit(f"ori x{self.t0}, x{self.t0}, 1")
        self.emit(f"csrw mtvec, x{self.t0}")

    def return_(self) -> None:
        """MRET outside a handler, with any MIE and MPIE."""
        target = self.label()
        self.address_in(self.t0, target)
        self.emit(f"csrw mepc, x{self.t0}")
        for _ in range(self.rng.randint(0, 2)):
            self.csr_access(0x300)
        self.emit("mret")
        self.junk()
        self.place(target)

    def counter_carry(self) -> None:
        """A counter just below the carry into its high half."""
        low, high = self.rng.choice((("mcycle", "mcycleh"), ("minstret", "minstreth")))
        self.emit(f"li x{self.t0}, {-self.rng.randint(1, 60)}")
        if self.rng.random() < 0.5:
            self.emit(f"csrw {high}, x{self.rs()}")
        self.emit(f"csrw {low}, x{self.t0}")
        if self.rng.random() < 0.6:
            self.read_64(low, high)
        else:
            self.simple(self.rng.randint(1, 4))

    def counter_read(self) -> None:
        self.read_64(*self.rng.choice((("mcycle", "mcycleh"), ("minstret", "minstreth"))))

    def read_64(self, low: str, high: str) -> None:
        """The manual's loop for a 64-bit counter. It repeats only when the high half
        changes between the two reads."""
        a, b, c = self.rng.sample(self.free, 3)
        again = self.label()
        self.place(again)
        self.emit(f"csrr x{a}, {high}")
        self.emit(f"csrr x{b}, {low}")
        self.emit(f"csrr x{c}, {high}")
        self.emit(f"bne x{a}, x{c}, {again}")

    # ------------------------------------------------------------- program

    def body(self, count: int) -> None:
        for n in range(count):
            if n % 24 == 23:
                self.new_stretch()
            kind = self.chosen(self.weights)
            getattr(self, "return_" if kind == "return" else kind)()

    def handler(self, number: int) -> None:
        """Continue at mepc + 4, or at the reserved address after a fetch fault."""
        h0, h1 = self.h0, self.h1
        outside = self.label()
        self.emit(".balign 4")
        self.place(f"handler{number}")
        if number == 1:
            self.emit(f"csrr x{h1}, mtval")
            self.emit(f"sw x{h1}, {self.offset(4)}(x{self.base})")
        self.emit(f"csrr x{h0}, mcause")
        self.emit(f"addi x{h0}, x{h0}, -1")
        self.emit(f"beqz x{h0}, {outside}")
        self.emit(f"csrr x{h0}, mepc")
        self.emit(f"addi x{h0}, x{h0}, 4")
        self.emit(f"csrw mepc, x{h0}")
        if number == 2:
            self.emit(f"csrr x{h1}, mstatus")
            self.emit(f"lw x{h0}, {self.offset(4)}(x{self.base})")
        self.emit("mret")
        self.place(outside)
        self.emit(f"csrw mepc, x{self.resume}")
        self.emit("mret")

    def program(self) -> str:
        self.lines = [
            '.section .text.init, "ax", @progbits',
            ".globl _start",
            "_start:",  # executed once, so stores to the first word of RAM do no harm
            "    j begin",
            ".balign 16",
            "begin:",
            "    la x1, handler0",
            "    csrw mtvec, x1",
        ]
        for reg in range(1, 32):
            self.emit(f"li x{reg}, {self.value():#x}")
        self.emit(f"la x{self.base}, data + {DATA_BYTES // 2}")
        self.emit(f"li x{self.outer}, {PASSES[self.profile]}")
        self.place("main_loop")
        self.body(SNIPPETS)
        self.emit(f"addi x{self.outer}, x{self.outer}, -1")
        self.emit(f"beqz x{self.outer}, end")
        self.emit("j main_loop")
        self.place("end")
        self.emit(f"la x{self.t0}, tohost")
        self.emit(f"li x{self.t1}, 1")
        self.emit(f"sw x{self.t1}, 0(x{self.t0})")
        self.place("forever")
        self.emit("j forever")
        for number in range(FUNCTIONS):
            self.new_stretch()
            self.place(f"function{number}")
            self.simple(self.rng.randint(0, 6))
            self.emit(f"jr x{self.link}")
        for number in range(3):
            self.handler(number)
        self.emit(".balign 4")
        self.place("templates")
        self.new_stretch()
        self.simple(TEMPLATES)
        self.lines += ['.section .tohost, "aw", @progbits', ".balign 64"]
        self.lines += [".globl tohost", "tohost: .dword 0"]
        self.lines += [".globl fromhost", "fromhost: .dword 0"]
        self.lines += [".data", ".balign 64", "data:"]
        self.lines += [f"    .word {self.value():#x}" for _ in range(DATA_BYTES // 4)]
        return "\n".join(self.lines) + "\n"


KINDS = sorted({kind for weights in PROFILES.values() for kind in weights})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("profile", choices=list(PROFILES))
    ap.add_argument("seed", type=int)
    ap.add_argument("--without", nargs="+", choices=KINDS, default=[], metavar="KIND")
    args = ap.parse_args()
    sys.stdout.write(Generator(args.profile, args.seed, tuple(args.without)).program())
    return 0


if __name__ == "__main__":
    sys.exit(main())
