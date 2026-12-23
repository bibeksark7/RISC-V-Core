/*
 * Precise exceptions (verification plan TRAP-3): every kind of exception, with
 * every kind of instruction just before it and just after it.
 *
 * For each combination the program checks that the instruction before the
 * exception has its full effect, that the exception is taken once with the right
 * mcause, mepc and mtval, and that no instruction behind it has any effect: no
 * register, memory word or CSR changes, no branch is taken and no second trap
 * happens. A multiply at the start of the handler and a divide at the end check
 * that nothing is left of a dropped one.
 *
 * With slow data memory the load or store before the exception is still waiting
 * in WB, so the exception waits in MEM while the instructions behind it work in
 * EX and ID, a divide included.
 *
 * Memory words at s0: 0 a value to load; 4 written by the store before; 8 must
 * keep its value. Registers: a0 result of the instruction before; a2 must keep
 * its value; a3, a4 operands; t0, t1, t2 expected a0, word 4 and mscratch;
 * t3 = a3 * a3.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define RAM_END 0x81000000 /* RAM_BASE + 16 MiB, the harness default */
#define LOADED 0x12345678
#define KEPT 0x77
#define FLAG 0x55 /* mscratch before each case */

    .macro BEFORE kind
    .ifc \kind, load
    li      t0, LOADED
    .endif
    .ifc \kind, store
    li      t1, 1000
    .endif
    .ifc \kind, div
    li      t0, 142
    .endif
    .ifc \kind, mul
    li      t0, 7000
    .endif
    .ifc \kind, csr
    li      t0, FLAG
    li      t2, 1000
    .endif
    .ifc \kind, ecall
    li      s9, 1
    .endif
    .endm

    .macro BEFORE_INSN kind
    .ifc \kind, load
    lw      a0, 0(s0)
    .endif
    .ifc \kind, store
    sw      a3, 4(s0)
    .endif
    .ifc \kind, div
    div     a0, a3, a4
    .endif
    .ifc \kind, mul
    mul     a0, a3, a4
    .endif
    .ifc \kind, branch
    beq     x0, x0, 87f
    addi    a2, a2, 1
    .endif
    .ifc \kind, csr
    csrrw   a0, mscratch, a3
    .endif
    .ifc \kind, ecall
    ecall
    .endif
    .endm

    /* Sets the cause in a1, a6 (mepc) and a7 (mtval), and what the exception
     * needs. */
    .macro EXCEPTION kind
    la      a6, 87f
    .ifc \kind, jump_misaligned
    li      a1, 0
    addi    a7, a6, 14
    .endif
    .ifc \kind, branch_misaligned
    li      a1, 0
    addi    a7, a6, 14
    .endif
    .ifc \kind, fetch_fault
    li      a1, 1
    li      a5, RAM_END
    mv      a6, a5
    mv      a7, a5
    .endif
    .ifc \kind, illegal
    li      a1, 2
    li      a7, 0x7c0027f3
    .endif
    .ifc \kind, ebreak
    li      a1, 3
    mv      a7, a6
    .endif
    .ifc \kind, load_misaligned
    li      a1, 4
    addi    a7, s0, 2
    .endif
    .ifc \kind, load_fault
    li      a1, 5
    li      a7, RAM_END
    .endif
    .ifc \kind, store_misaligned
    li      a1, 6
    addi    a7, s0, 9
    .endif
    .ifc \kind, store_fault
    li      a1, 7
    li      a7, RAM_END
    .endif
    .ifc \kind, ecall
    li      a1, 11
    li      a7, 0
    .endif
    .endm

    .macro EXCEPTION_INSN kind
    .ifc \kind, jump_misaligned
    jal     a2, . + 14
    .endif
    .ifc \kind, branch_misaligned
    bne     a3, a4, . + 14
    .endif
    .ifc \kind, fetch_fault
    jr      a5
    .endif
    .ifc \kind, illegal
    .word   0x7c0027f3
    .endif
    .ifc \kind, ebreak
    ebreak
    .endif
    .ifc \kind, load_misaligned
    lw      a2, 0(a7)
    .endif
    .ifc \kind, load_fault
    lw      a2, 0(a7)
    .endif
    .ifc \kind, store_misaligned
    sh      a3, 0(a7)
    .endif
    .ifc \kind, store_fault
    sw      a3, 0(a7)
    .endif
    .ifc \kind, ecall
    ecall
    .endif
    .endm

    .macro AFTER_INSN kind
    .ifc \kind, load
    lw      a2, 0(s0)
    .endif
    .ifc \kind, store
    sw      a3, 8(s0)
    .endif
    .ifc \kind, div
    div     a2, a3, a4
    .endif
    .ifc \kind, mul
    mul     a2, a3, a4
    .endif
    .ifc \kind, branch
    beq     x0, x0, not_dropped
    .endif
    .ifc \kind, csr
    csrw    mscratch, a4
    .endif
    .ifc \kind, ecall
    ecall
    .endif
    .endm

    .set case_number, 0

    .macro CASE before, exception, after
    .set case_number, case_number + 1
    li      s11, case_number
    jal     s8, set_up
    BEFORE  \before
    EXCEPTION \exception
    la      s10, 88f
    BEFORE_INSN \before
