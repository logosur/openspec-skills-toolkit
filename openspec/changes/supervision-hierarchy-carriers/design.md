# Design — supervision-hierarchy-carriers

- **The doubtful, by class.** `root-gate --report` gives, for each class, how many and the sign that was seen. A reader who
  did not write the control takes 50 of each class, or all if there are fewer, and marks the harmless ones. The rule of H36
  turns that into a yes or a no for the class. Seen before building it, over one week of nine roots: 671 inline programs, 505
  without a sign of writing.
- **Whether a carrier lives.** The mark `finished` in the metadata of a subagent is not enough: 17 of them had none for 40
  hours under a host that was alive. Alive is: a live host process that started before the subagent, and a transcript
  written within `carrier_quiet_min`, or a recorded wait.
- **`mission resume`** prints the stored brief, the last commit, the open tasks, the uncommitted files and the jobs of the
  queue. It decides nothing. The first task of the next carrier is to settle the uncommitted files.
- **Two registers.** The mission record owns the declared half of a row (owner, mission, finish, deadline). The inventory
  observes processes, sessions and branches, and joins by the identifier of the mission. It never writes the other half.
- **The second reader** is one agent for each batch, with the items and their sources, on the model of the role that verifies.
  Its verdict is accepted by the hook, which knows who calls (H39), and not by the command.
