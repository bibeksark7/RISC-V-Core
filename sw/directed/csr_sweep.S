/*
 * CSR map sweep (verification plan CSR-1). Spike checks every value and every
 * trap; the program only provides the accesses and counts the traps.
 *
 * 1. Every one of the 4096 addresses is read, and then accessed by a CSRRS whose
 *    source register is not x0 but holds 0. That is a write, so it traps on a
 *    read-only CSR, but it does not change the value of any other.
 * 2. Every CSR that exists and can be written is written with all ones, zero,
 *    two alternating patterns and RANDOM_PATTERNS random ones, with each of
 *    CSRRW, CSRRS and CSRRC, and read back after each write. The immediate forms
 *    follow. The random numbers come from a 32-bit xorshift generator that starts
 *    at SEED and continues from one CSR to the next.
 */
#include "test_macros.h"

#define SEED 0x2f6e2b1
#define RANDOM_PATTERNS 12
#define PATTERNS (4 + RANDOM_PATTERNS)

/* From spec section 4: 113 CSRs exist, 5 of them read-only by address. */
#define EXISTING 113
#define READ_ONLY 5

    .macro WRITE_AND_READ address
    mv      s1, x0                  /* pattern number */
1:  jal     s8, next_pattern        /* to a0 */
    csrrw   a1, \address, a0
    csrr    a2, \address
    jal     s8, next_pattern
    csrrs   a1, \address, a0
    csrr    a2, \address
    jal     s8, next_pattern
    csrrc   a1, \address, a0
    csrr    a2, \address
    addi    s1, s1, 1
    li      t0, PATTERNS
    blt     s1, t0, 1b
    csrrwi  a1, \address, 0x15
    csrrsi  a1, \address, 0x0a
    csrrci  a1, \address, 0x11
    csrrsi  a1, \address, 0
    csrrci  a1, \address, 0
    csrr    a2, \address
    .endm

    PROGRAM_START
    la      t0, skip
    csrw    mtvec, t0

    /* ---------------------------------------------- 1: every address */
    li      s6, 0
    .set address, 0
    .rept 4096
    .word   0x00002573 | (address << 20)    /* csrr a0, address */
    .set address, address + 1
    .endr
    CHECK(1, s6, 4096 - EXISTING)

    li      s6, 0
    li      a1, 0
    .set address, 0
    .rept 4096
    .word   0x0005a573 | (address << 20)    /* csrrs a0, address, a1 */
    .set address, address + 1
    .endr
    CHECK(2, s6, 4096 - EXISTING + READ_ONLY)

    /* --------------------------------------------------- 2: patterns */
    li      s0, SEED
    .irp address, 0x300, 0x301, 0x304, 0x305, 0x310, 0x320, 0x340, 0x341, 0x342, 0x343, 0x344, \
        0x7a0, 0x7a1, 0x7a2, 0x7a3, 0x7a4, 0x7a8, 0xb00, 0xb02, 0xb80, 0xb82
    WRITE_AND_READ \address
    .endr
    .altmacro
    .set number, 3
    .rept 29
    WRITE_AND_READ %(0x320 + number)
    WRITE_AND_READ %(0xb00 + number)
    WRITE_AND_READ %(0xb80 + number)
    .set number, number + 1
    .endr
    .noaltmacro

    la      t0, unexpected_trap
    csrw    mtvec, t0
    PROGRAM_END

    .text
    /* a0 = pattern number s1; for the three writes of one pass, the fixed
     * patterns 0 to 3 are the same and the random ones differ. */
next_pattern:
    li      t0, 4
    bge     s1, t0, 1f
    slli    t0, s1, 2
    la      t1, fixed
    add     t0, t0, t1
    lw      a0, 0(t0)
    jr      s8
1:  slli    t0, s0, 13
    xor     s0, s0, t0
    srli    t0, s0, 17
    xor     s0, s0, t0
    slli    t0, s0, 5
    xor     s0, s0, t0
    mv      a0, s0
    jr      s8

    /* Counts the trap and continues behind the instruction. */
    .balign 4
skip:
    csrr    t0, mepc
    addi    t0, t0, 4
    csrw    mepc, t0
    addi    s6, s6, 1
    mret

    .data
    .balign 4
fixed:
    .word   0xffffffff, 0, 0x55555555, 0xaaaaaaaa
