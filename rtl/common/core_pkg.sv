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
