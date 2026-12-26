/*
 * The custom counters (verification plan CNT-3), checked in software because
 * co-simulation copies their values from the core (rule S2).
 *
 * 1. Every mhpmevent reads its event ID. Every implemented counter keeps what is
 *    written to each half, and carries from the low half into the high one. The
 *    others read zero whatever is written.
 * 2. Flush counters 7 and 8 count exactly the known number of events.
 * 3. Stall counters 3 to 6 depend on memory delays, so they are checked with
 *    bounds that hold for any delay. MEASURE runs a section and gets the
 *    difference of every counter over it:
 *      - the four differences together never exceed that of mcycle;
 *      - every cycle of the section either counts as a stall or lets an
 *        instruction into EX. Of these, the ones that do not retire are an
 *        instruction that traps and one dropped behind it or behind another
 *        that restarts fetch, so at most two for each event of counter 8:
 *        cycles <= stalls + retired + 2 x restarts. A stall that is not counted
 *        breaks this;
 *      - load-use stalls: at most one for each load with a dependent next to it,
 *        some over a long section of these, none without loads, and none for a load
 *        into x0;
 *      - multiply/divide stalls: some for each divide, none without one;
 *      - fetch stalls: some for taken branches.
 *    The second bound is for a core that starts one instruction per cycle.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define BOUND 0x10000

    .macro CHECK_NEAR number, reg, value
    li      s11, \number
    li      t6, \value
    bltu    \reg, t6, failed
    sub     t6, \reg, t6
    srli    t6, t6, 16
    bnez    t6, failed
    .endm

    /* The counters before and after a section. mcycle is read first and last, and
     * once more next to the section on each side. t0 points to words. */
    .macro READ_BEFORE
    la      t0, words
    csrr    a0, mcycle
    csrr    a1, minstret
    csrr    a2, mhpmcounter8
    csrr    a3, mhpmcounter3
    csrr    a4, mhpmcounter4
    csrr    a5, mhpmcounter5
    csrr    a6, mhpmcounter6
    csrr    a7, mcycle
    .endm

    .macro READ_AFTER
    csrr    s1, mcycle
    csrr    s2, mhpmcounter6
    csrr    s3, mhpmcounter5
    csrr    s4, mhpmcounter4
    csrr    s5, mhpmcounter3
    csrr    s6, mhpmcounter8
    csrr    s7, minstret
    csrr    s8, mcycle
    .endm

    /* Differences: a0 cycles, reads included; a1 retired; a2 restarts; a3
     * load-use; a4 multiply/divide; a5 fetch; a6 data memory; a7 cycles of the
     * section only. Then the two checks that hold for every section. */
    .macro DIFFERENCES number
    sub     a0, s8, a0
    sub     a1, s7, a1
    sub     a2, s6, a2
    sub     a3, s5, a3
    sub     a4, s4, a4
    sub     a5, s3, a5
    sub     a6, s2, a6
    sub     a7, s1, a7
    li      s11, \number
    add     t1, a3, a4
    add     t1, t1, a5
    add     t1, t1, a6              /* all stalls */
    bltu    a0, t1, failed
    add     t2, t1, a1
    add     t2, t2, a2
    add     t2, t2, a2
    li      s11, \number + 1
    bltu    t2, a7, failed
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER

    /* ------------------------------------------- 1: write, read, carry */
    .irp n, 3, 4, 5, 6, 7, 8
    csrr    a0, mhpmevent\n
    CHECK(\n, a0, \n - 2)
    li      t0, -1
    csrw    mhpmevent\n, t0         /* ignored */
    csrr    a0, mhpmevent\n
    CHECK(\n, a0, \n - 2)
    /* Different values in all twelve halves first, then all are read. */
    li      t0, 0x10000000 * (\n - 2)
    csrw    mhpmcounter\n, t0
    li      t0, 0x9abc0000 + \n
    csrw    mhpmcounter\n\()h, t0
    .endr
    .irp n, 3, 4, 5, 6, 7, 8
    csrr    a0, mhpmcounter\n
    CHECK_NEAR 10 + \n, a0, 0x10000000 * (\n - 2)
    csrr    a0, mhpmcounter\n\()h
    CHECK(20 + \n, a0, 0x9abc0000 + \n)
    .endr
    /* Set and clear start from the counter's own value. */
    .irp n, 3, 4, 5, 6, 7, 8
    csrw    mhpmcounter\n, x0
    li      t0, 0xc0000000
    csrs    mhpmcounter\n, t0
    li      t0, 0x40000000
    csrrc   a0, mhpmcounter\n, t0
    CHECK_NEAR 30 + \n, a0, 0xc0000000
    csrr    a0, mhpmcounter\n
    CHECK_NEAR 40 + \n, a0, 0x80000000
    .endr
    .irp n, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, \
        29, 30, 31
    li      t0, -1
    csrw    mhpmcounter\n, t0
    csrw    mhpmcounter\n\()h, t0
    csrw    mhpmevent\n, t0
    csrr    a0, mhpmcounter\n
    CHECK(50, a0, 0)
    csrr    a0, mhpmcounter\n\()h
    CHECK(51, a0, 0)
    csrr    a0, mhpmevent\n
    CHECK(52, a0, 0)
    .endr
    /* The carry: exact for the flush counters. A CSR instruction is itself an
     * event of counter 8, after it has read or written. */
    li      t0, -2
    li      t1, 40
    csrw    mhpmcounter7h, t1
    csrw    mhpmcounter7, t0
    .rept 5
    beq     x0, x0, 1f
    nop
