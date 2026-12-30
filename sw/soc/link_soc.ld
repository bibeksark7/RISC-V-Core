/*
 * Linker script for programs on the system on chip (docs/spec.md, section 2.7).
 *
 * As sw/benchmarks/common/link.ld, with a second copy of .data behind the code: the file has only that
 * copy, and the startup code makes .data from it. The size of the RAM comes from the command line,
 * as --defsym=RAM_BYTES=N. The link fails if the program, both copies of .data and at least 8 KiB of
 * stack do not fit in it.
 */
OUTPUT_ARCH("riscv")
ENTRY(_start)

RAM_BASE = 0x80000000;
STACK_MIN = 8K;

SECTIONS
{
    . = RAM_BASE;
    .text.init : { *(.text.init) }

    .text ALIGN(4) : { *(.text .text.*) }

    .rodata ALIGN(8) : { *(.rodata .rodata.* .srodata .srodata.*) }

    . = ALIGN(8);
    __data_copy = .;

    /* The alignments are those of link.ld, for the reason given there. */
    .data ALIGN(__data_copy + SIZEOF(.data), 64) : AT(__data_copy) ALIGN(64)
    {
        __data_start = .;
        *(.data .data.*)
        __global_pointer$ = . + 0x800;
        *(.sdata .sdata.*)
        . = ALIGN(4);
        __data_end = .;
    }

    /* Thread-local variables: only zeros, as in link.ld. */
    .tdata : { *(.tdata .tdata.*) }
    ASSERT(SIZEOF(.tdata) == 0, "thread-local variables with initial values are not supported")
    .tbss ALIGN(8) (NOLOAD) : AT(ADDR(.tbss)) { *(.tbss .tbss.*) }

    .bss ALIGN(64) (NOLOAD) : AT(ADDR(.bss)) ALIGN(64)
    {
        __bss_start = .;
        __tls_base = .;
        . = . + SIZEOF(.tbss);
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        __bss_end = .;
    }

    __stack_top = RAM_BASE + RAM_BYTES;
    ASSERT(__bss_end + STACK_MIN <= __stack_top,
           "the program, the second copy of .data and the stack do not fit in RAM_BYTES")
    /* A program for the simulation of the core would wait forever here. */
    ASSERT(!DEFINED(tohost), "a program for the system on chip has no tohost")

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note .note.*) }
}
