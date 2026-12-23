/*
 * minstret and mcycle (verification plan CNT-1 and CNT-2).
 *
 * Spike checks every value of minstret. Values of mcycle are copied from the core
 * into Spike (rule S1), so the checks of mcycle here are the only ones.
 * A counter that was written is read back as at least the written value and
 * less than BOUND above it. BOUND is a sanity limit, not a latency.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define BOUND 0x10000

    /* reg must be in value .. value + BOUND - 1 (no wrap for these values). */
    .macro CHECK_NEAR number, reg, value
    li      s11, \number
    li      t6, \value
    bltu    \reg, t6, failed
    sub     t6, \reg, t6
    srli    t6, t6, 16
    bnez    t6, failed
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER

    /* ------------------------------------------------------- minstret */
    /* The second read sees the first one and what is between them. */
    csrr    a0, minstret
    csrr    a1, minstret
    sub     a2, a1, a0
    CHECK(1, a2, 1)
    csrr    a0, minstret
    nop
    mul     a3, a0, a0
    lw      a3, word
    beq     x0, x0, 1f
    nop
    nop
1:  csrr    a1, minstret
    sub     a2, a1, a0
    CHECK(2, a2, 6)                 /* csrr, nop, mul, two for lw, beq */

    /* Trapping instructions do not count; the ten that the handler executes do,
     * and so does the li that sets s9. */
    csrr    a0, minstret
    .rept 5
    li      s9, 1
    ecall
    .endr
    csrr    a1, minstret
    sub     a2, a1, a0
    CHECK(3, a2, 1 + 5 * (1 + 10))

    /* A written value is what the next instruction reads. */
    li      t0, 0x1234
    csrw    minstret, t0
    csrr    a0, minstret
    CHECK(4, a0, 0x1234)
    csrw    minstreth, t0
    csrr    a0, minstreth
    CHECK(5, a0, 0x1234)
    csrr    a0, minstret
    csrrsi  a1, minstret, 0         /* a read only: counts */
    csrrci  a1, minstret, 0
    csrr    a1, minstret
    sub     a2, a1, a0
    CHECK(6, a2, 3)

    /* The carry into minstreth, at each distance from the write. */
    .irp distance, 1, 2, 3, 4
    li      t0, 7
    li      t1, -\distance
    csrw    minstreth, t0
    csrw    minstret, t1
    nop
    nop
    csrr    a0, minstret
    csrr    a1, minstreth
    CHECK(10 + \distance, a0, 2 - \distance)
    li      t0, 7
    sltiu   t1, a0, 16              /* 1 if the low half has wrapped */
    add     t0, t0, t1
    li      t1, \distance
    addi    t1, t1, -3              /* it wraps just before the second read */
    seqz    t1, t1
    add     t0, t0, t1
    CHECK_EQUAL 20 + \distance, a1, t0
    .endr
    /* All 64 bits wrap to 0. */
    li      t0, -1
    csrw    minstreth, t0
    csrw    minstret, t0
    nop
    csrr    a0, minstret
    csrr    a1, minstreth
    CHECK(30, a0, 0)
    CHECK(31, a1, 0)

    /* --------------------------------------------------------- mcycle */
    /* Successive reads increase, also over instructions that wait. */
    csrr    a0, mcycle
    .rept 8
    csrr    a1, mcycle
    li      s11, 40
    bgeu    a0, a1, failed
    mv      a0, a1
    div     a2, a0, a0
    csrr    a1, mcycle
    li      s11, 41
    bgeu    a0, a1, failed
    mv      a0, a1
    lw      a2, word
    csrr    a1, mcycle
    li      s11, 42
    bgeu    a0, a1, failed
    mv      a0, a1
    .endr

    /* At least one cycle passes for each instruction: 1000 of them. */
    csrr    a0, mcycle
    li      t0, 500
1:  addi    t0, t0, -1
    bnez    t0, 1b
    csrr    a1, mcycle
    sub     a2, a1, a0
    CHECK_NEAR 43, a2, 1000

    /* Write and read back, each half with the other one kept. */
    .irp value, 0, 0x1234, 0x7fffff00, 0x80000000, 0xfffe0000
    li      t0, \value
    csrw    mcycle, t0
    csrr    a0, mcycle
    CHECK_NEAR 44, a0, \value
    .endr
    li      t0, 0x40000000
    csrw    mcycle, t0
    .irp value, 0xffffffff, 0x89abcdef, 1
    li      t0, \value
    csrw    mcycleh, t0
    csrr    a0, mcycleh
    CHECK(45, a0, \value)
    csrr    a0, mcycle
    CHECK_NEAR 46, a0, 0x40000000
    .endr
    li      t0, 0x5000
    csrw    mcycle, t0
    csrr    a0, mcycleh
    CHECK(47, a0, 1)

    /* Set and clear use the counter's own value: bits 30 and 31 are far above
     * what it can reach here. */
    csrw    mcycle, x0
    li      t0, 0xc0000000
    csrrs   a0, mcycle, t0
    CHECK_NEAR 48, a0, 0
    csrr    a0, mcycle
    CHECK_NEAR 49, a0, 0xc0000000
    li      t0, 0x40000000
    csrrc   a0, mcycle, t0
    CHECK_NEAR 50, a0, 0xc0000000
    csrr    a0, mcycle
    CHECK_NEAR 51, a0, 0x80000000

    /* The carry into mcycleh, and the high-low-high loop around it. The counter
     * starts 1 to 96 below the carry, so the carry falls before, between and
     * after the reads of the loop. s1 counts the passes that saw the high half
     * change and repeated the reads. */
    li      s0, 1
    li      s1, 0
2:  neg     t0, s0
    li      t1, 5
    csrw    mcycle, x0
    csrw    mcycleh, t1
    csrw    mcycle, t0
    li      t3, -1
3:  csrr    a1, mcycleh
    csrr    a0, mcycle
    csrr    a2, mcycleh
    addi    t3, t3, 1
    bne     a1, a2, 3b
    add     s1, s1, t3
    /* value - start must be small in 64 bits. */
    sub     a3, a0, t0
    sltu    t2, a0, t0
    sub     a4, a1, t1
    sub     a4, a4, t2
    CHECK(60, a4, 0)
    CHECK_NEAR 61, a3, 1
    addi    s0, s0, 1
    li      t0, 97
    bne     s0, t0, 2b
    li      s11, 62
    beqz    s1, failed
    csrr    a1, mcycleh
    /* A read some time after the carry sees it. */
    li      t0, 0xffffffff
    csrw    mcycle, t0
    nop
    csrr    a2, mcycleh
    addi    a1, a1, 1
    CHECK_EQUAL 63, a2, a1

    PROGRAM_END

    .text
    TRAP_HANDLER

    .data
    .balign 4
word:
    .word   1
