# How programs are run and checked

- Changes to rows between two effects form one transaction. Refusing a request undoes the changes since the last effect. What happened before the last effect stays.
- An effect can always end as `unknown`: the answer was lost, and the action may or may not have taken place. The process can also crash at an effect.
- While one operation waits for the answer to an effect, other operations can run.
- Invariants must hold just before an effect, just after it, and when an operation ends.
- `check` runs the scenarios in `tests.json`. It then explores: it tries every short sequence of calls with a few sample values (`explore.json`), including lost answers, crashes and operations that run in between, and prints the shortest sequence that breaks an invariant, or after which a row is stuck: its flow still allows a change, but no operation makes it any more, for example because a crash left a mark behind. This is testing within bounds, not a proof, and it can only find violations of rules that are written down.
- A scenario step calls an operation or function with JSON arguments. `effects` lists how its effects end, in order: `ok`, a declared outcome such as `declined`, `unknown:applied`, `unknown:lost`, `crash:applied` or `crash:lost`. `returns`, `fails`, `expect` (`"Payment-1.status": "captured"`) and `applied` (`{"charge": 1}`, how often an effect took place so far) are what must be true. Rows are called `Table-1`, `Table-2` and so on.
