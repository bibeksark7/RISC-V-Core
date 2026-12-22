/*
 * Test program for the stub core (tb/harness/stub/stub_core.sv).
 *
 * Straight-line code that exercises what the harness must handle without a
 * real core: ALU results, stores and loads of every size, the HTIF write
 * syscall (console output, then a poll of fromhost) and the HTIF exit.
 * tb/harness/stub/make_seq.py turns the built ELF into the stub's replay
 * sequence and the expected RVFI trace.
 *
 * Build-time variants:
 *   EXIT_CODE=<n>   exit code (default 0)
 *   BAD_DEVICE      write a nonzero tohost high word before the low word
 *                   (an HTIF device command, which the harness rejects)
 *   BAD_SYSCALL     use syscall number 93 instead of write (64)
 *   HUGE_LEN        write length 2^64 - 8 (the buffer end wraps past 2^64)
 *   BUS_ERROR       store to an address below RAM
 *   LOOP            loop forever after the console output (no exit)
 */

#ifndef EXIT_CODE
#define EXIT_CODE 0
#endif

#define MSG_LEN 8

#ifdef BAD_SYSCALL
#define SYSCALL_NUM 93
#else
#define SYSCALL_NUM 64
#endif

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    /* ALU results. */
    li      x5, 0x12345678
    addi    x6, x5, -1
    add     x7, x5, x6
    sub     x8, x7, x5
    xori    x9, x8, 0x55

    /* A store and a load of every size; the loads read back the stores. */
    la      x10, scratch
    sw      x5, 0(x10)
    sh      x6, 4(x10)
    sb      x7, 7(x10)
    lw      x11, 0(x10)
    lh      x12, 4(x10)
    lhu     x13, 4(x10)
    lb      x14, 7(x10)
    lbu     x15, 7(x10)

#ifdef BUS_ERROR
    li      x16, 0x7ffffff0
    sw      x5, 0(x16)
#endif

    /* HTIF write(1, msg, len): fill the syscall block, then write tohost. */
    la      x16, sysblk
    li      x17, SYSCALL_NUM
    sw      x17, 0(x16)
    sw      x0, 4(x16)
    li      x17, 1
    sw      x17, 8(x16)
    sw      x0, 12(x16)
    la      x17, msg
    sw      x17, 16(x16)
    sw      x0, 20(x16)
#ifdef HUGE_LEN
    li      x17, -8
    sw      x17, 24(x16)
    li      x17, -1
    sw      x17, 28(x16)
#else
    li      x17, MSG_LEN
    sw      x17, 24(x16)
    sw      x0, 28(x16)
#endif
    la      x18, tohost

#ifdef BAD_DEVICE
    li      x17, 1
    sw      x17, 4(x18)
    sw      x17, 0(x18)
#endif

    sw      x16, 0(x18)

    /* The host has answered by the time this load is issued. */
    la      x19, fromhost
    lw      x20, 0(x19)
    sw      x0, 0(x19)

#ifdef LOOP
1:
    j       1b
#endif

    li      x21, (EXIT_CODE << 1) | 1
    sw      x21, 0(x18)
2:
    j       2b

    .section .tohost, "aw", @progbits
    .align  6
    .globl  tohost
tohost:
    .dword  0
    .globl  fromhost
fromhost:
    .dword  0

    .data
    .align  6
sysblk:
    .zero   64
scratch:
    .zero   16
msg:
    .ascii  "stub ok\n"
msg_end:
    .if     msg_end - msg != MSG_LEN
    .error  "MSG_LEN does not match the message"
    .endif
