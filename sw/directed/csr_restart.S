/*
 * CSR instructions restart the instructions behind them (verification plan
 * PIPE-5): these see every effect of the CSR write and the value that was read,
 * and none of them is executed twice. mhpmcounter8 counts the restarts.
 */
#include "test_macros.h"
#include "trap_macros.h"

    /* The register that a CSR instruction writes, read 0 to 3 instructions
     * later, as the first and as the second operand. */
    .macro READ_BACK number, gap
    li      a0, 100 + \gap
    li      t4, 0
    csrw    mscratch, a0
    li      a1, 0
    csrr    a1, mscratch
    .rept \gap
    addi    t4, t4, 1               /* once, not twice */
    .endr
    sub     a2, a1, x0
    CHECK(\number, a2, 100 + \gap)
    CHECK(\number + 1, t4, \gap)
    li      a1, 0
    csrrsi  a1, mscratch, 0
    .rept \gap
    addi    t4, t4, 1
    .endr
    sub     a2, x0, a1
    CHECK(\number + 2, a2, -(100 + \gap))
    CHECK(\number + 3, t4, 2 * \gap)
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER

    READ_BACK 10, 0
    READ_BACK 20, 1
    READ_BACK 30, 2
    READ_BACK 40, 3

    /* CSR instructions in a row on the same CSR, each using the result of the one
     * before. */
    li      a0, 0x100
    csrw    mscratch, a0
    csrrsi  a0, mscratch, 1
    csrrs   a0, mscratch, a0
    csrrw   a0, mscratch, a0
    csrrci  a1, mscratch, 1
    csrr    a2, mscratch
    CHECK(50, a0, 0x101)
    CHECK(51, a1, 0x101)
    CHECK(52, a2, 0x100)
    /* rd = rs1: a swap. */
    li      a0, 0x222
    csrrw   a0, mscratch, a0
    csrr    a1, mscratch
    CHECK(53, a0, 0x100)
    CHECK(54, a1, 0x222)

    /* The operand comes from the instruction just before: ALU, load, divide. */
    addi    a0, x0, 0x33
    csrw    mscratch, a0
    csrr    a1, mscratch
    CHECK(55, a1, 0x33)
    la      t0, word
    lw      a0, 0(t0)
    csrw    mscratch, a0
    csrr    a1, mscratch
    CHECK(56, a1, 0x4444)
    li      a2, 99
    li      a3, 9
    div     a0, a2, a3
    csrw    mscratch, a0
    csrr    a1, mscratch
    CHECK(57, a1, 11)

    /* What a CSR read gives is used at once by a store, a load, a branch, a jump,
     * a multiply and a divide. */
    csrw    mscratch, t0
    csrr    a0, mscratch
    lw      a1, 0(a0)
    CHECK(60, a1, 0x4444)
    csrr    a0, mscratch
    sw      a0, 4(a0)
    lw      a1, 4(t0)
    CHECK_EQUAL 61, a1, t0
    csrr    a0, mscratch
    bne     a0, t0, failed
    la      a2, 1f
    csrw    mscratch, a2
    li      a3, 0
    csrr    a0, mscratch
    jr      a0
    li      a3, 1
1:  CHECK(62, a3, 0)
    li      a2, 12
    csrw    mscratch, a2
    csrr    a0, mscratch
    mul     a1, a0, a0
    CHECK(63, a1, 144)
    csrr    a0, mscratch
    div     a1, a1, a0
    CHECK(64, a1, 12)

    /* mtvec: a trap in the next instruction uses the new address. */
    la      t0, second_handler
    li      a0, 0
    csrw    mtvec, t0
    ecall
    CHECK(70, a0, 1)
    la      t0, trap_handler
    li      s9, 1
    li      s6, 0
    csrw    mtvec, t0
    ebreak
    CHECK(71, a0, 1)
    CHECK(72, s6, 1)

    /* Behind a store and a load that are still waiting. */
    la      t0, word
    li      a0, 0x777
    sw      a0, 4(t0)
    lw      a1, 4(t0)
    csrrw   a2, mscratch, a0
    csrr    a3, mscratch
    CHECK(73, a1, 0x777)
    CHECK(74, a2, 12)
    CHECK(75, a3, 0x777)

    /* Restarts: the first read of the counter counts too. */
    csrr    a0, mhpmcounter8
    csrw    mscratch, x0
    csrr    a1, mscratch
    csrrwi  a1, mscratch, 3
    csrrsi  a1, mscratch, 4
    csrrci  a1, mscratch, 1
    addi    a2, a1, 0
    csrr    a1, mhpmcounter8
    sub     a1, a1, a0
    CHECK(80, a1, 6)
    CHECK(81, a2, 7)

    PROGRAM_END

    .text
    TRAP_HANDLER

    .balign 4
second_handler:
    addi    a0, a0, 1
    csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0
    mret

    .data
    .balign 4
word:
    .word   0x4444, 0
