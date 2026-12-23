// Assertion SVA-1 (verification plan): the interrupt inputs stay 0. No core
// takes interrupts before Milestone 4 (spec section 3.2), so a line that is
// driven would be ignored without any other sign.
module irq_sva (
    input logic clk,
    input logic rst,
    input logic irq_m_soft,
    input logic irq_m_timer,
    input logic irq_m_ext,
    input logic irq_s_ext
);

    a_irq_zero :
    assert property (@(posedge clk) disable iff (rst) !(irq_m_soft || irq_m_timer || irq_m_ext || irq_s_ext))
    else $error("SVA-1: an interrupt input is not 0");

endmodule