1:
    .endr
    csrr    a0, mhpmcounter7
    csrr    a1, mhpmcounter7h
    CHECK(53, a0, 3)
    CHECK(54, a1, 41)
    li      t0, -2
    csrw    mhpmcounter8h, t1
    csrw    mhpmcounter8, t0        /* its own event is not counted */
    fence.i
    fence.i
    fence.i
    csrr    a0, mhpmcounter8
    csrr    a1, mhpmcounter8h
    CHECK(55, a0, 1)
    CHECK(56, a1, 41)
    /* The stall counters: over a loop in which each of them counts. */
    .irp n, 3, 4, 5, 6
    csrw    mhpmcounter\n\()h, x0
    csrw    mhpmcounter\n, x0
    .endr
    jal     s0, all_stalls
    .irp n, 3, 4, 5
    csrr    a0, mhpmcounter\n
    li      s11, 60 + \n
    beqz    a0, failed
    li      t0, -1
    csrw    mhpmcounter\n, t0
    .endr
    csrr    s10, mhpmcounter6       /* 0 if no access ever waits */
    li      t0, -1
    csrw    mhpmcounter6, t0
    jal     s0, all_stalls
    .irp n, 3, 4, 5
    csrr    a0, mhpmcounter\n\()h
    CHECK(70 + \n, a0, 1)
    csrr    a0, mhpmcounter\n
    CHECK_NEAR 80 + \n, a0, 0
    .endr
    csrr    a0, mhpmcounter6h
    snez    t0, s10
    CHECK_EQUAL 76, a0, t0

    /* --------------------------------------------- 2: flush counters */
    /* Counter 7: taken branches of each type, JAL and JALR count, branches that
     * are not taken do not. */
    li      s2, -1
    li      s3, 1
    la      s4, 2f
    csrr    a0, mhpmcounter7
    beq     s2, s2, 1f
1:  bne     s2, s3, 1f
1:  blt     s2, s3, 1f
1:  bge     s3, s2, 1f
1:  bltu    s3, s2, 1f
1:  bgeu    s2, s3, 1f
1:  beq     s2, s3, 1f
    bne     s2, s2, 1f
    blt     s3, s2, 1f
    bge     s2, s3, 1f
    bltu    s2, s3, 1f
    bgeu    s3, s2, 1f
1:  j       1f
1:  jal     a1, 1f
1:  jr      s4
    nop
2:  csrr    a1, mhpmcounter7
    sub     a1, a1, a0
    CHECK(100, a1, 9)
    /* Traps, MRET, FENCE.I and CSR instructions do not, nor does a jump that
     * traps. */
    csrr    a0, mhpmcounter7
    li      s9, 1
    ecall
    fence.i
    csrrw   a2, mscratch, a0
    li      s9, 1
    jal     . + 6
    csrr    a1, mhpmcounter7
    sub     a1, a1, a0
    CHECK(101, a1, 0)

    /* Counter 8, with the event of the first read itself. */
    csrr    a0, mhpmcounter8
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(110, a1, 1)
    csrr    a0, mhpmcounter8
    fence.i
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(111, a1, 2)
    csrr    a0, mhpmcounter8
    csrw    mscratch, x0
    csrrsi  x0, mscratch, 0
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(112, a1, 3)
    /* A trap: the exception, five CSR instructions of the handler, MRET. */
    csrr    a0, mhpmcounter8
    li      s9, 1
    ecall
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(113, a1, 1 + 1 + 5 + 1)
    /* Branches, jumps, FENCE, WFI, loads, stores and divides do not count. */
    la      t0, words
    csrr    a0, mhpmcounter8
    j       1f
    nop
