/*
 * I/O of the system on chip (docs/spec.md, sections 2.4 and 2.5). Also for assembly.
 */
#ifndef SOC_H
#define SOC_H

#define UART_BASE 0x10000000
#define BOARD_OUTPUT_BASE 0x10001000

/* The LEDs are bits 31:24 of the output register, the digits bits 23:0. */
#define LED_PASS 0x01000000
#define LED_FAIL 0x02000000
#define LED_RUNNING 0x80000000

#ifndef __ASSEMBLER__
#include <stdint.h>

#define UART_REGISTER(offset) (*(volatile uint8_t *)(UART_BASE + (offset)))
#define UART_THR UART_REGISTER(0)
#define UART_LSR UART_REGISTER(5)
#define UART_LSR_THRE 0x20u

#define BOARD_OUTPUT (*(volatile uint32_t *)BOARD_OUTPUT_BASE)
#endif

#endif
