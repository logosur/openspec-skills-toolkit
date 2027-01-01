"""The inventory of the supervision: what runs on this machine, whose it is and since when it gives no step.

Sources report facts, rules decide, output writes. `steps` says what a step and a product are, and is the one place
that says it: the recovery of a hung supervisor imports it. Nothing here stops, writes to or wakes anybody."""