1:  bnez    x0, 1b
    fence
    wfi
    lw      a2, 0(t0)
    sw      a2, 4(t0)
    div     a2, a2, t0
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(114, a1, 1)

    /* --------------------------------------------- 3: stall counters */
    /* No load and no multiply or divide, first without stores as well. Then
     * nothing waits for the data memory, and each of the 199 taken branches costs
     * at least one cycle without an instruction. */
    READ_BEFORE
    li      s10, 200
1:  addi    t3, t3, 1
    add     t3, t3, t3
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 200
    CHECK(202, a3, 0)
    CHECK(203, a4, 0)
    CHECK(204, a6, 0)
    li      s11, 205
    li      t1, 199
    bltu    a5, t1, failed
    READ_BEFORE
    li      s10, 200
1:  addi    t3, t3, 1
    sw      t3, 4(t0)
    add     t3, t3, t3
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 206
    CHECK(208, a3, 0)
    CHECK(209, a4, 0)

    /* Loads, each with a dependent instruction next to it. The load before them
     * holds the data port, so that all three are fetched meanwhile when the data
     * memory is slow. */
    READ_BEFORE
    li      s10, 300
1:  lw      t3, 8(t0)
    lw      t4, 0(t0)
    add     t5, t5, t4
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 210
    CHECK(212, a4, 0)
    li      s11, 213
    beqz    a3, failed
    li      s11, 214
    li      t1, 300
    bltu    t1, a3, failed

    /* Loads whose dependent is the next load, which then waits in EX: these
     * cycles are data memory stalls. */
    READ_BEFORE
    li      s10, 100
    mv      t4, t0
1:  .rept 8
    lw      t4, 12(t4)
    .endr
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 220
    CHECK(222, a4, 0)
    li      s11, 223
    li      t1, 800
    bltu    t1, a3, failed

    /* Loads that nothing depends on. */
    READ_BEFORE
    li      s10, 200
1:  lw      t3, 0(t0)
    lw      t4, 4(t0)
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 230
    CHECK(232, a3, 0)
    CHECK(233, a4, 0)

    /* Loads into x0 next to instructions that read x0: nothing depends on them. */
    READ_BEFORE
    li      s10, 200
1:  lw      x0, 0(t0)
    addi    t3, x0, 1
    lw      x0, 4(t0)
    add     t3, t3, x0
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 234
    CHECK(236, a3, 0)
    CHECK(237, a4, 0)

    /* Divides and multiplies: at least one cycle for each. */
    READ_BEFORE
    li      s10, 60
1:  div     t3, t0, s10
    mul     t3, t3, t3
    addi    s10, s10, -1
    bnez    s10, 1b
    READ_AFTER
    DIFFERENCES 240
    CHECK(242, a3, 0)
    li      s11, 243
    li      t1, 120
    bltu    a4, t1, failed

    /* Everything at once, with traps and FENCE.I. */
    READ_BEFORE
    li      s10, 40
1:  jal     s0, some_stalls
    fence.i
    li      s9, 1
    ecall
    addi    s10, s10, -1
    bnez    s10, 1b
    /* The handler has used s2 to s6; READ_AFTER sets them again. */
    READ_AFTER
    DIFFERENCES 250

    PROGRAM_END

    .text
    TRAP_HANDLER

    /* Every kind of stall that the memory delays allow. Return address in s0. */
all_stalls:
    li      t2, 60
1:  lw      t3, words
    lw      t4, words
    add     t5, t5, t4
    div     t3, t4, t2
    addi    t2, t2, -1
    bnez    t2, 1b
    jr      s0

some_stalls:
    lw      t3, 8(t0)
    lw      t4, 0(t0)
    add     t5, t5, t4
    div     t3, t4, s10
    sw      t3, 4(t0)
    jr      s0

    .data
    .balign 4
words:
    .word   1000, 0, 0, words
