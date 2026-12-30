/*
 * Registers and address map of the system on chip (verification plan SOC-2, spec sections 2.1 to 2.5).
 *
 * Spike gets the data of every load from the I/O region from the core, so for the registers the checks
 * in here are the ones that count. The testbench compares the bytes on the serial line and the board
 * outputs with the stores. A check that fails turns on LEDR1 and shows its number on the digits.
 *
 * LEDR0 and LEDR1 end a run, so no value that is written before the end has bit 24 or 25 set.
 */
#include "soc.h"
#include "test_macros.h"
#include "trap_macros.h"

#define UART_DLAB 0x83
#define RAM_END 0x80020000

    /* Wait until the bit of LSR is 1. */
    .macro WAIT bit
77: lbu     t0, 5(s7)
    andi    t0, t0, \bit
    beqz    t0, 77b
    .endm

    .macro SEND byte
    WAIT    0x20
    li      t1, \byte
    sb      t1, 0(s7)
    .endm

    /* A jump to an address where nothing can be fetched. */
    .macro JUMP_TRAPS number, address
    la      s10, 88f
    li      a6, \address
    li      a7, \address
    li      s6, 0
    jr      a6
88: CHECK_TRAP \number, 1
    .endm

    .macro FAULT number, cause, op, address
    li      a7, \address
    TRAPS   \number, \cause, \op a5, 0(a7)
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER
    li      s7, UART_BASE
    li      s8, BOARD_OUTPUT_BASE

    /* ------------------------------------------------------ after reset */
    lw      a0, 0(s7)
    CHECK(1, a0, 0x03010000)        /* LCR, no interrupt pending */
    lw      a0, 4(s7)
    CHECK(2, a0, 0x00006000)        /* LSR: THRE and TEMT */
    lw      a0, 0(s8)
    CHECK(3, a0, 0)

    /* ------------------------------------------- output register, by parts */
    li      t0, 0x84d2c3b1
    sw      t0, 0(s8)
    lw      a0, 0(s8)
    CHECK_EQUAL 4, a0, t0
    lb      a0, 1(s8)
    CHECK(5, a0, 0xffffffc3)
    lbu     a0, 2(s8)
    CHECK(6, a0, 0xd2)
    lh      a0, 2(s8)
    CHECK(7, a0, 0xffff84d2)
    lhu     a0, 0(s8)
    CHECK(8, a0, 0xc3b1)
    li      t0, 0x4c
    sb      t0, 3(s8)
    li      t0, 0x15
    sb      t0, 1(s8)
    lw      a0, 0(s8)
    CHECK(9, a0, 0x4cd215b1)
    li      t0, 0x30f7
    sh      t0, 2(s8)
    lw      a0, 0(s8)
    CHECK(10, a0, 0x30f715b1)

    /* Each bit alone, and each bit missing. The testbench compares the pins with these values. */
    li      t1, 1
    li      t2, 0xfcffffff
