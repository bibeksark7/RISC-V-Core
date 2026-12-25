/*
 * Linker script of the compliance tests: the 16 MiB of RAM of docs/spec.md section 2, starting at
 * the reset address. The region in sail.json must match.
 *
 * A test is linked twice, with the console and halt code of Sail and with ours. The signature holds
 * addresses, so everything that differs between the two (.text.rvmodel and .tohost) comes last.
 */
OUTPUT_ARCH("riscv")
ENTRY(rvtest_entry_point)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x80000000, LENGTH = 16M
}

PROVIDE(__stack_size = 0x4000);

SECTIONS
{
    .text.init : { *(.text.init) } > RAM

    .text.rvtest : { *(.text.rvtest .text.rvtest.*) } > RAM

    .rodata ALIGN(0x1000) : { *(.rodata .rodata.* .srodata .srodata.*) } > RAM

    .data : { *(.data .data.* .sdata .sdata.*) } > RAM

    .bss ALIGN(16) :
    {
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(16);
        __bss_end = .;
    } > RAM

    . = ALIGN(16);
    __stack_bottom = .;
    . += __stack_size;
    __stack_top = .;

    .text.rvmodel ALIGN(0x1000) : { *(.text.rvmodel .text.rvmodel.* .text .text.*) } > RAM

    .tohost ALIGN(64) : { *(.tohost) } > RAM

    _end = .;
}
