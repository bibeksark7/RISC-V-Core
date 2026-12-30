/*
 * Console and end of a run in the simulation of the core. See console.h.
 */
#include "console.h"

#include "htif.h"

void console_write(const char *text, size_t length)
{
    htif_write(text, length);
}

void console_end(int code, uint32_t result)
{
    (void)result;
    htif_exit(code);
}
