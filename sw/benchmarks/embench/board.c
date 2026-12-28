/*
 * The functions that Embench needs from a board: here only the timed part.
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
