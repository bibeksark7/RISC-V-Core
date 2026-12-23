// Instruction decoder for RV32IM, Zicsr and Zifencei with MRET and WFI (spec
// section 1). Combinational.
//
//   i_insn      fetched instruction word
//   o_decoded   decoded fields (core_pkg::decoded_t); class CLASS_ILLEGAL and
//               all other fields 0 for an encoding that is not implemented
//   o_insn      instruction bits for mtval and RVFI: a word whose low bits are
//               not 11 is a 16-bit encoding, and only its low 16 bits count
//               (spec section 1.1)
//
// The decoder does not know which CSRs exist or are read-only. It reports the
// address and whether the CSR is written; csr_file decides if that is legal.
module decoder
    import core_pkg::*;
(
    input  logic [31:0] i_insn,
    output decoded_t    o_decoded,
    output logic [31:0] o_insn
);

    localparam logic [6:0] OPC_LOAD = 7'b0000011;
    localparam logic [6:0] OPC_MISC_MEM = 7'b0001111;
    localparam logic [6:0] OPC_OP_IMM = 7'b0010011;
    localparam logic [6:0] OPC_AUIPC = 7'b0010111;
    localparam logic [6:0] OPC_STORE = 7'b0100011;
    localparam logic [6:0] OPC_OP = 7'b0110011;
    localparam logic [6:0] OPC_LUI = 7'b0110111;
    localparam logic [6:0] OPC_BRANCH = 7'b1100011;
    localparam logic [6:0] OPC_JALR = 7'b1100111;
    localparam logic [6:0] OPC_JAL = 7'b1101111;
    localparam logic [6:0] OPC_SYSTEM = 7'b1110011;

    localparam logic [31:0] INSN_ECALL = 32'h0000_0073;
    localparam logic [31:0] INSN_EBREAK = 32'h0010_0073;
    localparam logic [31:0] INSN_MRET = 32'h3020_0073;
    localparam logic [31:0] INSN_WFI = 32'h1050_0073;

    logic [2:0] funct3;
    logic [6:0] funct7;
    logic [4:0] rs1, rs2, rd;
    logic [31:0] imm_i, imm_s, imm_b, imm_u, imm_j;

    assign funct3 = i_insn[14:12];
    assign funct7 = i_insn[31:25];
    assign rs1    = i_insn[19:15];
    assign rs2    = i_insn[24:20];
    assign rd     = i_insn[11:7];

    assign imm_i  = {{20{i_insn[31]}}, i_insn[31:20]};
    assign imm_s  = {{20{i_insn[31]}}, i_insn[31:25], i_insn[11:7]};
    assign imm_b  = {{20{i_insn[31]}}, i_insn[7], i_insn[30:25], i_insn[11:8], 1'b0};
    assign imm_u  = {i_insn[31:12], 12'b0};
    assign imm_j  = {{12{i_insn[31]}}, i_insn[19:12], i_insn[20], i_insn[30:21], 1'b0};

    assign o_insn = (i_insn[1:0] == 2'b11) ? i_insn : {16'b0, i_insn[15:0]};

    // ALU operation of OP and OP-IMM for funct3. alternate selects SUB and SRA.
    function automatic alu_op_e alu_op(input logic [2:0] f3, input logic alternate);
        unique case (f3)
            3'b000:  return alternate ? ALU_SUB : ALU_ADD;
            3'b001:  return ALU_SLL;
            3'b010:  return ALU_SLT;
            3'b011:  return ALU_SLTU;
            3'b100:  return ALU_XOR;
            3'b101:  return alternate ? ALU_SRA : ALU_SRL;
            3'b110:  return ALU_OR;
            default: return ALU_AND;
        endcase
    endfunction

    decoded_t dec;
    logic     legal;

    always_comb begin
        dec   = '0;
        legal = 1'b0;

        unique case (i_insn[6:0])
            OPC_LUI: begin
                legal     = 1'b1;
                dec.cls   = CLASS_ALU;
                dec.alu_a = ALU_A_ZERO;
                dec.alu_b = ALU_B_IMM;
                dec.imm   = imm_u;
                dec.rd    = rd;
            end

            OPC_AUIPC: begin
                legal     = 1'b1;
                dec.cls   = CLASS_ALU;
                dec.alu_a = ALU_A_PC;
                dec.alu_b = ALU_B_IMM;
                dec.imm   = imm_u;
                dec.rd    = rd;
            end

            OPC_JAL: begin
                legal     = 1'b1;
                dec.cls   = CLASS_JAL;
                dec.alu_a = ALU_A_PC;
                dec.alu_b = ALU_B_FOUR;
                dec.imm   = imm_j;
                dec.rd    = rd;
            end

            OPC_JALR: begin
                legal     = funct3 == 3'b000;
                dec.cls   = CLASS_JALR;
                dec.alu_a = ALU_A_PC;
                dec.alu_b = ALU_B_FOUR;
                dec.imm   = imm_i;
                dec.rs1   = rs1;
                dec.rd    = rd;
            end

            OPC_BRANCH: begin
                legal         = funct3 != 3'b010 && funct3 != 3'b011;
                dec.cls       = CLASS_BRANCH;
                dec.branch_op = branch_op_e'(funct3);
                dec.imm       = imm_b;
                dec.rs1       = rs1;
                dec.rs2       = rs2;
            end

            OPC_LOAD: begin
                legal            = funct3 != 3'b011 && funct3 != 3'b110 && funct3 != 3'b111;
                dec.cls          = CLASS_LOAD;
                dec.alu_b        = ALU_B_IMM;
                dec.mem_size     = funct3[1:0];
                dec.mem_unsigned = funct3[2];
                dec.imm          = imm_i;
                dec.rs1          = rs1;
                dec.rd           = rd;
            end

            OPC_STORE: begin
                legal        = funct3 == 3'b000 || funct3 == 3'b001 || funct3 == 3'b010;
                dec.cls      = CLASS_STORE;
                dec.alu_b    = ALU_B_IMM;
                dec.mem_size = funct3[1:0];
                dec.imm      = imm_s;
                dec.rs1      = rs1;
                dec.rs2      = rs2;
            end

            OPC_OP_IMM: begin
                // The upper bits of a shift's immediate select the operation;
                // shamt[5] (bit 25) must be 0 on RV32.
                unique case (funct3)
                    3'b001:  legal = funct7 == 7'b0000000;
                    3'b101:  legal = funct7 == 7'b0000000 || funct7 == 7'b0100000;
                    default: legal = 1'b1;
                endcase
                dec.cls    = CLASS_ALU;
                dec.alu_op = alu_op(funct3, funct3 == 3'b101 && funct7[5]);
                dec.alu_b  = ALU_B_IMM;
                dec.imm    = imm_i;
                dec.rs1    = rs1;
                dec.rd     = rd;
            end

            OPC_OP: begin
                dec.rs1 = rs1;
                dec.rs2 = rs2;
                dec.rd  = rd;
                if (funct7 == 7'b0000001) begin
                    legal         = 1'b1;
                    dec.cls       = CLASS_MULDIV;
                    dec.muldiv_op = muldiv_op_e'(funct3);
                end else begin
                    legal = funct7 == 7'b0000000 ||
                        (funct7 == 7'b0100000 && (funct3 == 3'b000 || funct3 == 3'b101));
                    dec.cls    = CLASS_ALU;
                    dec.alu_op = alu_op(funct3, funct7[5]);
                end
            end

            OPC_MISC_MEM: begin
                // The other fields of FENCE and FENCE.I are reserved for finer
                // fences, and implementations must ignore them.
                legal   = funct3 == 3'b000 || funct3 == 3'b001;
                dec.cls = funct3[0] ? CLASS_FENCE_I : CLASS_FENCE;
            end

            OPC_SYSTEM: begin
                if (funct3 == 3'b000) begin
                    legal = 1'b1;
                    unique case (i_insn)
                        INSN_ECALL:  dec.cls = CLASS_ECALL;
                        INSN_EBREAK: dec.cls = CLASS_EBREAK;
                        INSN_MRET:   dec.cls = CLASS_MRET;
                        INSN_WFI:    dec.cls = CLASS_WFI;
                        default:     legal = 1'b0;
                    endcase
                end else begin
                    legal           = funct3 != 3'b100;
                    dec.cls         = CLASS_CSR;
                    dec.csr_op      = csr_op_e'(funct3[1:0]);
                    dec.csr_use_imm = funct3[2];
                    // CSRRS and CSRRC (and their immediate forms) with a zero
                    // register number or immediate only read.
                    dec.csr_write   = funct3[1:0] == 2'b01 || rs1 != 5'd0;
                    dec.csr_addr    = i_insn[31:20];
                    dec.imm         = funct3[2] ? {27'b0, rs1} : 32'b0;
                    dec.rs1         = funct3[2] ? 5'd0 : rs1;
                    dec.rd          = rd;
                end
            end

            default: ;
        endcase
    end

    assign o_decoded = legal ? dec : '0;

endmodule
