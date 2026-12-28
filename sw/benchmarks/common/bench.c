/*
 * Counters and console of the benchmarks (docs/spec.md, sections 5 and 6).
 *
 * At the end of a run this prints two lines for scripts/benchmarks.py:
 *
 *   bench: timed cycles=N instructions=N load_use=N muldiv=N fetch=N dmem=N jumps=N flushes=N
 *   bench: total cycles=0xH instructions=0xH
 *
 * The first is for the timed part. The second has mcycle and minstret since reset, read as
 * late as possible, so that the script can compare them with the counts of the simulator. It
 * always takes the same number of instructions, whatever the values are.
 */
#include "bench.h"

#include <stdbool.h>
#include <stdio.h>

#include "htif.h"

#define READ_CSR(name)                                       \
    __extension__({                                          \
        uint32_t value_;                                     \
        __asm__ volatile("csrr %0, " #name : "=r"(value_));  \
        value_;                                              \
    })

struct counters {
    uint32_t cycles, instructions;
    uint32_t load_use, muldiv, fetch, dmem, jumps, flushes;
};

static struct counters start, stop;
static int starts, stops;

/* mcycle is read last here and first in bench_stop(), to leave out the other reads. */
void bench_start(void)
{
    starts++;
    start.load_use = READ_CSR(mhpmcounter3);
    start.muldiv = READ_CSR(mhpmcounter4);
    start.fetch = READ_CSR(mhpmcounter5);
    start.dmem = READ_CSR(mhpmcounter6);
    start.jumps = READ_CSR(mhpmcounter7);
    start.flushes = READ_CSR(mhpmcounter8);
    start.instructions = READ_CSR(minstret);
    start.cycles = READ_CSR(mcycle);
}

void bench_stop(void)
{
    stop.cycles = READ_CSR(mcycle);
    stop.instructions = READ_CSR(minstret);
    stop.load_use = READ_CSR(mhpmcounter3);
    stop.muldiv = READ_CSR(mhpmcounter4);
    stop.fetch = READ_CSR(mhpmcounter5);
    stop.dmem = READ_CSR(mhpmcounter6);
    stop.jumps = READ_CSR(mhpmcounter7);
    stop.flushes = READ_CSR(mhpmcounter8);
    stops++;
}

uint32_t bench_cycles(void)
{
    return stop.cycles - start.cycles;
}

/* ------------------------------------------------------------------ console */

static char line[128];
static size_t line_length;

static void flush_line(void)
{
    if (line_length != 0) {
        htif_write(line, line_length);
        line_length = 0;
    }
}

static int put(char c, FILE *file)
{
    (void)file;
    line[line_length++] = c;
    if (c == '\n' || line_length == sizeof line) {
        flush_line();
    }
    return (unsigned char)c;
}

static FILE console = FDEV_SETUP_STREAM(put, NULL, NULL, _FDEV_SETUP_WRITE);
FILE *const stdout = &console;

/* --------------------------------------------------------------- end of run */

/* For exit(), which some benchmarks call when a check of theirs fails. */
__attribute__((noreturn)) void _exit(int status);

void _exit(int status)
{
    flush_line();
    htif_puts("bench: ERROR the program called exit()\n");
    htif_exit(status == 0 ? 101 : status);
}

static void hex(char *digits, uint32_t value)
{
    for (int i = 7; i >= 0; i--) {
        digits[i] = "0123456789abcdef"[value & 15];
        value >>= 4;
    }
}

void bench_exit(int result)
{
    static char total[] = "bench: total cycles=0x........ instructions=0x........\n";
    bool usable = starts == 1 && stops == 1;

    printf("bench: timed cycles=%lu instructions=%lu load_use=%lu muldiv=%lu fetch=%lu dmem=%lu "
           "jumps=%lu flushes=%lu\n",
           (unsigned long)bench_cycles(), (unsigned long)(stop.instructions - start.instructions),
           (unsigned long)(stop.load_use - start.load_use), (unsigned long)(stop.muldiv - start.muldiv),
           (unsigned long)(stop.fetch - start.fetch), (unsigned long)(stop.dmem - start.dmem),
           (unsigned long)(stop.jumps - start.jumps), (unsigned long)(stop.flushes - start.flushes));
    flush_line();

    /* Only the low halves are read, so the counters must not have passed 2^32. */
    if (READ_CSR(mcycleh) != 0) {
        usable = false;
    }
    if (!usable) {
        htif_puts("bench: ERROR no single timed part, or more than 2^32 cycles\n");
        htif_exit(100);
    }

    const uint32_t instructions = READ_CSR(minstret);
    const uint32_t cycles = READ_CSR(mcycle);
    hex(&total[22], cycles);
    hex(&total[46], instructions);
    htif_write(total, sizeof total - 1);
    htif_exit(result);
}
