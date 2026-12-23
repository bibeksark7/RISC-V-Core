/*
 * Accesses at the edges of RAM (verification plan MEM-3).
 *
 * Fetch, load and store work on the first and the last word of RAM and raise an
 * access fault one word further. The memory model of the harness stops a run
 * with an error when a request outside RAM reaches it, so a passing run shows
 * that the core sent none, also for instructions fetched but not executed.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define RAM 0x80000000
#define RAM_END 0x81000000 /* RAM_BASE + 16 MiB, the harness default */

#define NOP_INSN 0x00000013
#define JR_RA_INSN 0x00008067
#define LI_A5_42_INSN 0x02a00793 /* li a5, 42 */

    .macro FAULT number, cause, op, address
    li      a7, \address
    TRAPS   \number, \cause, \op a5, 0(a7)
    .endm

    /* The first instruction at the first word of RAM. The program comes back to
     * it with s1 = 1. */
    .section .text.init, "ax", @progbits
    .globl _start
_start:
    beqz    s1, start
    addi    s1, s1, 1
    jr      ra
start:
    la      t0, unexpected_trap
    csrw    mtvec, t0

    /* ---------------------------------------------------- first word */
    la      t0, _start
    li      t1, RAM
    CHECK_EQUAL 1, t0, t1
    lw      s0, 0(t1)
    lbu     a1, 0(t1)
    andi    a2, s0, 0xff
    CHECK_EQUAL 2, a1, a2
    lhu     a1, 2(t1)
    srli    a2, s0, 16
    CHECK_EQUAL 3, a1, a2
    /* Store the instruction again, in parts, and then run it. */
    li      a3, NOP_INSN
    sw      a3, 0(t1)
    lw      a4, 0(t1)
    CHECK(4, a4, NOP_INSN)
    sh      s0, 0(t1)
    srli    a2, s0, 16
    sb      a2, 2(t1)
    srli    a2, s0, 24
    sb      a2, 3(t1)
    lw      a4, 0(t1)
    CHECK_EQUAL 5, a4, s0
    fence.i
    li      s1, 1
    jalr    ra, 0(t1)
    CHECK(6, s1, 2)

    USE_TRAP_HANDLER
    .irp op, lb, lbu, lh, lhu, lw
    FAULT   10, 5, \op, RAM - 4
    .endr
    .irp op, sb, sh, sw
    FAULT   11, 7, \op, RAM - 4
    .endr
    /* The last byte and half before RAM. */
    FAULT   12, 5, lbu, RAM - 1
    FAULT   13, 7, sb, RAM - 1
    FAULT   14, 5, lhu, RAM - 2
    FAULT   15, 7, sh, RAM - 2

    /* ----------------------------------------------------- last word */
    li      t1, RAM_END - 4
    li      t2, 0x89abcdef
    sw      t2, 0(t1)
    lw      a0, 0(t1)
    CHECK(20, a0, 0x89abcdef)
    lbu     a0, 3(t1)
    CHECK(21, a0, 0x89)
    lhu     a0, 2(t1)
    CHECK(22, a0, 0x89ab)
    li      t2, 0x12
    sb      t2, 3(t1)
    li      t2, 0x3456
    sh      t2, 0(t1)
    lw      a0, 0(t1)
    CHECK(23, a0, 0x12ab3456)
    .irp op, lb, lbu, lh, lhu, lw
    FAULT   30, 5, \op, RAM_END
    .endr
    .irp op, sb, sh, sw
    FAULT   31, 7, \op, RAM_END
    .endr

    /* ----------------------------------------------- fetch, last word */
    /* A jump back at the last word: fetch runs on past the end of RAM, but the
     * instruction there is never executed. */
    li      s6, 0
    li      t2, JR_RA_INSN
    sw      t2, 0(t1)
    fence.i
    jalr    ra, 0(t1)
    CHECK(40, s6, 0)
    /* The last two words, with an instruction that does not jump at the end: it
     * is executed, and the fetch behind it faults. */
    li      t2, NOP_INSN
    sw      t2, -4(t1)
    li      t2, LI_A5_42_INSN
    sw      t2, 0(t1)
    fence.i
    li      a5, 0
    la      s10, 1f
    li      a6, RAM_END
    li      a7, RAM_END
    jr      -4(t1)
1:  CHECK_TRAP 41, 1
    CHECK(42, a5, 42)
    /* The words next to RAM on each side. */
    .irp address, RAM - 4, RAM_END
    la      s10, 1f
    li      a6, \address
    li      a7, \address
    li      s6, 0
    jr      a7
1:  CHECK_TRAP 43, 1
    .endr

    PROGRAM_END

    .text
    TRAP_HANDLER
