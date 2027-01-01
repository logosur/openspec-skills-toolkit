"""Recovery of a supervisor that hangs in the middle of a turn (change recover-hung-supervisor).

`rules` decides from facts, `facts` reads them, `record` keeps the attempts, `texts` writes what is sent and `run` serves
the command, the waking task and the timer. No module of the package is imported by one that it imports.
"""
