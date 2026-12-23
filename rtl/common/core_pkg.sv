// Types and constants shared by the blocks of every core version.
package core_pkg;

    // What an instruction does, as far as the pipeline control is concerned.
    typedef enum logic [3:0] {
        CLASS_ILLEGAL,
        CLASS_ALU,      // rd = ALU result (also LUI and AUIPC)
        CLASS_BRANCH,
        CLASS_JAL,      // rd = ALU result (PC + 4)
        CLASS_JALR,     // rd = ALU result (PC + 4)
        CLASS_LOAD,     // address = ALU result
        CLASS_STORE,    // address = ALU result
        CLASS_MULDIV,
        CLASS_CSR,
        CLASS_FENCE,
        CLASS_FENCE_I,
        CLASS_ECALL,
        CLASS_EBREAK,
        CLASS_MRET,
        CLASS_WFI
    } instr_class_e;

    typedef enum logic [3:0] {
        ALU_ADD,
        ALU_SUB,
        ALU_SLL,
        ALU_SLT,
        ALU_SLTU,
        ALU_XOR,
        ALU_SRL,
        ALU_SRA,
        ALU_OR,
        ALU_AND
    } alu_op_e;

    typedef enum logic [1:0] {
        ALU_A_RS1,
        ALU_A_PC,
        ALU_A_ZERO
    } alu_a_e;

    typedef enum logic [1:0] {
        ALU_B_RS2,
        ALU_B_IMM,
        ALU_B_FOUR
    } alu_b_e;

    // Branch, multiply/divide and CSR operations are encoded as in funct3.
    typedef enum logic [2:0] {
        BR_EQ  = 3'b000,
        BR_NE  = 3'b001,
        BR_LT  = 3'b100,
        BR_GE  = 3'b101,
        BR_LTU = 3'b110,
        BR_GEU = 3'b111
    } branch_op_e;

    typedef enum logic [2:0] {
        MD_MUL    = 3'b000,
        MD_MULH   = 3'b001,
        MD_MULHSU = 3'b010,
        MD_MULHU  = 3'b011,
        MD_DIV    = 3'b100,
        MD_DIVU   = 3'b101,
        MD_REM    = 3'b110,
        MD_REMU   = 3'b111
    } muldiv_op_e;

    typedef enum logic [1:0] {
        CSR_NONE  = 2'b00,
        CSR_WRITE = 2'b01,
        CSR_SET   = 2'b10,
        CSR_CLEAR = 2'b11
    } csr_op_e;

    // CSR addresses (spec section 4). The ranges of the custom counters and their
    // events are in csr_file.
    /* verilator lint_off UNUSEDPARAM */  // most users of the package need none of them
    localparam logic [11:0] CSR_MSTATUS = 12'h300;
    localparam logic [11:0] CSR_MISA = 12'h301;
    localparam logic [11:0] CSR_MIE = 12'h304;
    localparam logic [11:0] CSR_MTVEC = 12'h305;
    localparam logic [11:0] CSR_MSTATUSH = 12'h310;
    localparam logic [11:0] CSR_MCOUNTINHIBIT = 12'h320;
    localparam logic [11:0] CSR_MSCRATCH = 12'h340;
    localparam logic [11:0] CSR_MEPC = 12'h341;
    localparam logic [11:0] CSR_MCAUSE = 12'h342;
    localparam logic [11:0] CSR_MTVAL = 12'h343;
    localparam logic [11:0] CSR_MIP = 12'h344;
    localparam logic [11:0] CSR_TSELECT = 12'h7A0;
    localparam logic [11:0] CSR_TDATA1 = 12'h7A1;
    localparam logic [11:0] CSR_TDATA2 = 12'h7A2;
    localparam logic [11:0] CSR_TDATA3 = 12'h7A3;
    localparam logic [11:0] CSR_TINFO = 12'h7A4;
    localparam logic [11:0] CSR_MCONTEXT = 12'h7A8;
    localparam logic [11:0] CSR_MCYCLE = 12'hB00;
    localparam logic [11:0] CSR_MINSTRET = 12'hB02;
    localparam logic [11:0] CSR_MCYCLEH = 12'hB80;
    localparam logic [11:0] CSR_MINSTRETH = 12'hB82;
    localparam logic [11:0] CSR_MVENDORID = 12'hF11;
    localparam logic [11:0] CSR_MARCHID = 12'hF12;
    localparam logic [11:0] CSR_MIMPID = 12'hF13;
    localparam logic [11:0] CSR_MHARTID = 12'hF14;
    localparam logic [11:0] CSR_MCONFIGPTR = 12'hF15;
    /* verilator lint_on UNUSEDPARAM */

    // A decoded instruction. Fields that the class does not use are 0, and a
    // register number is 0 when the instruction does not read or write that
    // register, so rd = 0 means "no result".
    typedef struct packed {
        instr_class_e cls;
        alu_op_e      alu_op;
        alu_a_e       alu_a;
        alu_b_e       alu_b;
        branch_op_e   branch_op;
        muldiv_op_e   muldiv_op;
        logic [1:0]   mem_size;      // 0 byte, 1 half, 2 word
        logic         mem_unsigned;  // zero-extend a load
        csr_op_e      csr_op;
        logic         csr_use_imm;   // the operand is imm, not rs1
        logic         csr_write;     // writes the CSR, not only reads it
        logic [11:0]  csr_addr;
        logic [4:0]   rs1;
        logic [4:0]   rs2;
        logic [4:0]   rd;
        logic [31:0]  imm;           // CSR immediates are zero-extended
    } decoded_t;

    // CSR values as an instruction would read them, for the RVFI port (spec
    // section 10.1).
    typedef struct packed {
        logic [31:0] mstatus;
        logic [31:0] misa;
        logic [31:0] mie;
        logic [31:0] mtvec;
        logic [31:0] mscratch;
        logic [31:0] mepc;
        logic [31:0] mcause;
        logic [31:0] mtval;
        logic [31:0] mip;
        logic [63:0] mcycle;
        logic [63:0] minstret;
    } csr_state_t;

endpackage
