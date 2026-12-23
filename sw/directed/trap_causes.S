/*
 * Every exception cause, and which one wins when two apply (verification plan
 * TRAP-1 and TRAP-2). Each case checks mcause, mepc and mtval, that rd keeps its
 * value and that the next instruction is not executed. Spike checks mstatus and
 * all of the above as well.
 */
#include "test_macros.h"
#include "trap_macros.h"

#define RAM 0x80000000
#define RAM_END 0x81000000 /* RAM + 16 MiB, the harness default */
#define SCRATCH 0x80080000 /* two words behind the program */

    /* An illegal instruction word; mtval is its instruction bits. */
    .macro ILLEGAL number, word, bits
    li      a7, \bits
    TRAPS   \number, 2, .word \word
    .endm

    /* A jump to an address outside every region: the jump itself completes. */
    .macro FETCH_FAULT number, address
    la      s10, 88f
    li      a6, \address
    li      a7, \address
    li      s6, 0
    jalr    a5, 0(a7)
87: li      s6, 100
88: CHECK_TRAP \number, 1
    la      t5, 87b
    CHECK_EQUAL \number, a5, t5
    .endm

    /* A load or store at an address; mtval is the address. */
    .macro ACCESS number, cause, op, address
    li      a7, \address
    TRAPS   \number, \cause, \op a5, 0(a7)
    /* The same with an offset in the instruction. */
    li      a4, (\address) - 0x7fd
    TRAPS   \number, \cause, \op a5, 0x7fd(a4)
    .endm

    PROGRAM_START
    USE_TRAP_HANDLER
    li      t0, SCRATCH
    li      a0, 0x11223344
    li      a1, 0x55667788
    sw      a0, 0(t0)
    sw      a1, 4(t0)

    /* ------------------------ 0: misaligned target of a jump or branch */
    la      a7, 87f + 6
    TRAPS   1, 0, jal a5, . + 6
    la      a7, 87f - 2
    TRAPS   2, 0, jal a5, . - 2
    la      a4, target
    addi    a7, a4, 2
    TRAPS   3, 0, jalr a5, 2(a4)
    addi    a4, a4, 1               /* bit 0 of the sum is cleared */
    TRAPS   4, 0, jalr a5, 2(a4)
    li      a0, -1
    li      a1, 1
    la      a7, 87f + 10
    TRAPS   5, 0, beq a0, a0, . + 10
    la      a7, 87f + 10
    TRAPS   6, 0, bne a0, a1, . + 10
    la      a7, 87f + 10
    TRAPS   7, 0, blt a0, a1, . + 10
    la      a7, 87f - 6
    TRAPS   8, 0, bge a1, a0, . - 6
    la      a7, 87f - 6
    TRAPS   9, 0, bltu a1, a0, . - 6
    la      a7, 87f - 6
    TRAPS   10, 0, bgeu a0, a1, . - 6
    /* A branch that is not taken does not trap. */
    li      s6, 0
    beq     a0, a1, . + 6
    bne     a0, a0, . + 6
    blt     a1, a0, . + 6
    bge     a0, a1, . + 6
    bltu    a0, a1, . + 6
    bgeu    a1, a0, . + 6
    CHECK(11, s6, 0)

    /* ------------------------------------ 1: instruction access fault */
    FETCH_FAULT 20, RAM - 4
    FETCH_FAULT 21, RAM_END
    FETCH_FAULT 22, 0
    FETCH_FAULT 23, 0x1000
    FETCH_FAULT 24, 0x02000000
    FETCH_FAULT 25, 0x10000000
    FETCH_FAULT 26, 0xfffffffc

    /* ------------------------------------------ 2: illegal instruction */
    /* 16-bit encodings, low bits 00, 01 and 10: mtval has 16 bits. */
    ILLEGAL 30, 0x00000000, 0x0000
    ILLEGAL 31, 0xffff0000, 0x0000
    ILLEGAL 32, 0x12344508, 0x4508
    ILLEGAL 33, 0x00000001, 0x0001
    ILLEGAL 34, 0xabcd8585, 0x8585
    ILLEGAL 35, 0x00138002, 0x8002
    ILLEGAL 36, 0xfffffffe, 0xfffe
    /* 32 bits: opcodes of extensions that the core does not have. */
    ILLEGAL 40, 0x0007a787, 0x0007a787      /* flw */
    ILLEGAL 41, 0x00f7a027, 0x00f7a027      /* fsw */
    ILLEGAL 42, 0x00f7f7d3, 0x00f7f7d3      /* fadd.s */
    ILLEGAL 43, 0x1007a7af, 0x1007a7af      /* lr.w */
    ILLEGAL 44, 0x00f7a7af, 0x00f7a7af      /* amoadd.w */
    ILLEGAL 45, 0x0000000b, 0x0000000b      /* custom-0 */
    ILLEGAL 46, 0x0007b783, 0x0007b783      /* ld */
    ILLEGAL 47, 0x00f7b023, 0x00f7b023      /* sd */
    ILLEGAL 48, 0x0017879b, 0x0017879b      /* addiw */
    /* 32 bits: reserved funct3 and funct7 values of implemented opcodes. */
    ILLEGAL 50, 0x0007f783, 0x0007f783      /* load, funct3 7 */
    ILLEGAL 51, 0x00f7f023, 0x00f7f023      /* store, funct3 7 */
    ILLEGAL 52, 0x00f7a463, 0x00f7a463      /* branch, funct3 2 */
    ILLEGAL 53, 0x000797e7, 0x000797e7      /* jalr, funct3 1 */
    ILLEGAL 54, 0x02079793, 0x02079793      /* slli, shamt[5] */
    ILLEGAL 55, 0x4207d793, 0x4207d793      /* srai, shamt[5] */
    ILLEGAL 56, 0x40f7f7b3, 0x40f7f7b3      /* and, funct7 0x20 */
    ILLEGAL 57, 0x04f787b3, 0x04f787b3      /* add, funct7 2 */
    ILLEGAL 58, 0x0000a00f, 0x0000a00f      /* fence, funct3 2 */
    ILLEGAL 59, 0x3000c073, 0x3000c073      /* system, funct3 4 */
    /* 32 bits: privileged instructions that do not exist without S and U. */
    ILLEGAL 60, 0x10200073, 0x10200073      /* sret */
    ILLEGAL 61, 0x12000073, 0x12000073      /* sfence.vma */
    ILLEGAL 62, 0x00200073, 0x00200073      /* uret */
    ILLEGAL 63, 0x7b200073, 0x7b200073      /* dret */
    ILLEGAL 64, 0x302000f3, 0x302000f3      /* mret, rd not 0 */
    ILLEGAL 65, 0x00008073, 0x00008073      /* ecall, rs1 not 0 */
    /* CSR instructions: no such CSR, and a write to a read-only one. */
    li      a0, 0
    ILLEGAL 66, 0x7c0027f3, 0x7c0027f3      /* csrr a5, 0x7c0 */
    ILLEGAL 67, 0xc00027f3, 0xc00027f3      /* csrr a5, cycle */
    ILLEGAL 68, 0xf14517f3, 0xf14517f3      /* csrrw a5, mhartid, a0 */
    ILLEGAL 69, 0xf14527f3, 0xf14527f3      /* csrrs a5, mhartid, a0; a0 = 0 */
    ILLEGAL 70, 0xf140f7f3, 0xf140f7f3      /* csrrci a5, mhartid, 1 */
    ILLEGAL 71, 0xf14057f3, 0xf14057f3      /* csrrwi a5, mhartid, 0 */
    /* Prefixes of 48-bit, 64-bit and longer encodings: all 32 bits. */
    ILLEGAL 75, 0x1234501f, 0x1234501f
    ILLEGAL 76, 0x8765403f, 0x8765403f
    ILLEGAL 77, 0xdeadbe7f, 0xdeadbe7f
    ILLEGAL 78, 0xffffffff, 0xffffffff

    /* ------------------------- 3 and 11: EBREAK and ECALL */
    la      a7, 87f
    TRAPS   80, 3, ebreak
    li      a7, 0
    TRAPS   81, 11, ecall

    /* ------------------------------ 4 and 6: misaligned load or store */
    ACCESS  90, 4, lh, SCRATCH + 1
    ACCESS  91, 4, lh, SCRATCH + 3
    ACCESS  92, 4, lhu, SCRATCH + 1
    ACCESS  93, 4, lhu, SCRATCH + 3
    ACCESS  94, 4, lw, SCRATCH + 1
    ACCESS  95, 4, lw, SCRATCH + 2
    ACCESS  96, 4, lw, SCRATCH + 3
    ACCESS  97, 6, sh, SCRATCH + 1
    ACCESS  98, 6, sh, SCRATCH + 3
    ACCESS  99, 6, sw, SCRATCH + 1
    ACCESS  100, 6, sw, SCRATCH + 2
    ACCESS  101, 6, sw, SCRATCH + 3

    /* ------------------------- 5 and 7: load or store access fault */
    .irp op, lb, lbu, lh, lhu, lw
    ACCESS  110, 5, \op, 0
    ACCESS  111, 5, \op, 0x02000000
    ACCESS  112, 5, \op, RAM - 4
    ACCESS  113, 5, \op, RAM_END
    .endr
    .irp op, sb, sh, sw
    ACCESS  120, 7, \op, 0
    ACCESS  121, 7, \op, 0x02000000
    ACCESS  122, 7, \op, RAM - 4
    ACCESS  123, 7, \op, RAM_END
    .endr

    /* --------- TRAP-2: misaligned and outside every region at once */
    ACCESS  130, 4, lh, RAM - 1
    ACCESS  131, 4, lhu, RAM_END + 1
    ACCESS  132, 4, lw, 1
    ACCESS  133, 4, lw, RAM - 2
    ACCESS  134, 4, lw, RAM_END + 3
    ACCESS  135, 6, sh, RAM - 1
    ACCESS  136, 6, sh, 0x02000001
    ACCESS  137, 6, sw, RAM - 2
    ACCESS  138, 6, sw, RAM_END + 1
    /* The access starts inside RAM and would end outside. */
    ACCESS  139, 4, lw, RAM_END - 2
    ACCESS  140, 6, sw, RAM_END - 2
    /* A misaligned target outside every region: the jump traps, not the fetch. */
    li      a4, RAM_END
    li      a7, RAM_END + 2
    TRAPS   141, 0, jalr a5, 2(a4)
    li      a7, 2
    TRAPS   142, 0, jalr a5, 2(x0)

    /* No store of this program may have changed the scratch words. */
    li      t0, SCRATCH
    lw      a0, 0(t0)
    lw      a1, 4(t0)
    CHECK(150, a0, 0x11223344)
    CHECK(151, a1, 0x55667788)

    PROGRAM_END

    .text
    TRAP_HANDLER
target:
    nop
