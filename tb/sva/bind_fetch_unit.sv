// Binds the fetch assertions to every fetch unit. Signals connect by name.
bind fetch_unit fetch_sva #(.MAX_OUTSTANDING(MAX_OUTSTANDING)) u_fetch_sva (.*);
