/*
 * Co-simulation test program for rule S1 with a nonzero mcycle high half
 * (verification plan INF-6). tb/harness/stub/make_seq.py turns the built ELF
 * into the stub's replay sequence.
 *
 * The sequence generator's mcycle grows by 5 per record and Spike's by 1 per
 * instruction, so the core's counter crosses a multiple of 2^32 before
 * Spike's does. At the reads marked (*) the two high halves differ, and the
 * core's value reaches Spike only if rule S1 sets all 64 bits:
 *   - from the generator's start value 0x00000000_ffffff00: high half 1 on
 *     the core, 0 on Spike;
 *   - from 0x7fffffff_fffffff0, set by software: high half 0x80000000 on the
 *     core, 0x7fffffff on Spike, so every bit of the high half differs.
 * Between them, the high half is read, set and written with the other CSR
 * instruction forms.
 */

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    .rept   56
    nop
    .endr
    csrr    x5, mcycleh             /* (*) 1 */
    csrr    x6, mcycle
    li      x7, 0x100
    csrrs   x8, mcycleh, x7         /* reads 1, writes 0x101 */
    csrr    x9, mcycleh             /* 0x101 */

    li      x10, 0x7fffffff
    csrw    mcycleh, x10
    li      x11, -16
    csrw    mcycle, x11
    .rept   4
    nop
    .endr
    csrr    x12, mcycleh            /* (*) 0x80000000 */

    /* HTIF exit with code 0. */
    la      x13, tohost
    li      x14, 1
    sw      x14, 0(x13)
1:
    j       1b

    .section .tohost, "aw", @progbits
    .align  6
    .globl  tohost
tohost:
    .dword  0
    .globl  fromhost
fromhost:
    .dword  0
