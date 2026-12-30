/*
 * CoreMark on this core: seeds and time. One tick is one clock cycle.
 *
 * CLOCK_HZ is only used to express cycles as seconds. No clock frequency is measured in a
 * simulation.
 */
#include "coremark.h"

#include "bench.h"

/* Volatile, so that the compiler cannot use the values. */
#if defined(VALIDATION_RUN)
volatile ee_s32 seed1_volatile = 0x3415;
volatile ee_s32 seed2_volatile = 0x3415;
volatile ee_s32 seed3_volatile = 0x66;
#elif defined(PERFORMANCE_RUN)
volatile ee_s32 seed1_volatile = 0;
volatile ee_s32 seed2_volatile = 0;
volatile ee_s32 seed3_volatile = 0x66;
#else
#error "define PERFORMANCE_RUN or VALIDATION_RUN"
#endif
volatile ee_s32 seed4_volatile = ITERATIONS;
volatile ee_s32 seed5_volatile = 0; /* all three algorithms */

ee_u32 default_num_contexts = 1;

void start_time(void)
{
    bench_start();
}

void stop_time(void)
{
    bench_stop();
}

CORE_TICKS get_time(void)
{
    return bench_cycles();
}

secs_ret time_in_secs(CORE_TICKS ticks)
{
    return (secs_ret)ticks / CLOCK_HZ;
}

void portable_init(core_portable *p, int *argc, char *argv[])
{
    (void)argc;
    (void)argv;
    p->portable_id = 1;
}

void portable_fini(core_portable *p)
{
    p->portable_id = 0;
}

/* CoreMark/MHz in thousandths. */
uint32_t bench_result(void)
{
    return (uint32_t)(ITERATIONS * 1000000000ull / bench_cycles());
}
