/*
 * Where a benchmark prints and how it ends. console_htif.c does this through the host-target
 * interface, for the simulation of the core (docs/spec.md, section 6), and sw/soc/console_soc.c
 * through the UART and the board outputs of the system on chip (section 2.7).
 */
#ifndef CONSOLE_H
#define CONSOLE_H

#include <stddef.h>
#include <stdint.h>

void console_write(const char *text, size_t length);

/* End the run. A code of 0 means pass; a board then shows the result, otherwise the code. */
__attribute__((noreturn)) void console_end(int code, uint32_t result);

#endif
