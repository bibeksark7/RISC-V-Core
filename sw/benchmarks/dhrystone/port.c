/*
 * What the Dhrystone of riscv-tests needs from its environment.
 *
 * Its main program prints the final values of its variables, each with the value it should
 * have, through debug_printf(). In riscv-tests that function does nothing. The Makefile
 * renames it in the main program to dhrystone_log(), so scripts/benchmarks.py can compare
 * the values.
 */
#include <stdarg.h>
#include <stdio.h>

#include "bench.h"

void dhrystone_log(const char *format, ...);
void setStats(int enable);

void dhrystone_log(const char *format, ...)
{
    va_list args;
    va_start(args, format);
    vprintf(format, args);
    va_end(args);
}

/* Called with 1 just before the timer starts, and with 0 just after it stops. */
void setStats(int enable)
{
    if (enable) {
        bench_start();
    } else {
        bench_stop();
    }
}

#define RUNS 500 /* NUMBER_OF_RUNS in dhrystone.h, which this file cannot include */

/* DMIPS/MHz in thousandths: 1757 Dhrystones per second are 1 DMIPS. */
uint32_t bench_result(void)
{
    return (uint32_t)(RUNS * 1000000000ull / 1757 / bench_cycles());
}
