/*
 * Startup for the benchmarks. As sw/common/crt0.S, and it also sets the thread pointer:
 * the C library keeps errno in thread-local storage.
 *
 * main() keeps its name, because the compiler treats a function of that name differently.
 * Its result goes to bench_exit().
 *
 * For the system on chip (SOC defined) it also turns on the LED for a running program, and copies
 * .data from the copy that the program never writes. The RAM is loaded only when the FPGA is
 * configured, so without this a second run would start with the variables of the first one.
 */
#ifdef SOC
#include "soc.h"
#endif

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
#ifdef SOC
    li      t0, BOARD_OUTPUT_BASE
    li      t1, LED_RUNNING
    sw      t1, 0(t0)

    /* A word at a time; the linker script aligns both copies. */
    la      t0, __data_copy
    la      t1, __data_start
    la      t2, __data_end
5:
    bgeu    t1, t2, 6f
    lw      t3, 0(t0)
    sw      t3, 0(t1)
    addi    t0, t0, 4
    addi    t1, t1, 4
    j       5b
6:
#endif
    la      sp, __stack_top
    la      tp, __tls_base

    /* Clear .bss and the thread-local variables, a word at a time. */
    la      t0, __bss_start
    la      t1, __bss_end
1:
    bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    li      a0, 0
    li      a1, 0
    call    main
    call    bench_exit
3:
    j       3b
