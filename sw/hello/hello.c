/*
 * Toolchain smoke test: prints one line through HTIF and exits.
 *
 * The exit code is 0 unless EXIT_CODE is defined at build time. A nonzero
 * build checks that a failing program is reported as a failure.
 */
#include "htif.h"

#ifndef EXIT_CODE
#define EXIT_CODE 0
#endif

int main(void)
{
    htif_puts("hello from rv32im\n");
    return EXIT_CODE;
}
