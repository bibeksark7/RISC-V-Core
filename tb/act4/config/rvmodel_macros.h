// What the compliance tests need to know about this core and its test harness: how a test ends, how
// it prints, and which address raises an access fault. The names are fixed by the test framework.
//
// The harness acts on the low word of tohost (docs/spec.md section 6), so every macro here writes the
// high word first. The macros of the framework's own configurations write the low word first.

#ifndef RVMODEL_MACROS_H
#define RVMODEL_MACROS_H

#define STANDARD_SM_SUPPORTED

// tohost, fromhost and the syscall block of the console: number, a0, a1, a2 and four unused, each 64
// bits. The section is last in link.ld, because Sail's version of it has another size.
#define RVMODEL_DATA_SECTION                        \
    .pushsection .tohost,"aw",@progbits            ;\
    .balign 64                                     ;\
    .global tohost                                 ;\
    tohost: .dword 0                               ;\
    .global fromhost                               ;\
    fromhost: .dword 0                             ;\
    .balign 64                                     ;\
    rvmodel_syscall: .dword 64, 1, 0, 0, 0, 0, 0, 0;\
    .popsection

// Exit codes 0 (pass) and 1 (fail). The loop does not write again, so the harness sees one command.
#define RVMODEL_HALT_PASS                           \
    la   t0, tohost                                ;\
    li   x1, 1                                     ;\
    sw   x0, 4(t0)                                 ;\
    sw   x1, 0(t0)                                 ;\
9:  j    9b

#define RVMODEL_HALT_FAIL                           \
    la   t0, tohost                                ;\
    li   x1, 3                                     ;\
    sw   x0, 4(t0)                                 ;\
    sw   x1, 0(t0)                                 ;\
9:  j    9b

// Prints a string that ends with a zero byte, with one write syscall. An empty string prints
// nothing. Changes _STR_PTR and the three temporary registers only.
#define RVMODEL_IO_WRITE_STR(_R1, _R2, _R3, _STR_PTR) \
    la   _R1, rvmodel_syscall                      ;\
    sw   _STR_PTR, 16(_R1)                         ;\
    mv   _R2, _STR_PTR                             ;\
1:  lbu  _R3, 0(_STR_PTR)                          ;\
    beqz _R3, 2f                                   ;\
    addi _STR_PTR, _STR_PTR, 1                     ;\
    j    1b                                        ;\
2:  sub  _R2, _STR_PTR, _R2                        ;\
    beqz _R2, 4f                                   ;\
    sw   _R2, 24(_R1)                              ;\
    la   _R2, tohost                               ;\
    sw   x0, 4(_R2)                                ;\
    sw   _R1, 0(_R2)                               ;\
    la   _R2, fromhost                             ;\
3:  lw   _R3, 0(_R2)                               ;\
    beqz _R3, 3b                                   ;\
    sw   x0, 0(_R2)                                ;\
4:

// No region of docs/spec.md section 2 contains address 0.
#define RVMODEL_ACCESS_FAULT_ADDRESS 0x00000000

// Required by the framework for every core with standard machine-mode CSRs. This core has no interrupt
// sources before M4, and no selected test waits for an interrupt.
#define RVMODEL_INTERRUPT_LATENCY 10
#define RVMODEL_TIMER_INT_SOON_DELAY 100

#endif
