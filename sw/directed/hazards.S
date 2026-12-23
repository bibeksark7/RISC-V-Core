/*
 * Register dependences (verification plan PIPE-1, PIPE-2 and PIPE-4; random
 * programs with measured coverage follow in Phase 3).
 *
 * A producer writes a0, and a consumer reads it with 0 to 3 instructions in
 * between, so that the value comes from each forwarding path, from the register
 * file in the cycle of the write, and from the register file later. Every
 * producer is combined with every consumer. The register held STALE before, so a
 * wrong path gives a wrong result. Spike also checks every operand that is read.
 */
#include "test_macros.h"

#define STALE 0x0bad0bad

/* Every producer writes this value: the address of data. Each consumer gives a
 * result that depends on all of its bits. */
    .macro PRODUCE kind
    .ifc \kind, alu
    add     a0, s2, s3
    .endif
    .ifc \kind, lw
    lw      a0, 0(s4)
    .endif
    .ifc \kind, mul
    mul     a0, s5, s6
    .endif
    .ifc \kind, div
    divu    a0, s7, s8
    .endif
    .ifc \kind, csr
    csrrs   a0, mscratch, x0
    .endif
    .ifc \kind, jal
    jal     a0, . + 4               /* writes its own address + 4 */
    .endif
    .endm

    /* Reads a0 and leaves a result in a1. a2 holds a second operand. */
    .macro CONSUME kind
    .ifc \kind, rs1
    sub     a1, a0, a2
    .endif
    .ifc \kind, rs2
    sub     a1, a2, a0
    .endif
    .ifc \kind, both
    add     a1, a0, a0
    .endif
    .ifc \kind, load
    lw      a1, 4(a0)
    .endif
    .ifc \kind, store_address
    sw      a2, 8(a0)
    .endif
    .ifc \kind, store_data
    sw      a0, 8(s9)
    .endif
    .ifc \kind, branch_rs1
    beq     a0, s9, 78f
    addi    a1, a1, 1
    .endif
    .ifc \kind, branch_rs2
    bne     s9, a0, 78f
    addi    a1, a1, 1
    .endif
    .ifc \kind, mul
    mul     a1, a0, a2
    .endif
    .ifc \kind, div
    divu    a1, a0, a2
    .endif
    .ifc \kind, divisor
    remu    a1, a2, a0
    .endif
    .ifc \kind, csr
    csrrw   a1, mscratch, a0
    .endif
    .endm

    /* Between producer and consumer: instructions that need no stall. */
    .macro GAP count
    .rept \count
    addi    t4, t4, 1
    .endr
    .endm

    /* One case, run twice: with the pair as it is, and with the producer's result
     * settled in the register file. Both must give the same result; Spike checks
     * that it is the right one. */
    .macro PAIR producer, consumer, gap
    li      s11, 100 + \gap
    li      a1, 0
    li      a2, 0x01234567
    sw      x0, 8(s9)
    csrw    mscratch, s9
    li      a0, STALE
    PRODUCE \producer
    GAP     \gap
    CONSUME \consumer
78: lw      a3, 8(s9)
    mv      a4, a1
    csrr    a5, mscratch
    li      a1, 0
    sw      x0, 8(s9)
    csrw    mscratch, s9
    .rept 6
    nop
    .endr
    CONSUME \consumer
