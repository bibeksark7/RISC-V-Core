/*
 * Console and end of a run on the system on chip (docs/spec.md, sections 2.4, 2.5 and 2.7).
 * See sw/benchmarks/common/console.h.
 */
#include "console.h"

#include "soc.h"

void console_write(const char *text, size_t length)
{
    for (size_t i = 0; i < length; i++) {
        while ((UART_LSR & UART_LSR_THRE) == 0) {
        }
        UART_THR = (uint8_t)text[i];
    }
}

/* Six decimal digits, one in each group of four bits. */
static uint32_t decimal(uint32_t value)
{
    uint32_t digits = 0;
    for (int shift = 0; shift < 24; shift += 4) {
        digits |= value % 10 << shift;
        value /= 10;
    }
    return digits;
}

void console_end(int code, uint32_t result)
{
    BOARD_OUTPUT = code == 0 ? LED_PASS | decimal(result) : LED_FAIL | decimal((uint32_t)code);
    for (;;) {
    }
}
