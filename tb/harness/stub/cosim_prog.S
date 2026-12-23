/*
 * Co-simulation test program for the stub core (verification plan INF-5 to
 * INF-7). tb/harness/stub/make_seq.py turns the built ELF into the stub's
 * replay sequence; the harness then checks every packet against Spike.
 *
 * Covers, in order:
 *   - CSR reads and writes under rules R1 and W1, including writes whose
 *     value is legalized (mtvec bit 1, mstatus, mie) and set/clear forms;
 *   - rule S6 (write to misa, then MUL to show M is still enabled on Spike);
 *   - rule S1: a read of mcycle and of mcycleh, a write, and CSRRS on mcycle
 *     with a nonzero rs1 (read-modify-write);
 *   - minstret and minstreth reads (compared, never synced);
 *   - rule S2 (mhpmcounter3, mhpmcounter3h, mhpmevent3) and rule S3
 *     (marchid);
 *   - traps under rule W2: ECALL, EBREAK, a write to a read-only CSR, an
 *     illegal instruction; each returns through MRET (rule W2 for mstatus);
 *   - illegal words of other encoding lengths: two 16-bit encodings, whose
 *     instruction bits are their low 16 bits only, and the prefix of a 48-bit
 *     one, reported in full (spec 1.1);
 *   - INF-7: loads from 0x0 (debug module), 0x1000 (boot ROM), 0x0200_0000
 *     (CLINT) and the first address past RAM fault on Spike; `mip` reads 0;
 *     the last word of RAM can be read;
 *   - the HTIF write syscall, a poll of fromhost (rule S4), clearing
 *     fromhost (a store to a synced region, compared but not applied), and
 *     the HTIF exit.
 */

#define RAM_END 0x81000000 /* RAM_BASE + 16 MiB, the harness default */
#define MSG_LEN 9

    .section .text.init, "ax", @progbits
    .globl _start
_start:
    /* mtvec: bit 1 is hardwired to 0, so the written value is legalized. */
    la      x5, handler
    ori     x5, x5, 2
    csrw    mtvec, x5
    csrr    x6, mtvec

    /* mscratch: every CSR instruction form. */
    li      x7, 0x12345678
    csrrw   x8, mscratch, x7
    csrrs   x9, mscratch, x0
    li      x10, 0xff
    csrrc   x11, mscratch, x10
    csrrsi  x12, mscratch, 5
    csrrci  x13, mscratch, 4
    csrrwi  x14, mscratch, 0x1f

    /* mstatus and mie: write all ones, read back the legal value. */
    li      x15, -1
    csrw    mstatus, x15
    csrr    x16, mstatus
    csrci   mstatus, 8
    csrsi   mstatus, 8
    csrw    mie, x15
    csrr    x17, mie
    csrr    x18, mip

    /* S6: Spike lets software clear misa.M; the core's misa is read-only. */
    csrr    x19, misa
    csrw    misa, x0
    csrr    x20, misa
    mul     x21, x19, x19

    /* S1: mcycle. */
    csrr    x22, mcycle
    csrr    x23, mcycleh
    li      x24, 0x1000
    csrw    mcycle, x24
    csrrs   x25, mcycle, x24
    csrr    x26, mcycle

    /* minstret is compared, not synced. */
    csrr    x27, minstret
    csrr    x28, minstreth

    /* S2 and S3. */
    csrr    x5, mhpmcounter3
    csrr    x6, mhpmcounter3h
    csrr    x7, mhpmevent3
    csrr    x8, marchid
    csrr    x9, mvendorid
    csrr    x10, mhartid

    /* Traps: each returns to the next instruction through the handler. */
    ecall
    ebreak
    csrw    marchid, x0
    .word   0
    .word   0x12340001
    .word   0xabcd8002
    .word   0x1234501f

    /* INF-7: these loads fault on Spike; the last word of RAM does not. */
    lw      x11, 0(x0)
    li      x12, 0x1000
    lw      x13, 0(x12)
    li      x12, 0x02000000
    lw      x13, 0(x12)
    li      x12, RAM_END
    lw      x13, 0(x12)
    lw      x14, -4(x12)

    /* Ordinary RAM accesses. */
    la      x15, scratch
    sw      x7, 0(x15)
    sh      x8, 4(x15)
    sb      x9, 6(x15)
    lw      x16, 0(x15)
    lhu     x17, 4(x15)
    lb      x18, 6(x15)

    /* HTIF write(1, msg, len), then poll and clear fromhost (S4). */
    la      x16, sysblk
    li      x17, 64
    sw      x17, 0(x16)
    sw      x0, 4(x16)
    li      x17, 1
    sw      x17, 8(x16)
    sw      x0, 12(x16)
    la      x17, msg
    sw      x17, 16(x16)
    sw      x0, 20(x16)
    li      x17, MSG_LEN
    sw      x17, 24(x16)
    sw      x0, 28(x16)
    la      x18, tohost
    sw      x16, 0(x18)
    la      x19, fromhost
    lw      x20, 0(x19)
    sw      x0, 0(x19)

    li      x21, 1
    sw      x21, 0(x18)
1:
    j       1b

    /*
     * Trap handler: skip the trapping instruction. It starts with an ordinary
     * instruction, so that a trap can be paired with it to break only the rule
     * that a trap is the youngest packet in its cycle.
     */
    .align  2
handler:
    nop
    csrr    x29, mcause
    csrr    x30, mepc
    csrr    x31, mtval
    addi    x30, x30, 4
    csrw    mepc, x30
    mret

    .section .tohost, "aw", @progbits
    .align  6
    .globl  tohost
tohost:
    .dword  0
    .globl  fromhost
fromhost:
    .dword  0

    .data
    .align  6
sysblk:
    .zero   64
scratch:
    .zero   16
msg:
    .ascii  "cosim ok\n"
msg_end:
    .if     msg_end - msg != MSG_LEN
    .error  "MSG_LEN does not match the message"
    .endif
