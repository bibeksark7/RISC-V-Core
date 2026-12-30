# Pins of the DE10-Lite that de10lite_top uses. Read by compile.tcl.
#
# The locations and the I/O standards are the same in these two sources:
#   - Terasic, "DE10_LITE_Golden_Top", the project for this board that comes with Quartus Prime Lite 22.1
#     (quartus/common/devplatforms/DE10_LITE_Golden_Top/DE10_LITE_Golden_Top.qar,
#     SHA-256 e515b80a804f4b407beb41df75aa9cbc09166b4c74ff25c11f4180568c0c608e)
#   - Terasic, "DE10-Lite User Manual", June 5, 2020: clock in the table on page 24, buttons in Table 3-3,
#     LEDs in Table 3-5, displays in Table 3-6, the 40-pin header in Table 3-7
#     (SHA-256 ab505d245f9963e419e69cdbbe4736a55822278156d6da9a1e47a4b22bb21989)
#
# GPIO[0], the serial output, is pin 1 of the header JP1. Pins 12 and 30 of the header are ground. Pin 11 is
# 5 V and pin 29 is 3.3 V; a serial adapter needs neither.

set pins {
    MAX10_CLK1_50  P11
    KEY[0]         B8
    GPIO[0]        V10
    LEDR[0]        A8
    LEDR[1]        A9
    LEDR[2]        A10
    LEDR[3]        B10
    LEDR[4]        D13
    LEDR[5]        C13
    LEDR[6]        E14
    LEDR[7]        D14
    LEDR[8]        A11
    LEDR[9]        B11
    HEX0[0]        C14
    HEX0[1]        E15
    HEX0[2]        C15
    HEX0[3]        C16
    HEX0[4]        E16
    HEX0[5]        D17
    HEX0[6]        C17
    HEX0[7]        D15
    HEX1[0]        C18
    HEX1[1]        D18
    HEX1[2]        E18
    HEX1[3]        B16
    HEX1[4]        A17
    HEX1[5]        A18
    HEX1[6]        B17
    HEX1[7]        A16
    HEX2[0]        B20
    HEX2[1]        A20
    HEX2[2]        B19
    HEX2[3]        A21
    HEX2[4]        B21
    HEX2[5]        C22
    HEX2[6]        B22
    HEX2[7]        A19
    HEX3[0]        F21
    HEX3[1]        E22
    HEX3[2]        E21
    HEX3[3]        C19
    HEX3[4]        C20
    HEX3[5]        D19
    HEX3[6]        E17
    HEX3[7]        D22
    HEX4[0]        F18
    HEX4[1]        E20
    HEX4[2]        E19
    HEX4[3]        J18
    HEX4[4]        H19
    HEX4[5]        F19
    HEX4[6]        F20
    HEX4[7]        F17
    HEX5[0]        J20
    HEX5[1]        K20
    HEX5[2]        L18
    HEX5[3]        N18
    HEX5[4]        M20
    HEX5[5]        N19
    HEX5[6]        N20
    HEX5[7]        L19
}

foreach {name location} $pins {
    set_location_assignment PIN_$location -to $name
    set_instance_assignment -name IO_STANDARD "3.3-V LVTTL" -to $name
}
# The input for a button has hysteresis.
set_instance_assignment -name IO_STANDARD "3.3 V SCHMITT TRIGGER" -to KEY[0]
# 8 mA is what the tool takes for these outputs anyway; written here, it is not a warning.
foreach outputs {HEX0[*] HEX1[*] HEX2[*] HEX3[*] HEX4[*] HEX5[*] LEDR[*] GPIO[0]} {
    set_instance_assignment -name CURRENT_STRENGTH_NEW 8MA -to $outputs
}
