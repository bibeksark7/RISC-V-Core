/*
 * Reset values (verification plan CSR-2): the registers, then every CSR of spec
 * section 4, read before anything has written them and before any trap, and
 * compared in software. That includes the CSRs that co-simulation copies from the
 * core (rules S1 to S3), which nothing else checks.
 *
 * The counters have advanced a little when they are read. mcycle and the custom
 * counters must be below COUNT_BOUND, which is a limit for a value that was never
 * reset and not a latency. minstret is exact.
 */
#include "test_macros.h"

#define COUNT_BOUND 0x10000

    .macro RESET_VALUE number, address, value
    csrr    a0, \address
    CHECK(\number, a0, \value)
    .endm

    .macro RESET_COUNTER number, address
    csrr    a0, \address
    li      s11, \number
    li      t6, COUNT_BOUND
    bgeu    a0, t6, failed
    .endm

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    /* 31 branches retire before the first CSR is read. */
    .irp reg, x1, x2, x3, x4, x5, x6, x7, x8, x9, x10, x11, x12, x13, x14, x15, x16, \
        x17, x18, x19, x20, x21, x22, x23, x24, x25, x26, x27, x28, x29, x30, x31
    bnez    \reg, register_not_zero
    .endr
    csrr    a0, minstret
    CHECK(1, a0, 31)
    RESET_VALUE 2, minstreth, 0

    RESET_VALUE 10, mstatus, 0x1800
    RESET_VALUE 11, 0x310, 0        /* mstatush */
    RESET_VALUE 12, misa, 0x40001100
    RESET_VALUE 13, mie, 0
    RESET_VALUE 14, mtvec, 0
    RESET_VALUE 15, 0x320, 0        /* mcountinhibit */
    RESET_VALUE 16, mscratch, 0
    RESET_VALUE 17, mepc, 0
    RESET_VALUE 18, mcause, 0
    RESET_VALUE 19, mtval, 0
    RESET_VALUE 20, mip, 0
    RESET_VALUE 21, 0x7a0, 0        /* tselect, tdata1 to tdata3, tinfo */
    RESET_VALUE 22, 0x7a1, 0
    RESET_VALUE 23, 0x7a2, 0
    RESET_VALUE 24, 0x7a3, 0
    RESET_VALUE 25, 0x7a4, 0
    RESET_VALUE 26, 0x7a8, 0        /* mcontext */
    RESET_VALUE 27, mvendorid, 0
    RESET_VALUE 28, marchid, 0
    RESET_VALUE 29, mimpid, 0
    RESET_VALUE 30, mhartid, 0
    RESET_VALUE 31, 0xf15, 0        /* mconfigptr */

    RESET_COUNTER 40, mcycle
    RESET_VALUE 41, mcycleh, 0
    /* The six implemented counters and their event IDs, then the others. */
    .irp n, 3, 4, 5, 6, 7, 8
    RESET_COUNTER 100 + \n, mhpmcounter\n
    RESET_VALUE 200 + \n, mhpmcounter\n\()h, 0
    RESET_VALUE 300 + \n, mhpmevent\n, \n - 2
    .endr
    .irp n, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, \
        29, 30, 31
    RESET_VALUE 100 + \n, mhpmcounter\n, 0
    RESET_VALUE 200 + \n, mhpmcounter\n\()h, 0
    RESET_VALUE 300 + \n, mhpmevent\n, 0
    .endr
    j       done

register_not_zero:
    li      s11, 500
    j       failed

done:
    PROGRAM_END
