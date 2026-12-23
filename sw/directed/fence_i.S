/*
 * Self-modifying code (verification plan ISA-4).
 *
 * Every case changes instructions with stores, executes FENCE.I and then runs
 * the changed code, which must behave as rewritten. The changed instruction is
 * close behind the FENCE.I in most cases, where the core has already fetched
 * the old one. Spike executes the new code, so an old instruction that is
 * executed is a mismatch as well as a failed check.
 */
#include "test_macros.h"

    PROGRAM_START
    la      s0, new_code

    /* 1: the instruction right behind the FENCE.I. */
    la      t0, 1f
    lw      t1, 0(s0)               /* li a0, 11 */
    li      a0, 0
    sw      t1, 0(t0)
    fence.i
1:  li      a0, 1
    CHECK(1, a0, 11)

    /* 2: one, two and three instructions behind it. */
    la      t0, 2f
    lw      t1, 4(s0)               /* addi a0, a0, 100 */
    li      a0, 0
    sw      t1, 4(t0)
    sw      t1, 8(t0)
    sw      t1, 12(t0)
    fence.i
2:  addi    a0, a0, 1
    addi    a0, a0, 1
    addi    a0, a0, 1
    addi    a0, a0, 1
    CHECK(2, a0, 301)

    /* 3: a loop that rewrites the immediate of its own first instruction in
     * every pass; the branch back is taken with the old code just executed. */
    la      t0, 3f
    li      a0, 0
    li      a1, 0                   /* pass */
    li      a2, 20
3:  addi    a0, a0, 0               /* the immediate becomes the pass number */
    addi    a1, a1, 1
    slli    t1, a1, 20
    lw      t2, 8(s0)               /* addi a0, a0, 0 */
    or      t1, t1, t2
    sw      t1, 0(t0)
    fence.i
    bne     a1, a2, 3b
    CHECK(3, a0, 190)               /* 0 + 1 + ... + 19 */

    /* 4: a function changed between two calls. */
    la      s1, function
    jalr    ra, 0(s1)
    CHECK(4, a0, 41)
    lw      t1, 12(s0)              /* li a0, 42 */
    sw      t1, 0(s1)
    fence.i
    jalr    ra, 0(s1)
    CHECK(5, a0, 42)

    /* 5: single bytes and halves of an instruction. */
    la      t0, 5f
    li      t1, 0x07b0              /* the immediate, bits 31:20: 0x07b */
    sh      t1, 2(t0)
    fence.i
5:  li      a0, 5                   /* the rs1 field and bits 19:16 stay 0 */
    CHECK(6, a0, 0x7b)
    la      t0, 6f
    li      t1, 0x7f
    sb      t1, 3(t0)               /* bits 31:24 */
    fence.i
6:  li      a0, 0                   /* becomes li a0, 0x7f0 */
    CHECK(7, a0, 0x7f0)

    /* 6: an instruction becomes a taken branch, over a store that must not
     * happen, and a divide in progress just before the FENCE.I. */
    la      t0, 7f
    la      s2, marker
    lw      t1, 16(s0)              /* beq x0, x0, +8 */
    li      a3, 1000
    li      a4, 7
    sw      t1, 0(t0)
    div     a5, a3, a4
    fence.i
7:  nop
    sw      a5, 0(s2)
    lw      a0, 0(s2)
    CHECK(8, a0, 0)
    CHECK(9, a5, 142)

    /* 7: two rewrites of the same instruction; the last one counts. */
    la      t0, 8f
    lw      t1, 0(s0)               /* li a0, 11 */
    lw      t2, 12(s0)              /* li a0, 42 */
    sw      t1, 0(t0)
    sw      t2, 0(t0)
    fence.i
8:  li      a0, 1
    CHECK(10, a0, 42)

    /* 8: a FENCE.I that is itself just written, followed by another one. */
    la      t0, 9f
    lw      t1, 20(s0)              /* fence.i */
    lw      t2, 0(s0)               /* li a0, 11 */
    sw      t1, 0(t0)
    sw      t2, 8(t0)
    fence.i
9:  nop
    fence.i
    li      a0, 1
    CHECK(11, a0, 11)

    PROGRAM_END

    .text
function:
    li      a0, 41
    ret

    /* Instructions to copy; never executed here. */
    .data
    .balign 4
new_code:
    li      a0, 11
    addi    a0, a0, 100
    addi    a0, a0, 0
    li      a0, 42
    beq     x0, x0, . + 8
    fence.i
marker:
    .word   0
