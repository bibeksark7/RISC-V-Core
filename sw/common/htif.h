/*
 * Host-target interface (HTIF) console and exit for bare-metal programs.
 *
 * The host (Spike's front end, and later the core's test harness) watches the
 * 64-bit `tohost` word. Writing a pointer to a syscall block asks the host to
 * perform the call; writing (code << 1) | 1 ends the run with that exit code.
 */
#ifndef HTIF_H
#define HTIF_H

#include <stddef.h>

/* Write `len` bytes to the host console. */
void htif_write(const char *buf, size_t len);

/* Write a NUL-terminated string to the host console. */
void htif_puts(const char *s);

/* End the run. An exit code of 0 means pass. */
__attribute__((noreturn)) void htif_exit(int code);

#endif