87: EXCEPTION_INSN \exception
    AFTER_INSN \after
    /* Two more, whatever comes first. */
    sw      a3, 8(s0)
    addi    a2, a2, 1
    j       not_dropped
88: li      t4, 1                   /* number of traps */
    .ifc \before, ecall
    li      t4, 2
    .endif
    jal     s8, check
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER
    la      t0, multiply_first
    csrw    mtvec, t0
    la      s0, words
    li      a3, 1000
    li      a4, 7
    li      t3, 1000 * 1000

    .irp exception, jump_misaligned, branch_misaligned, fetch_fault, illegal, ebreak, \
        load_misaligned, load_fault, store_misaligned, store_fault, ecall
    .irp before, none, load, store, div, mul, branch, csr, ecall
    .irp after, load, store, div, mul, branch, csr, ecall
    CASE    \before, \exception, \after
    .endr
    .endr
    .endr

    /* The program must have made every combination. */
    li      a0, case_number
    CHECK(1000, a0, 560)

    PROGRAM_END

    .text
    TRAP_HANDLER

    /* The first instruction of the handler is a multiply, so that the result of a
     * dropped one that is still in the unit would be taken for its own. */
    .balign 4
multiply_first:
    mul     t5, a3, a3
    bne     t5, t3, not_dropped
    j       trap_handler

    /* An instruction behind an exception was executed. */
not_dropped:
    j       failed

set_up:
    li      a0, 0
    li      a2, KEPT
    sw      x0, 4(s0)
    li      t0, KEPT + 1
    sw      t0, 8(s0)
    li      t0, FLAG
    csrw    mscratch, t0
    li      s6, 0
    li      t0, 0
    li      t1, 0
    li      t2, FLAG
    jr      s8

check:
    bne     s6, t4, not_dropped
    bne     s2, a1, not_dropped
    bne     s3, a6, not_dropped
    bne     s4, a7, not_dropped
    bne     a0, t0, not_dropped
    li      t5, KEPT
    bne     a2, t5, not_dropped
    lw      t5, 4(s0)
    bne     t5, t1, not_dropped
    lw      t5, 8(s0)
    li      t6, KEPT + 1
    bne     t5, t6, not_dropped
    csrr    t5, mscratch
    bne     t5, t2, not_dropped
    csrr    t5, minstret            /* compared with Spike */
    li      t6, 13
    divu    t5, a3, t6
    li      t6, 76
    bne     t5, t6, not_dropped
    jr      s8

    .data
    .balign 4
words:
    .word   LOADED, 0, 0
