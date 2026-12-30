/*
 * What every benchmark uses: the timed part, and the end of the run.
 */
#ifndef BENCH_H
#define BENCH_H

#include <stdint.h>

/* Begin and end of the timed part. Each may be called once. */
void bench_start(void);
void bench_stop(void);

/* Clock cycles of the timed part, after bench_stop(). */
uint32_t bench_cycles(void);

/*
 * The number that a board shows at the end of a run, below one million. Each suite defines it from
 * bench_cycles().
 */
uint32_t bench_result(void);

/* Print the counters and end the run. Called by start.S with the result of main(). */
__attribute__((noreturn)) void bench_exit(int result);

#endif
