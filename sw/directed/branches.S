/*
 * Branches and jumps (verification plan PIPE-3; random programs with measured
 * coverage follow in Phase 3).
 *
 * 1. Every branch type on every pair of corner values, compared with the result of
 *    SLT, SLTU or XOR, forward and backward. Instructions of the path that is not
 *    taken must have no effect.
 * 2. The operands come from the instruction just before: ALU, load, multiply.
 * 3. Jumps and branches next to each other, at their targets, and in front of
 *    instructions that would change state on the wrong path.
 */
#include "test_macros.h"

#define VALUES 7

    /* a3 = 1 if the branch must be taken. The path taken is recorded in a4. */
    .macro BRANCH number, op
    li      a4, 0
    \op     a0, a1, 1f
    addi    a4, a4, 1
    j       2f
    sw      s11, 0(s3)              /* never executed */
1:  addi    a4, a4, 2
2:  addi    t0, a3, 1
    CHECK_BRANCH \number
    /* Backward: the branch jumps to code in front of it. */
    li      a4, 0
    j       4f
3:  addi    a4, a4, 2
    j       5f
4:  \op     a0, a1, 3b
    addi    a4, a4, 1
5:  addi    t0, a3, 1
    CHECK_BRANCH \number + 10
    .endm

    .macro CHECK_BRANCH number
    li      s11, \number
    bne     a4, t0, failed
    .endm

    PROGRAM_START
    la      s3, marker

    /* --------------------------------------------- 1: every pair */
    la      s0, values
    li      s1, 0
outer_loop:
    li      s2, 0
inner_loop:
    slli    t0, s1, 2
    add     t0, t0, s0
    lw      a0, 0(t0)
    slli    t0, s2, 2
    add     t0, t0, s0
    lw      a1, 0(t0)
    xor     a3, a0, a1
    seqz    a3, a3
    BRANCH  1, beq
    xori    a3, a3, 1
    BRANCH  2, bne
    slt     a3, a0, a1
    BRANCH  3, blt
    xori    a3, a3, 1
    BRANCH  4, bge
    sltu    a3, a0, a1
    BRANCH  5, bltu
    xori    a3, a3, 1
    BRANCH  6, bgeu
    addi    s2, s2, 1
    li      t0, VALUES
    blt     s2, t0, inner_loop
    addi    s1, s1, 1
    blt     s1, t0, outer_loop

    /* ------------------------ 2: operands of the instruction before */
    li      s11, 30
    li      a0, 5
    li      a1, 6
    addi    a0, a0, 1
    bne     a0, a1, failed
    addi    a1, a1, 1
    beq     a0, a1, failed
    lw      a0, 4(s0)
    lw      a1, 4(s0)
    bne     a0, a1, failed
    li      a2, 3
    mul     a3, a2, a2
    li      a4, 9
    bne     a3, a4, failed
    mul     a3, a2, a2
    beq     a3, a2, failed
    /* A counted loop whose condition is computed just before the branch. */
    li      a0, 10
    li      a5, 0
1:  addi    a5, a5, 3
    addi    a0, a0, -1
    bgtz    a0, 1b
    CHECK(31, a5, 30)

    /* --------------------------------------- 3: jumps in sequence */
    /* A chain in which every target is the next jump. */
    li      a5, 0
    j       1f
    addi    a5, a5, 1
1:  beq     x0, x0, 3f
    addi    a5, a5, 1
2:  jal     ra, 4f
    addi    a5, a5, 1
3:  bne     s0, x0, 2b
    addi    a5, a5, 1
4:  la      t0, 5f
    jr      t0
    addi    a5, a5, 1
5:  CHECK(40, a5, 0)
    /* A taken branch right behind a taken branch: only the first counts. */
    li      a5, 0
    beq     x0, x0, 1f
    beq     x0, x0, 2f
    j       2f
1:  addi    a5, a5, 1
    j       3f
2:  addi    a5, a5, 100
3:  CHECK(41, a5, 1)
    /* A branch that is not taken, then one that is. */
    li      a5, 0
    bne     x0, x0, 2f
    beq     x0, x0, 1f
    addi    a5, a5, 100
1:  addi    a5, a5, 1
    j       3f
2:  addi    a5, a5, 100
3:  CHECK(42, a5, 1)
    /* A branch to the next instruction and one to itself plus 8. */
    li      a5, 0
    beq     x0, x0, . + 4
    addi    a5, a5, 1
    beq     x0, x0, . + 8
    addi    a5, a5, 100
    CHECK(43, a5, 1)
    /* Calls and returns; ra must be the address behind the call. */
    li      a5, 0
    la      s4, function
    jal     ra, function
    jalr    ra, 0(s4)
    jalr    ra, 4(s4)
    CHECK(44, a5, 10 + 10 + 9)
    /* JALR with rd = rs1: the target uses the old value. */
    la      a0, 1f
    jalr    a0, 0(a0)
    j       failed
1:  la      a1, 1b - 4
    li      s11, 45
    bne     a0, a1, failed

    /* The wrong path holds what would change state: a store, a divide, a CSR
     * write, a trap, FENCE.I, MRET and a jump. */
    li      a5, 0
    csrw    mscratch, x0
    .irp insn, "sw s0, 0(s3)", "div a5, s0, s0", "csrw mscratch, s0", "ecall", "fence.i", "mret", \
        "j failed", "lw a5, 0(s0)", ".word 0"
    li      s11, 50
    beq     x0, x0, 1f
    \insn
    \insn
1:
    .endr
    csrr    a0, mscratch
    CHECK(51, a0, 0)
    CHECK(52, a5, 0)
    lw      a0, 0(s3)
    CHECK(53, a0, 0)

    PROGRAM_END

    .text
    /* Adds 10 when entered at the start and 9 at the second instruction. */
function:
    addi    a5, a5, 1
    addi    a5, a5, 9
    ret

    .data
    .balign 4
values:
    .word   0, 1, -1, 0x7fffffff, 0x80000000, 0x80000001, 0x12345678
marker:
    .word   0