78: lw      a6, 8(s9)
    csrr    a7, mscratch
    bne     a4, a1, failed
    bne     a3, a6, failed
    bne     a5, a7, failed
    .endm

    .macro LOAD_CHECK number, op, offset, value
    li      a0, STALE
    \op     a0, \offset(s9)
    addi    a1, a0, 1
    CHECK(\number, a1, (\value) + 1)
    .endm

    PROGRAM_START
    la      s9, data
    la      s4, pointer
    srli    s2, s9, 1
    sub     s3, s9, s2
    srli    s5, s9, 4               /* data is aligned to 16 bytes */
    li      s6, 16
    mv      s7, s9
    li      s8, 1
    li      t4, 0

    .irp gap, 0, 1, 2, 3
    .irp producer, alu, lw, mul, div, csr
    .irp consumer, rs1, rs2, both, load, store_address, store_data, branch_rs1, branch_rs2, \
        mul, div, divisor, csr
    PAIR    \producer, \consumer, \gap
    .endr
    .endr
    /* JAL gives another value, so only consumers that do not use an address. */
    .irp consumer, rs1, rs2, both, store_data, mul, div, divisor, csr
    PAIR    jal, \consumer, \gap
    .endr
    .endr

    /* The youngest of several producers counts, also when an older one is slow. */
    lw      a0, 4(s9)
    div     a0, s9, s6
    addi    a0, x0, 1
    addi    a0, a0, 1
    addi    a0, a0, 1
    CHECK(1, a0, 3)
    addi    a0, x0, 5
    lw      a0, 4(s9)
    mv      a1, a0
    CHECK(2, a1, 0x5678)
    addi    a0, x0, 5
    mul     a0, a0, a0
    mv      a1, a0
    CHECK(3, a1, 25)

    /* Two producers for the two operands, in each pair of places. */
    li      a0, STALE
    li      a1, STALE
    addi    a0, x0, 40
    addi    a1, x0, 7
    sub     a2, a0, a1
    CHECK(4, a2, 33)
    lw      a0, 4(s9)
    lw      a1, 0(s4)
    sub     a2, a0, a1
    sub     a3, a0, s9
    CHECK(5, a0, 0x5678)
    li      s11, 6
    bne     a2, a3, failed
    addi    a0, x0, 40
    lw      a1, 4(s9)
    sub     a2, a1, a0
    CHECK(7, a2, 0x5678 - 40)

    /* x0 as destination: never forwarded. */
    addi    x0, s9, 1
    mv      a0, x0
    CHECK(8, a0, 0)
    lw      x0, 4(s9)
    add     a0, x0, x0
    CHECK(9, a0, 0)
    mul     x0, s9, s9
    add     a0, x0, x0
    CHECK(10, a0, 0)

    /* PIPE-2: every load size next to its dependent; a chain of loads; a load
     * that is the store data and the address of the next instructions. */
    li      a0, 0x8081f2f3
    sw      a0, 12(s9)
    LOAD_CHECK 20, lb, 12, -13
    LOAD_CHECK 21, lb, 15, -128
    LOAD_CHECK 22, lbu, 13, 0xf2
    LOAD_CHECK 23, lbu, 14, 0x81
    LOAD_CHECK 24, lh, 12, -3341
    LOAD_CHECK 25, lhu, 14, 0x8081
    LOAD_CHECK 26, lh, 14, -32639
    LOAD_CHECK 27, lw, 12, 0x8081f2f3
    la      a0, chain
    .rept 8
    lw      a0, 0(a0)
    .endr
    CHECK(28, a0, 0x600d)
    lw      a0, 0(s4)
    lw      a1, 4(a0)
    sw      a1, 8(a0)
    lw      a2, 8(a0)
    addi    a2, a2, 1
    CHECK(29, a2, 0x5679)
    li      a1, 0
    lw      a0, code_pointer        /* a load feeds a jump */
    jr      a0
    li      a1, 1
after_jump:
    CHECK(30, a1, 0)

    /* PIPE-4: chains of dependent multiplies, divides and ALU instructions. */
    li      a0, 3
    li      a1, 7
    mul     a2, a0, a1              /* 21 */
    mul     a2, a2, a2              /* 441 */
    addi    a2, a2, 9               /* 450 */
    div     a3, a2, a0              /* 150 */
    rem     a4, a3, a1              /* 3 */
    mul     a5, a4, a3              /* 450 */
    sub     a5, a5, a2              /* 0 */
    div     a5, a3, a5              /* by zero: -1 */
    add     a5, a5, a4              /* 2 */
    CHECK(40, a5, 2)
    /* Results that nothing waits for, in the order multiply, divide, ALU. */
    li      a2, 0
    mul     a2, a0, a1
    div     a3, a1, a0
    addi    a4, x0, 1
    mul     a5, a1, a1
    CHECK(41, a2, 21)
    CHECK(42, a3, 2)
    CHECK(43, a4, 1)
    CHECK(44, a5, 49)

    PROGRAM_END

    .data
    .balign 16
data:
    .word   data, 0x5678, 0, 0
pointer:
    .word   data
code_pointer:
    .word after_jump
chain:                              /* eight links */
    .word   chain + 16, 0x600d, chain + 20, chain + 4
    .word   chain + 28, chain + 24, chain + 12, chain + 8
