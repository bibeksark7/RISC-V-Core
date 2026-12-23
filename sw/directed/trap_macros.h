/*
 * A trap handler and checks for the directed programs that cause exceptions.
 * Included after test_macros.h; TRAP_HANDLER goes behind the program's code.
 *
 * The handler copies the trap CSRs to registers and continues at the address in
 * s10, so an exception can be anywhere, also at an address where nothing can be
 * fetched. If s9 is not 0, it continues behind the instruction instead and
 * clears s9.
 *
 * Registers: s2 mcause, s3 mepc, s4 mtval, s5 mstatus, s6 number of traps,
 * s9 and s10 as above, a6 and a7 expected mepc and mtval, t5 and t6 temporary.
 */
#ifndef DIRECTED_TRAP_MACROS_H
#define DIRECTED_TRAP_MACROS_H

    .macro TRAP_HANDLER
    .balign 4
trap_handler:
    csrr    s2, mcause
    csrr    s3, mepc
    csrr    s4, mtval
    csrr    s5, mstatus
    addi    s6, s6, 1
    beqz    s9, 1f
    li      s9, 0
    addi    t5, s3, 4
    csrw    mepc, t5
    mret
1:  csrw    mepc, s10
    mret
    .endm

    .macro USE_TRAP_HANDLER
    la      t5, trap_handler
    csrw    mtvec, t5
    li      s9, 0
    .endm

    /* reg must be equal to expected (a register). */
    .macro CHECK_EQUAL number, reg, expected
    li      s11, \number
    bne     \reg, \expected, failed
    .endm

    /* Exactly one trap happened since s6 was cleared, with this cause and the
     * mepc and mtval in a6 and a7. */
    .macro CHECK_TRAP number, cause
    CHECK(\number, s6, 1)
    CHECK(\number, s2, \cause)
    CHECK_EQUAL \number, s3, a6
    CHECK_EQUAL \number, s4, a7
    .endm

    /* The instruction traps with this cause; a7 holds the mtval it must give.
     * rd of the instruction, if it has one, must be a5, which keeps its value. */
    .macro TRAPS number, cause, insn:vararg
    la      s10, 88f
    la      a6, 87f
    li      a5, 0x5a5a5a5a
    li      s6, 0
87: \insn
    li      s6, 100                 /* must not be executed */
88: CHECK_TRAP \number, \cause
    CHECK(\number, a5, 0x5a5a5a5a)
    .endm

#endif
