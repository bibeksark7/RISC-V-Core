/*
 * Bare-metal startup for RV32 programs.
 *
 * Sets up the global pointer and stack, clears .bss, calls main(), and
 * reports main's return value through htif_exit(). Machine mode only;
 * no trap handler is installed yet.
 */

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
    la      sp, __stack_top

    /* Clear .bss one word at a time (both bounds are 4-byte aligned). */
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
    call    htif_exit

    /* htif_exit does not return; stay here if it ever does. */
3:
    j       3b
