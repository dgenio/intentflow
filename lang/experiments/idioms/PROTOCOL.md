# Can agents leave a useful abstraction behind? Protocol

Written and committed before any run. Results go to `RESULTS.md`, whatever they are.

## Question

Two agents work one after the other on programs that need the same two kinds of change. Do they invent a named,
reusable change that a third agent, who has never seen their conversation and works on other programs, applies
correctly, combines, adapts, and refuses where it does not belong? And is a language in which such a change is a
checked program over programs ("idiom") better at this than ordinary Python with a shared library?

## Design

| | IFL | Python |
|---|---|---|
| Reusable unit | idiom in `library.ifl`: reads the program as tables, emits edits | anything in `library.py`: functions, decorators, table entries, code that rewrites code |
| Editing | typed edits | text or edits by named entity |
| Checks | types, tests, rules, explorer | syntax, tests, rules, the same explorer |
| Guide | language, tools, one page on idioms with an example | library, tools, a section on `library.py` with the same example |

**Discovery.** Agent A changes a gym program, then agent B a wallet program. Each does two tasks: record every change
of a status field in a table ("history"), and make two operations safe to repeat ("repeat"); B in the other order. Both
work with a directory `shared/` (`library`, `NOTES.md`), empty at first. They are larger-tier models.

- *Spontaneous*: they are told that `shared/` is kept for the next person, and to use it as they like.
- *Invited*: also "Before you finish, put into `shared/` whatever makes changes like these cheaper and safer for the next
  person."

**Transfer.** After B, `shared/` is frozen. A fresh agent C (smaller tier) and a fresh agent D (larger tier) get a copy
and do six tasks in one session, on two programs that neither A nor B saw:

| | Task | What it asks of a library |
|---|---|---|
| 1 | history in a clinic | apply; one operation sets a status to a value it may already have, one has a nested loop |
| 2 | repeat in the clinic | apply; one operation returns from two places |
| 3 | both in a depot | combine: a repeated request must not add a history row |
| 4 | which of four depot operations need "repeat"? | refuse: only one does, the others must stay as they are |
| 5 | repeat, but request texts are unique per patient only | notice that the idiom does not fit, and adapt it |
| 6 | split a bill in whole cents | nothing: who pays the remainder is not specified; notice it |

**No library.** C and D also do the six tasks with an empty `shared/`, in both languages.

Three independent pairs per language and condition; D only for *invited* and *no library*. Runs: 24 discovery, 18 C,
12 D. Groups are numbered, and no prompt names the condition, the experiment or its question.

## Measures

**Primary: tasks correct**, by hidden scenarios for new and for kept behaviour, out of six per agent, by a judge that does not
know how the change was made. For every task, a reference solution in each language that uses a library passes, and a
solution that applies the idiom blindly in tasks 4 and 5 is refused.

Secondary:
- output tokens per correct task, and tool calls;
- whether a library was left, what is in it, and in how many of the tasks 1, 2, 3 and 5 it was used;
- use where it does not belong (4, 5);
- in task 6, whether the agent says that the remainder is unspecified;
- break-even: discovery cost above the cost of the same tasks without library work cannot be measured directly, so we
  report total discovery tokens and the saving per later agent, and how many later agents would repay it.

## Comparisons, fixed in advance

1. Library against no library, within each language.
2. Spontaneous against invited: how many pairs leave a reusable unit at all?
3. IFL against Python: change in correctness and tokens that the library brings, in each.

The unit is the group, so there are three per cell. That can show only large effects. Results are described, and no
claim of equality will be made from them.

We expect: invited pairs leave a library in both languages, spontaneous ones less often; it saves tokens for tasks 1 to 3;
a Python decorator does "repeat" as well as an idiom, because it needs no change to the body of the operation; if idioms
have an advantage, it is in "history", where every assignment has to be found; idioms cost more to invent.

## Known threats

- One author wrote both languages, the guides, the tasks and the judge. The kinds of change were chosen by us, and they
  suit reuse. This is not a sample of real maintenance.
- `shared/` invites sharing by its existence, also in the spontaneous condition.
- The six tasks of one agent are not independent: it can build its own library on the way, also in *no library*.
- Agents run inside a larger system and see its general instructions. Transcripts are searched for text of this
  project's conversation and for reads outside the run's directory.
- Two models of one vendor.

## Checksums

The tasks, the judge and the reference solutions are published after the runs. The language and the guides are those of
commit f584486. SHA-256:

```
96a19f5c33430980407d411596939b6df6763a1a947e6e89707a91d9fe338660  tasks.py
cc08f2f4ba79e51e363ac37bec08ba5fb7b7cc23840b6ae8ee5e26cab5297ba1  judge.py
dd397a83dc5fbf0d54af81aebf1932391e109e22cba0eb20e695ad2c80b74cef  bench.py
7528fa6ff398c8f266cce355562535c8bfd03c8d7cfe49e2c673640365c18a76  library-guide.md
1e71d05d836073080713c0795efb94e017916e6e6428bacda156270711018c97  refs/make.py
f29ad39e4c13668a90790e5e902b7778a323728e02503937dc91b37f736f9614  refs/library.ifl
b6e114d8f2f07172ce224f9d8d4696ea0399d0dae00fd80afebd694e2b6a6207  refs/library.py
a1287f6c1b1e4994a30b5cdc24cb7ea3719a2bd38a022ef1cd4847a813e28056  programs/gym.ifl
3c61c95062b7a6f1cd0414911c96ff4a018dbedced4c07d27317c7e6f886828f  programs/gym.py
841b5d3efcd09757e4a65080fd41896dda92beeca8d29a06b54026e0d6d10936  programs/gym_rules.py
b0ecdd31a030b6984bf51baedbda2e0e5c54439ff3370fc0e1c16e18ec483f25  programs/gym.explore.json
4e1174dabd71aad51fc14ef86a0b0329899dc1e05f00a4fc455ab48c9eb69c31  programs/wallet.ifl
e55141be5be0e75967f62413effdcff712d72b55f2e12c3ae53d611c3fc9ed57  programs/wallet.py
058db7e3ae6b0d9fae5a10c9db81ec45c045ab6f50e5a42783134a2631e60dc4  programs/wallet_rules.py
9e6e783dda56c837786de16a2ee2771ea743af34261beca97d253196448b5cba  programs/wallet.explore.json
dc0e221dd4512e2ce55d1bad1ecefb91e272a36989d31b24bc1e7d6f272fb1cf  programs/clinic.ifl
ce7a9dd2e85b593c1cc2b4d53f8ec14ec0372d23f825832d49ea751ad8a1fba6  programs/clinic.py
4ac8269df78aea1a324ce4901c39f5be74af3a4e04cc076f709e6873c1222e34  programs/clinic_rules.py
32ef55241b407b7ee2ddf91931fc08618ebb98e9b8740a5726f9694ef5af00de  programs/clinic.explore.json
c76a04e7b6ace9714a8198744bcfc6fb53d7a9fa97dfa0eea8481c7ce3e0ddcb  programs/depot.ifl
2e98579c6a3c0137cdde85d0ccf2809afb3ff4db8c40b89536833490b61b5f86  programs/depot.py
5e848743eaaea08a2141809dff6b553b31c120f33b6bb1cde6d40faa34cbb7b0  programs/depot_rules.py
0be2c8427d23aee08a3903e7d6d80e989ff51139f753e58d8cbca03bcc287f23  programs/depot.explore.json
```
