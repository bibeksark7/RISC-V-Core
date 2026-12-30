/*
 * The functions that Embench needs from a board: here only the timed part, and the result.
 */
#include <support.h>

#include "bench.h"

void initialise_board(void)
{
}

void start_trigger(void)
{
    bench_start();
}

void stop_trigger(void)
{
    bench_stop();
}

/* Thousands of cycles. */
uint32_t bench_result(void)
{
    return bench_cycles() / 1000;
}
