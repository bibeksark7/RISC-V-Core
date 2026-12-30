/*
 * Linker script for the benchmarks: everything in 128 KiB of RAM at the reset address, the
 * size planned for the on-chip RAM of the FPGA build. The link fails if a program does not fit
 * with at least 8 KiB left for the stack.
 */
OUTPUT_ARCH("riscv")
ENTRY(_start)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x80000000, LENGTH = 128K
}

STACK_MIN = 8K;

SECTIONS
{
    .text.init : { *(.text.init) } > RAM

    .tohost ALIGN(64) : { *(.tohost) } > RAM

    .text ALIGN(4) : { *(.text .text.*) } > RAM

    .rodata ALIGN(8) : { *(.rodata .rodata.* .srodata .srodata.*) } > RAM

    /* .data and .bss have the same alignment here and in sw/soc/link_soc.ld. The linker makes the
       access to a variable shorter if it is near gp. With the same distances it does that for the same
       instructions, so a program has the same code in both, and the same count of instructions. */
    .data ALIGN(64) : ALIGN(64)
    {
        *(.data .data.*)
        __global_pointer$ = . + 0x800;
        *(.sdata .sdata.*)
    } > RAM

    /* Thread-local variables. Only zeros are supported: there is one thread, and its block
       is the start of .bss. The linker gives .tbss itself no space. */
    .tdata : { *(.tdata .tdata.*) } > RAM
    ASSERT(SIZEOF(.tdata) == 0, "thread-local variables with initial values are not supported")
    .tbss ALIGN(8) (NOLOAD) : { *(.tbss .tbss.*) } > RAM

    .bss ALIGN(64) (NOLOAD) : ALIGN(64)
    {
        __bss_start = .;
        __tls_base = .;
        . = . + SIZEOF(.tbss);
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > RAM

    __stack_top = ORIGIN(RAM) + LENGTH(RAM);
    ASSERT(__bss_end + STACK_MIN <= __stack_top, "no room for the stack")

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note .note.*) }
}
