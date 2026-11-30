/*
 * HTIF console and exit. See htif.h.
 *
 * The syscall block uses the RISC-V proxy-kernel numbering (write = 64), which
 * Spike's front end services directly. Only the low 32 bits of `tohost` carry
 * a pointer on RV32; the high word stays zero.
 */
#include "htif.h"

#include <stdint.h>

#define SYS_WRITE 64
#define STDOUT_FD 1

volatile uint64_t tohost __attribute__((section(".tohost"), aligned(8)));
volatile uint64_t fromhost __attribute__((section(".tohost"), aligned(8)));

static volatile uint64_t syscall_block[8] __attribute__((aligned(64)));

static void htif_syscall(uint64_t num, uint64_t a0, uint64_t a1, uint64_t a2)
{
    syscall_block[0] = num;
    syscall_block[1] = a0;
    syscall_block[2] = a1;
    syscall_block[3] = a2;

    __asm__ volatile("fence" ::: "memory");
    tohost = (uint64_t)(uintptr_t)syscall_block;
    while (fromhost == 0) {
    }
    fromhost = 0;
    __asm__ volatile("fence" ::: "memory");
}

void htif_write(const char *buf, size_t len)
{
    htif_syscall(SYS_WRITE, STDOUT_FD, (uint64_t)(uintptr_t)buf, len);
}

void htif_puts(const char *s)
{
    size_t len = 0;
    while (s[len] != '\0') {
        len++;
    }
    htif_write(s, len);
}

void htif_exit(int code)
{
    __asm__ volatile("fence" ::: "memory");
    for (;;) {
        tohost = ((uint64_t)(uint32_t)code << 1) | 1u;
    }
}
