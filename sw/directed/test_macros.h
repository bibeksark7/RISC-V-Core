/*
 * Shared parts of the directed test programs.
 *
 * A program starts with PROGRAM_START and ends with PROGRAM_END. In between,
 * CHECK compares a register with the value it must have. Every check has a
 * number: a wrong value ends the program with that number as its exit code, and
 * a program that reaches its end exits with code 0. The harness compares every
 * instruction with Spike as well, so a check mostly guards against an error
 * that the core and the test's stimulus share.
 *
 * Registers: s11 holds the number of the current check; t6 is used by CHECK.
 */
#ifndef DIRECTED_TEST_MACROS_H
#define DIRECTED_TEST_MACROS_H

#define PROGRAM_START                                                          \
    .section .text.init, "ax", @progbits;                                      \
    .globl _start;                                                             \
_start:                                                                        \
    la      t0, unexpected_trap;                                               \
    csrw    mtvec, t0

/* reg must hold value. */
#define CHECK(number, reg, value)                                              \
    li      s11, number;                                                       \
    li      t6, value;                                                         \
    bne     reg, t6, failed

#define PROGRAM_END                                                            \
    li      s11, 0;                                                            \
    j       failed;                                                            \
    /* A trap that no test expects: exit code 1000. */                         \
    .balign 4;                                                                 \
unexpected_trap:                                                               \
    li      s11, 1000;                                                         \
failed:                                                                        \
    slli    s11, s11, 1;                                                       \
    ori     s11, s11, 1;                                                       \
    la      t6, tohost;                                                        \
    sw      s11, 0(t6);                                                        \
1:  j       1b;                                                                \
    .section .tohost, "aw", @progbits;                                         \
    .balign 64;                                                                \
    .globl tohost;                                                             \
tohost:                                                                        \
    .dword  0;                                                                 \
    .globl fromhost;                                                           \
fromhost:                                                                      \
    .dword  0

#endif
