/*
 * Trap entry and MRET (verification plan TRAP-4).
 *
 * 1. Every combination of MIE and MPIE at trap entry and, separately, at MRET.
 * 2. MRET without a trap before it, right behind the write of mepc or mstatus it
 *    depends on, and behind a load and a divide.
 * 3. A trap inside a trap handler, and MRET to an address that cannot be
 *    fetched.
 * 4. mtvec with MODE = 1: exceptions still go to the base address.
 * The instructions behind an MRET must have no effect.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define RAM_END 0x81000000 /* RAM_BASE + 16 MiB, the harness default */
#define MIE 0x08
#define MPIE 0x80
#define MPP 0x1800

    PROGRAM_START
    la      t0, handler
    csrw    mtvec, t0
    la      s0, words

    /* --------- 1: mstatus before the trap (a0) and before MRET (a1) */
    li      s1, 0                   /* bit 0 MIE, bit 1 MPIE; bits 3:2 for MRET */
1:  andi    a0, s1, 1
    slli    a0, a0, 3
    andi    t0, s1, 2
    slli    t0, t0, 6
    or      a0, a0, t0
    andi    a1, s1, 4
    slli    a1, a1, 1
    andi    t0, s1, 8
    slli    t0, t0, 4
    or      a1, a1, t0
    csrw    mstatus, a0
    ecall
    j       2f                      /* dropped by the trap, taken after MRET */
2:  csrr    a3, mstatus             /* after MRET */
    /* Trap entry: MPIE = MIE, MIE = 0. */
    andi    t0, a0, MIE
    slli    t0, t0, 4
    li      t1, MPP
    or      t0, t0, t1
    li      s11, 1
    bne     a2, t0, failed
    /* MRET: MIE = MPIE, MPIE = 1. */
    andi    t0, a1, MPIE
    srli    t0, t0, 4
    li      t1, MPP | MPIE
    or      t0, t0, t1
    li      s11, 2
    bne     a3, t0, failed
    addi    s1, s1, 1
    li      t0, 16
    bne     s1, t0, 1b

    /* ---------------------------- 2: MRET as a jump, with no trap */
    li      a5, 0
    la      t0, 2f
    csrw    mepc, t0
    mret
    li      a5, 1
    sw      t0, 0(s0)
2:  CHECK(10, a5, 0)

    /* The low bits of mepc are always 0. */
    la      t0, 2f + 3
    csrw    mepc, t0
    mret
    li      a5, 1
2:  CHECK(11, a5, 0)

    /* mstatus written just before. */
    la      t0, 2f
    csrw    mepc, t0
    li      t1, MPIE
    csrw    mstatus, t1
    mret
    li      a5, 1
2:  csrr    t2, mstatus
    CHECK(12, t2, MPP | MPIE | MIE)
    CHECK(13, a5, 0)
    la      t0, 2f
    csrw    mepc, t0
    csrci   mstatus, MIE
    csrc    mstatus, t1
    mret
    li      a5, 1
2:  csrr    t2, mstatus
    CHECK(14, t2, MPP | MPIE)

    /* Behind a load and a divide; a load, store, divide, branch and CSR write
     * behind it. */
    .irp after, "lw a5, 4(s0)", "sw s0, 0(s0)", "div a5, s0, s0", "beq x0, x0, failed", \
        "csrw mscratch, s0", "ecall"
    li      s11, 15
    csrw    mscratch, x0
    la      t0, 2f
    csrw    mepc, t0
    li      t1, 100
    li      t2, 7
    div     a3, t1, t2
    lw      a4, 4(s0)
    mret
    \after
    j       failed
2:  CHECK(16, a3, 14)
    CHECK(17, a4, 0x600d)
    CHECK(18, a5, 0)
    csrr    a4, mscratch
    CHECK(19, a4, 0)
    .endr
    lw      a4, 0(s0)
    CHECK(20, a4, 0)

    /* ----------------------------- 3: a trap inside the handler */
    la      t0, outer
    csrw    mtvec, t0
    li      a0, 0
3:  ecall
    CHECK(30, a0, 111)

    /* MRET to an address outside every region: MRET completes, and the fetch
     * traps with that address in mepc and mtval. */
    la      t0, fetch_handler
    csrw    mtvec, t0
    li      t0, RAM_END
    csrw    mepc, t0
    li      t1, MPIE
    csrw    mstatus, t1
    la      s10, 4f
    mret
    j       failed
4:  CHECK(40, s2, 1)
    li      t0, RAM_END
    CHECK_EQUAL 41, s3, t0
    CHECK_EQUAL 42, s4, t0
    CHECK(43, s5, MPP | MPIE)       /* MIE was 1 again at the fetch */

    /* ------------------------------------------- 4: vectored mode */
    la      t0, trap_handler + 1
    csrw    mtvec, t0
    csrr    t1, mtvec
    CHECK_EQUAL 50, t1, t0
    li      s9, 0
    li      a7, 0
    TRAPS   51, 11, ecall
    la      a7, 87f
    TRAPS   52, 3, ebreak

    PROGRAM_END

    .text
    /* Part 1: reads mstatus to a2, sets it to a1 and returns. */
    .balign 4
handler:
    csrr    a2, mstatus
    csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0
    csrw    mstatus, a1
    mret

    /* Part 3: the first trap causes a second one. */
    .balign 4
outer:
    csrr    s2, mepc
    csrr    s3, mstatus
    addi    a0, a0, 1
    la      t0, inner
    csrw    mtvec, t0
    ebreak
    addi    a0, a0, 100
    la      t0, outer
    csrw    mtvec, t0
    addi    s2, s2, 4
    csrw    mepc, s2
    csrw    mstatus, s3
    mret
    .balign 4
inner:
    csrr    t0, mcause
    addi    t0, t0, -3
    bnez    t0, 1f
    addi    a0, a0, 10
1:  csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0
    mret

    .balign 4
fetch_handler:
    csrr    s2, mcause
    csrr    s3, mepc
    csrr    s4, mtval
    csrr    s5, mstatus
    csrw    mepc, s10
    mret

    TRAP_HANDLER

    .data
    .balign 4
words:
    .word   0, 0x600d
