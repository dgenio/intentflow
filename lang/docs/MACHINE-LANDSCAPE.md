# Machine-level prior work, and what it takes away

Compiled December 2026 from the papers. "Did not find" means in what we searched. *Abstract*: body not read. **Closed**:
a claim is impossible. **Baseline**: a number to beat or a protocol to copy. **Gap**: not answered there. Language-level
work is in [LANDSCAPE.md](LANDSCAPE.md).

**In short:** every component exists. Models already write unfamiliar bytecode from a supplied specification, and for native
code still do better when a compiler writes the bytes.

## Models at machine level

| Work | Measured | For us |
|---|---|---|
| [RepresentationBench](https://arxiv.org/abs/2612.10079): read, write, repair artifacts in freshly sampled formats | Sampled bytecode with its rules supplied: six of seven models read 97.5–100% and wrote 57.5–100%. Best model, one try against going through a compiler: x86-64 ELF 66.5% and 97.5%; Wasm 91.5% and 95.0%. Ten feedback rounds: 91% and 98% | **Closed**: "models cannot use an unseen ISA", and discovering that they can. **Baseline** |
| [ISA-Bench](https://arxiv.org/abs/2609.22878): 92 tasks on five odd machines | Best of 14 open models 60.9% in five tries; nine solve under 25%; syntax errors lead | **Gap**: its authors list stack machines as omitted |
| [Direct editing of executables](https://arxiv.org/abs/2611.35246) | From bits alone, best model 98.2% of runs, the other five 5–48%. An assembler doubled or tripled three models' results | **Closed**: direct byte editing |
| [LLVM IR generated from specifications](https://arxiv.org/abs/2611.23249) | 20 of 20 artifacts passed, on two small specifications, one model | **Closed**: skipping source as an idea |
| [LLM Compiler](https://arxiv.org/abs/2407.02524): trained on 546 billion tokens of IR and assembly | 77% of an autotuner's gain; disassembly 45% round trip, 14% exact | **Baseline** |
| Token cost | Assembly is [3–6 times](https://arxiv.org/abs/2505.20356) the C; LLVM IR about [3 times](https://arxiv.org/abs/2605.08247) GIMPLE | **Closed**: "lower level is cheaper to write" |
| [BLT](https://arxiv.org/abs/2412.09871): predicts bytes, no tokenizer | Matched compute, 8B: HumanEval 35.4 against 31.1, MBPP 41.8 against 40.2 | **Closed**: byte models as an idea. It wrote Python, not binaries |
| [Tree diffusion](https://arxiv.org/abs/2405.20519) (*abstract*): predicts edits to syntax trees | Graphics programs only | **Closed**: direct edit prediction |

## Instruction sets and encodings

| Work | Measured | For us |
|---|---|---|
| [Bennett, 1987](https://www.cl.cam.ac.uk/techreports/UCAM-CL-TR-129.html) (*abstract*); [Huang and Despain, 1994](https://cecs.uci.edu/~papers/compendium94-03/papers/1994/iccad94/pdffiles/06b_2.pdf) (*abstract*): programs that generate instruction sets | The latter derives instructions, microarchitecture and assembly jointly | **Closed**: discovery from applications, and co-design |
| [ARISE, arXiv 2508.07725](https://arxiv.org/abs/2508.07725): mines RISC-V instructions from assembly patterns | Static size −1.48%, dynamic −3.84%, instructions executed −7.39%; no held-out programs seen | **Baseline**, and a small one |
| [Custom instructions from dataflow graphs](https://cccp.eecs.umich.edu/papers/ntclark-micro03.pdf); [the exact-search version](https://www.epfl.ch/labs/lap/wp-content/uploads/2018/05/AtasuJun03_AutomaticApplicationSpecificInstructionSetExtensionsUnderMicroarchitecturalConstraints_DAC03.pdf) (*abstract*) | Up to 1.87 times faster on ciphers, little on branchy code. No program did as well on another's instructions | **Closed**; transfer is the weak point |
| [Superoperators](https://typeset.io/pdf/optimizing-an-ansi-c-interpreter-with-superoperators-2p3d66qy4e.pdf) (1995) | 1.8–3.1 times faster interpreter; conjectures that about 20 give most of the gain | **Closed**: compound instructions |
| [Java superinstructions](https://mural.maynoothuniversity.ie/10189/1/KC-Optimizations-2005.pdf), chosen from *other* programs | With 512: 1.07–1.75 times; favouring short sequences, 1.19–2.06. [Ertl and Gregg](https://www.eecg.utoronto.ca/~steffan/carg/readings/optimizing-indirect-branch-prediction.pdf) show they cut branch mispredictions far more than dispatches | **Baseline**: copy leave-one-out |
| Compression: [BRISC](https://cwf.github.io/pro/Ernst%20et%20al.%20Code%20compression.pdf), [Thumb](https://www2.cs.arizona.edu/~arvind/papers/lctes02.pdf), [RISC-V C](https://people.eecs.berkeley.edu/~krste/papers/EECS-2016-1.pdf) | Size of gzipped x86 but 12 times slower; 30% smaller but 9–41% more instructions; 25–30% denser | **Closed**: density. It is traded for time |
| [Macro-op fusion](https://arxiv.org/abs/1607.02318) | 5.4% fewer effective instructions, no ISA change | **Baseline**: hardware can fuse simple instructions |
| [Stack against register VM](https://mural.maynoothuniversity.ie/10185/1/KC-Virtual-2008.pdf) | Register: 46% fewer instructions, 26% larger code, 1.48 times faster (1.15 with better dispatch) | **Baseline** for execution; silent on writers |
| [WebAssembly](https://people.mpi-sws.org/~rossberg/papers/Haas,%20Rossberg,%20Schuff,%20Titzer,%20Gohman,%20Wagner,%20Zakai,%20Bastien,%20Holman%20-%20Bringing%20the%20Web%20up%20to%20Speed%20with%20WebAssembly.pdf): typed, compact, one-pass-validated stack code | 85.3% of native x86-64 size | **Baseline**: verifiable machine code exists |
| [TRIPS](https://www.cs.utexas.edu/~skeckler/pubs/asplos09.pdf), dataflow within blocks | Over twice Core 2's cycles on compiled SPEC integer, a third on hand-tuned code; code 11 times Alpha's; nearly 20% of instructions only move data | **Baseline**. [Culler et al.](https://www.cs.cornell.edu/tve/papers-ucb/limits.pdf) blame "run when data is ready" for ignoring the storage hierarchy |
| [Processing in memory](https://arxiv.org/abs/2105.03814) | 93 times a CPU on 13 benchmarks with little synchronisation or floating point | Out of reach here |

## Search and evolvability

| Work | Measured | For us |
|---|---|---|
| Superoptimizers: [Massalin](https://web.stanford.edu/class/cs343/resources/superoptimizer.pdf), [STOKE](https://arxiv.org/abs/1211.0557), [AlphaDev](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10247365/), [SuperCoder](https://arxiv.org/abs/2505.11480) | STOKE 1.6 times `gcc -O3` on one kernel; AlphaDev sort-5 in 42 instructions against 46; SuperCoder 95.0% correct, 1.46 times `-O3` | **Closed**: machine-found code. Massalin already proposed it for judging instruction sets |
| Avida instruction sets: [2002](https://langev.com/pdf/ofria02ieee.pdf), [2013](https://arxiv.org/abs/1309.0719) | Redcode: over 99.7% of nontrivial mutations harmful. Of 25 sets, 17 (registers, labels, search) showed no trend; flexible operands gave 2.9 times the success in one task set | **Closed**: "instruction sets affect evolvability". Expect most changes to do nothing |
| [Software mutational robustness](https://arxiv.org/abs/1204.4224) | 36.8% of mutants pass all tests; no systematic difference between source and assembly | **Closed**: neutrality as a discovery |
| Cartesian GP: [Miller and Smith](https://gpbib.pmacs.upenn.edu/gp-html/MS_IEEETEC_06.html) (*abstract*), [Collins](https://gpbib.pmacs.upenn.edu/gecco2005/docs/p1613.pdf); linear GP: [Hu et al.](https://gpbib.pmacs.upenn.edu/gp-html/Hu_2012_GPEM.html) (*abstract*) | Best with over 95% inactive genes; but on one parity problem random sampling solved about 90% against 20% | **Baseline**: always include random sampling |
| [Defined functions](https://gpbib.pmacs.upenn.edu/gecco1999/GP-466.pdf) (Koza's figures, second-hand); [Pushpop](https://typeset.io/pdf/autoconstructive-evolution-push-pushgp-and-pushpop-21qr3vzaoy.pdf), which evolves its own reproduction | Even-5 parity: 6.5 million evaluations became 0.46 million. Pushpop "often reaches sub-optimal equilibria" | **Closed**: evolved abstractions, self-changing evolution |
| [Self-replicators from random code](https://arxiv.org/abs/2406.19108) (*abstract*) | Arise in several instruction sets, not in one minimal language | **Closed**: Tierra-style emergence |
| [Models as mutators](https://arxiv.org/abs/2606.05408) (*abstract*) | In 87% of chains, over 93% of mutations revisit a known structure; classical mutation does not | **Gap**: which encodings resist this |
| Library learning: [DreamCoder](https://arxiv.org/abs/2006.08381), [Stitch](https://arxiv.org/abs/2211.16605), [Leroy](https://arxiv.org/abs/2410.06438), [Token Sugar](https://arxiv.org/abs/2512.08266) (last three *abstract*) | DreamCoder: 3.7% to 79.6% on text editing. On ordinary Python, 1.04 times compression, or growth counting the library; 799 mined shorthands save at most 15.1% of tokens | **Closed**. Gains shrink on real code |

## Learned executors

| Work | Measured | For us |
|---|---|---|
| [NPI](https://arxiv.org/abs/1511.06279), [Neural Turing Machine](https://arxiv.org/abs/1410.5401), [Neural GPU](https://arxiv.org/abs/1511.08228), [Universal Transformer](https://arxiv.org/abs/1807.03819) | Trained to length 20: NPI sorts 60, then fails; the Turing machine copies 50 and errs at 120. Neural GPU reaches 2,000 bits, but [fails on long carries](https://arxiv.org/abs/1611.00736). Universal Transformer addition at ten times the length: 2% | **Closed**. Random tests hide the failures |
| [CLRS-30](https://arxiv.org/abs/2205.15659); [Chomsky-hierarchy study](https://arxiv.org/abs/2207.02098) | Four times the size: best average 52.3%. 20,910 models: only those with a stack or tape generalised on context-free tasks and above | **Baseline**: extrapolation tests |
| [Looped transformer](https://arxiv.org/abs/2301.13196), [Percepta](https://percepta.ai/blog/can-llms-be-computers) (page partly read) | Interpreters *constructed* in weights, not learned | **Closed**: a transformer as computer |
| [bGPT](https://arxiv.org/abs/2402.19155) | Over 99.99% on a toy CPU, same length range as training | **Closed** in distribution |
| [Latent Programmer, 2012.00377](https://arxiv.org/abs/2012.00377): predicts a discrete latent plan, then the program | 5–7 points over the next best on string tasks | **Closed**: learned intermediate codes |
| [Neural Language Interpreter, 2604.18907](https://arxiv.org/abs/2604.18907): learns primitives and their executor together | 91–100% on three out-of-distribution sequence tasks, where baselines fail | **Closed**: learned language plus machine. **Gap**: ordinary programs |

## Several programs fit

[Brahma](https://people.eecs.berkeley.edu/~sseshia/pubdir/icse10-TR.pdf) (2010) solves for an input that separates candidates
and solved all 25 of its benchmarks. [TiCoder](https://arxiv.org/abs/2208.05950) does this with models: 22 to 54 points better
with one to five simulated answers. [Hazel](https://arxiv.org/abs/1805.00155) (*abstract*) evaluates around holes, and
[Prolog](https://www.swi-prolog.org/pldoc/man?section=attvar) returns residual goals. **Closed** as mechanisms.

## Strongest objections

1. *Compilers already close the gap.* On ELF, C wins by 31 points; on Wasm, direct writing has little left to win.
2. *The rules matter, not the machine.* Random and familiar formats scored alike once specified, so a better ISA has little
   readability left to win.
3. *Mined instructions fit their corpus.* Gains shrink on other programs, and fusion gets some without an ISA.
4. *Evolvability results are fragile.* Avida mostly found no effect; a well-known case for neutrality lost to random sampling.
5. *Co-evolution hides its cause.* Only controls that freeze writer, language or machine say which helped.

## Claims we must not make

- That discovered, compound or compressed instructions are ours, or that density means speed, tokens or correctness.
- That writing machine-level code with models is new, or impossible.
- That neutrality or robustness implies evolvability.
- That a learned executor executes, without longer inputs and adversarial cases.
- That residual programs or distinguishing inputs are a new kind of machine.

## Still open

1. **Does the machine model change what models get right?** We did not find stack, register and dataflow compared as
   *writing* targets with meaning held fixed; Wasm against ELF above also differs in container and encoding. Cheapest:
   one kernel, three encodings with random opcodes and equal-length specifications, 40 tasks, hidden tests, zero and
   three feedback rounds, plus a "write C, compile" arm. If that arm wins, stop.
2. **Do mined instructions help writers on unseen programs?** We did not find this measured for correctness or repair.
   Cheapest: leave-one-family-out with 0, 8 and 32 mined instructions, against equally many random ones.
3. **Does robustness to random mutation predict success under model-made edits?** We did not find the two compared
   across encodings. Cheapest: enumerate every single mutation of 30 small programs in each encoding, without a model;
   then sample model edits on them, with random sampling as control.

## Not verified

Not read: code-compaction work by Debray et al. (refused), the originals by Koza and by Yu and Miller, Holmer's 1993
thesis, and a blog post on models writing executables. A 2024 EVM superinstruction paper was seen only as a listing.
