/*
 * Division corner cases (verification plan ISA-2).
 *
 * 1. The results that the ISA fixes for division by zero and for the signed
 *    overflow are checked against constants.
 * 2. DIV, DIVU, REM and REMU run on every pair of a table of corner values. For
 *    each pair, quotient * divisor + remainder must give the dividend again,
 *    which holds for division by zero and overflow too. Spike checks every
 *    result.
 * 3. Divides next to instructions that depend on them: a result used at once,
 *    as dividend and as divisor of the next divide, by a multiply, a store and
 *    a branch; operands from a load just before; rd equal to a source; rd = x0.
 */
#include "test_macros.h"

#define MIN 0x80000000
#define MAX 0x7fffffff

/* rd = a op b must be value. */
#define DIV_CHECK(number, op, a, b, value)                                     \
    li      a0, a;                                                             \
    li      a1, b;                                                             \
    op      a2, a0, a1;                                                        \
    CHECK(number, a2, value)

    PROGRAM_START

    /* ------------------------------------------- 1: fixed by the ISA */
    DIV_CHECK(1, div, 7, 0, -1)
    DIV_CHECK(2, div, -7, 0, -1)
    DIV_CHECK(3, div, 0, 0, -1)
    DIV_CHECK(4, div, MIN, 0, -1)
    DIV_CHECK(5, divu, 7, 0, 0xffffffff)
    DIV_CHECK(6, divu, 0, 0, 0xffffffff)
    DIV_CHECK(7, divu, MIN, 0, 0xffffffff)
    DIV_CHECK(8, rem, 7, 0, 7)
    DIV_CHECK(9, rem, -7, 0, -7)
    DIV_CHECK(10, rem, 0, 0, 0)
    DIV_CHECK(11, rem, MIN, 0, MIN)
    DIV_CHECK(12, remu, 7, 0, 7)
    DIV_CHECK(13, remu, -7, 0, -7)
    DIV_CHECK(14, remu, MIN, 0, MIN)
    DIV_CHECK(15, div, MIN, -1, MIN)
    DIV_CHECK(16, rem, MIN, -1, 0)
    /* Not an overflow when unsigned. */
    DIV_CHECK(17, divu, MIN, -1, 0)
    DIV_CHECK(18, remu, MIN, -1, MIN)
    /* Rounding toward zero; the remainder has the sign of the dividend. */
    DIV_CHECK(19, div, -7, 2, -3)
    DIV_CHECK(20, rem, -7, 2, -1)
    DIV_CHECK(21, div, 7, -2, -3)
    DIV_CHECK(22, rem, 7, -2, 1)
    DIV_CHECK(23, div, -7, -2, 3)
    DIV_CHECK(24, rem, -7, -2, -1)
    DIV_CHECK(25, divu, -7, 2, 0x7ffffffc)
    DIV_CHECK(26, remu, -7, 2, 1)

    /* ----------------------------------------------- 2: every pair */
    li      s11, 100
    la      s0, values
    la      s1, values_end
    mv      s2, s0                  /* dividend */
2:  mv      s3, s0                  /* divisor */
3:  lw      a0, 0(s2)
    lw      a1, 0(s3)
    div     a2, a0, a1
    rem     a3, a0, a1
    divu    a4, a0, a1
    remu    a5, a0, a1
    mul     a2, a2, a1
    add     a2, a2, a3
    bne     a2, a0, 9f
    mul     a4, a4, a1
    add     a4, a4, a5
    bne     a4, a0, 9f
    addi    s3, s3, 4
    bne     s3, s1, 3b
    addi    s2, s2, 4
    bne     s2, s1, 2b
    j       4f
9:  j       failed

    /* ------------------------------------------- 3: dependences */
4:  la      s4, scratch
    li      a0, 1000
    li      a1, 10
    div     a2, a0, a1              /* 100 */
    div     a2, a2, a1              /* 10: dividend from the divide before */
    div     a3, a0, a2              /* 100: divisor from the divide before */
    CHECK(200, a3, 100)
    rem     a4, a0, a1              /* 0 */
    div     a5, a0, a4              /* by the zero just computed */
    CHECK(201, a5, -1)
    div     a2, a0, a1
    mul     a2, a2, a2              /* 10000 */
    divu    a2, a2, a1              /* 1000 */
    CHECK(202, a2, 1000)
    div     a2, a0, a1
    sw      a2, 0(s4)               /* store data from a divide */
    lw      a3, 0(s4)
    div     a3, a0, a3              /* divisor from a load */
    CHECK(203, a3, 10)
    sw      a0, 4(s4)
    lw      a3, 4(s4)
    div     a3, a3, a1              /* dividend from a load */
    CHECK(204, a3, 100)
    div     a2, a0, a1
    li      s11, 205
    beqz    a2, failed              /* branch on a divide */
    div     a0, a0, a0              /* rd is both sources */
    CHECK(206, a0, 1)
    li      a0, 5
    div     x0, a0, a1              /* no result */
    mv      a2, x0
    CHECK(207, a2, 0)
    li      a0, 77
    div     a2, a0, a1
    li      a2, 3                   /* a younger write to the same register */
    CHECK(208, a2, 3)

    PROGRAM_END

    .data
    .balign 4
values:
    .word   0, 1, 2, 3, 7, 10, 0xffff, 0x10000
    .word   MAX - 1, MAX, MIN, MIN + 1, MIN + 2
    .word   -1, -2, -3, -7, -10, -0x10000
    .word   0x55555555, 0xaaaaaaaa
values_end:
scratch:
    .word   0, 0
