/*
 * Linker script for bare-metal RV32 programs.
 *
 * One RAM region starting at 0x80000000, the reset address Spike uses.
 * The `tohost`/`fromhost` words sit in their own 64-byte-aligned section
 * so the host can find them by symbol.
 */
OUTPUT_ARCH("riscv")
ENTRY(_start)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x80000000, LENGTH = 1M
}

SECTIONS
{
    .text.init : { *(.text.init) } > RAM

    .tohost ALIGN(64) : { *(.tohost) } > RAM

    .text ALIGN(4) : { *(.text .text.*) } > RAM

    .rodata ALIGN(4) : { *(.rodata .rodata.* .srodata .srodata.*) } > RAM

    .data ALIGN(4) :
    {
        *(.data .data.*)
        __global_pointer$ = . + 0x800;
        *(.sdata .sdata.*)
    } > RAM

    .bss ALIGN(4) (NOLOAD) :
    {
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > RAM

    . = ALIGN(16);
    __stack_top = ORIGIN(RAM) + LENGTH(RAM);

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note .note.*) }
}
