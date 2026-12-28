/*
 * Startup for the benchmarks. As sw/common/crt0.S, and it also sets the thread pointer:
 * the C library keeps errno in thread-local storage.
 *
 * main() keeps its name, because the compiler treats a function of that name differently.
 * Its result goes to bench_exit().
 */

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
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
