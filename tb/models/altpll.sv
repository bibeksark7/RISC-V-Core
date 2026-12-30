// Stand-in for the PLL of Intel FPGAs, for simulation and for the RTL checks.
//
// Output 0 has the frequency of the input: nothing in a simulation of the board's top level depends
// on the ratio of the two clocks. The settings are checked here, and the period of the real output is
// in the timing report of the FPGA build. The lock signal rises after 20 cycles.
module altpll #(
    parameter int inclk0_input_frequency = 0,
    parameter int clk0_multiply_by       = 1,
    parameter int clk0_divide_by         = 1,
    parameter int width_clock            = 5,
    /* verilator lint_off UNUSEDPARAM */  // no meaning in simulation
    parameter     intended_device_family = "",
    parameter     lpm_type               = "",
    parameter     operation_mode         = "",
    parameter     compensate_clock       = "",
    parameter int clk0_duty_cycle        = 50,
    parameter     clk0_phase_shift       = "0",
    parameter     port_clk0              = "",
    parameter     port_locked            = "",
    parameter     port_areset            = ""
    /* verilator lint_on UNUSEDPARAM */
) (
    /* verilator lint_off UNUSEDSIGNAL */
    input  logic [1:0]             inclk,
    /* verilator lint_on UNUSEDSIGNAL */
    output logic [width_clock-1:0] clk,
    output logic                   locked
);

    generate
        // An input period of 20 ns times 5/4 is 25 ns.
        if (inclk0_input_frequency * clk0_divide_by != 25000 * clk0_multiply_by) begin : g_check
            $error("altpll: output 0 is not 40 MHz");
        end
    endgenerate

    logic [4:0] count_q;

    initial count_q = '0;  // the registers of the FPGA start at 0
    always @(posedge inclk[0]) if (count_q != 5'd20) count_q <= count_q + 5'd1;

    assign clk    = {{(width_clock - 1){1'b0}}, inclk[0]};
    assign locked = count_q == 5'd20;

endmodule
