// Types for style_good, in the style the RTL uses.
package style_pkg;

    typedef enum logic [1:0] {
        KIND_A,
        KIND_B,
        KIND_C
    } kind_e;

    typedef struct packed {
        logic [3:0] value;
        kind_e      kind;
    } item_t;

endpackage