1:  and     t0, t1, t2
    sw      t0, 0(s8)
    lw      a0, 0(s8)
    CHECK_EQUAL 24, a0, t0
    not     t0, t1
    and     t0, t0, t2
    sw      t0, 0(s8)
    lw      a0, 0(s8)
    CHECK_EQUAL 25, a0, t0
    slli    t1, t1, 1
    bnez    t1, 1b
    li      t0, 0x30f715b1
    sw      t0, 0(s8)

    /* ------------------------------------------ addresses without a register */
    li      t0, -1
    .irp offset, 0x004, 0x008, 0x7fc, 0x800
    li      t1, BOARD_OUTPUT_BASE + \offset
    sw      t0, 0(t1)
    lw      a0, 0(t1)
    CHECK(11, a0, 0)
    li      t1, UART_BASE + \offset + 4
    sw      t0, 0(t1)
    lw      a0, 0(t1)
    CHECK(12, a0, 0)
    .endr
    li      t1, BOARD_OUTPUT_BASE + 0xfff
    sb      t0, 0(t1)
    lbu     a0, 0(t1)
    CHECK(13, a0, 0)
    sw      t0, 4(s7)               /* MCR, LSR, MSR and SCR ignore writes */
    lw      a0, 4(s7)
    CHECK(14, a0, 0x00006000)
    lw      a0, 0(s8)
    CHECK(15, a0, 0x30f715b1)
    lw      a0, 0(s7)
    CHECK(16, a0, 0x03010000)

    /* ----------------------------------------------------------- UART */
    SEND    'O'
    SEND    'K'
    SEND    ' '
    WAIT    0x40                    /* the last byte has left */
    lw      a0, 4(s7)
    CHECK(17, a0, 0x00006000)

    /* The divisor, and a new one while a byte is being sent. */
    SEND    0x55
    li      t0, UART_DLAB
    sb      t0, 3(s7)
    lw      a0, 0(s7)
    CHECK(18, a0, 0x83010016)       /* 22 */
    li      t0, 0x0102
    sh      t0, 0(s7)
    lhu     a0, 0(s7)
    CHECK(19, a0, 0x0102)
    sb      zero, 1(s7)
    lhu     a0, 0(s7)
    CHECK(20, a0, 2)
    li      t0, 0x1b
    sb      t0, 3(s7)               /* DLAB off; the other bits are stored */
    lbu     a0, 3(s7)
    CHECK(21, a0, 0x1b)
    lbu     a0, 0(s7)
    CHECK(22, a0, 0)
    .irp byte, 0x00, 0xff, 0x80, 0x01, 0xaa
    SEND    \byte
    .endr

    /* Four registers in one write, each with the DLAB bit from before it. */
    WAIT    0x20
    li      t0, 0x83aa5533
    sw      t0, 0(s7)               /* sends 0x33 and turns DLAB on */
    li      t0, 0x03000001
    sw      t0, 0(s7)               /* divisor 1, DLAB off */
    lw      a0, 0(s7)
    CHECK(23, a0, 0x03010000)
    .irp byte, 'd', 'o', 'n', 'e', '\n'
    SEND    \byte
    .endr

    /* ------------------------------------------------- outside the regions */
    .irp op, lb, lhu, lw
    FAULT   30, 5, \op, UART_BASE - 4
    FAULT   31, 5, \op, UART_BASE + 0x2000
    FAULT   32, 5, \op, RAM_END
    FAULT   33, 5, \op, 0x7ffffffc
    FAULT   34, 5, \op, 0
    .endr
    .irp op, sb, sh, sw
    FAULT   35, 7, \op, UART_BASE - 4
    FAULT   36, 7, \op, UART_BASE + 0x2000
    FAULT   37, 7, \op, RAM_END
    FAULT   38, 7, \op, 0x7ffffffc
    FAULT   39, 7, \op, 0xfffffffc
    .endr
    /* No execution from the I/O region, nor behind the end of the RAM. */
    JUMP_TRAPS 40, UART_BASE
    JUMP_TRAPS 41, BOARD_OUTPUT_BASE
    JUMP_TRAPS 42, RAM_END
    JUMP_TRAPS 43, 0x7ffffffc

    /* ------------------------------------------------------------ RAM */
    li      t1, RAM_END - 4
    li      t0, 0x89abcdef
    sw      t0, 0(t1)
    lb      a0, 3(t1)
    CHECK(50, a0, 0xffffff89)
    sb      zero, 2(t1)
    lw      a0, 0(t1)
    CHECK(51, a0, 0x8900cdef)

    /* New code runs after FENCE.I. It is changed back, because the RAM keeps it for the next run. */
    la      t0, 1f
    lw      t2, 0(t0)
    la      t1, new_code
    lw      t1, 0(t1)
    li      s1, 2
again:
    li      a0, 0
    beqz    s1, 2f
    sw      t1, 0(t0)
    fence.i
1:  li      a0, 1
    CHECK(52, a0, 11)
    addi    s1, s1, -1
    sw      t2, 0(t0)
    fence.i
    j       again
2:
    li      t0, LED_PASS
    j       end

    .balign 4
unexpected_trap:
    li      s11, 0x999
failed:
    li      t0, LED_FAIL
    or      t0, t0, s11
end:
    li      t1, BOARD_OUTPUT_BASE
    sw      t0, 0(t1)
1:  j       1b

new_code:
    li      a0, 11

    TRAP_HANDLER
