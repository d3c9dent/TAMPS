# TAMPS — Tang’s Autonomous Mathematical Proof Simplification Harness

**Discover simpler proofs. Verify rigorously. Iterate autonomously.**

An autonomous multi-agent research harness for mathematical proof discovery, simplification, independent verification, and iterative LaTeX manuscript optimization.

A shorter manuscript can still require the same estimates. TAMPS looks for a change in the mathematics: a different proof, an identity that replaces several estimates, or an auxiliary lemma the main theorem no longer needs. It imports a mathematical paper, freezes its theorem contract and asks three researchers to look for such changes. It edits and compiles an isolated candidate. Two fresh reviewers reconstruct the mathematics before the director can promote a revision. You can leave a foreground run unattended, inspect the evidence in another terminal and recover from its durable checkpoints.

## Autonomous research workflow

```mermaid
flowchart TD
    input["Input LaTeX manuscript"] --> init["Initialize project and compile original"]
    init --> contract["MAIN and independent auditor freeze the mathematical contract"]
    contract --> load["Load the latest accepted manuscript"]

    subgraph rounds["Three concurrent researchers in each of three rounds"]
        direction TB
        a1["A · Alternative proofs"] --> r1["Round 1 barrier · collect all explorations"]
        b1["B · Structural analysis"] --> r1
        c1["C · Mathematical criticism"] --> r1
        r1 --> a2["A · Cross-examine"]
        r1 --> b2["B · Cross-examine"]
        r1 --> c2["C · Cross-examine"]
        a2 --> r2["Round 2 barrier · share all critiques"]
        b2 --> r2
        c2 --> r2
        r2 --> a3["A · Synthesize"]
        r2 --> b3["B · Synthesize"]
        r2 --> c3["C · Synthesize"]
        a3 --> r3["Round 3 barrier · collect all proposals"]
        b3 --> r3
        c3 --> r3
    end

    load --> a1
    load --> b1
    load --> c1
    r3 --> plan["MAIN selects a strategy"]
    plan --> search{"Literature needed under configured policy?"}
    search -->|Yes| refs["Retrieve primary sources and verify applicability"]
    plan -->|Defer route| decide
    search -->|No| math["Derive the proof and run requested calculations"]
    refs --> math
    math --> draft["Construct candidate and apply LaTeX edits"]
    draft --> build["Compile manuscript and replay calculations"]
    build -->|Checks pass| v1
    build -->|Checks pass| v2

    subgraph verification["Independent mathematical verification"]
        direction TB
        v1["Fresh reviewer I"] --> gate["Five gates · contract, proof, computation, manuscript, simplification"]
        v2["Fresh reviewer II"] --> gate
    end

    gate --> judge{"MAIN disposition under the gates"}
    draft -->|Incomplete| judge
    build -->|Failed check| judge
    judge -->|Accept| checkpoint["Promote revision and checkpoint"]
    judge -->|Targeted repair| draft
    judge -->|Reject| rollback["Retain last accepted version and record failed attempt"]
    checkpoint --> decide{"MAIN assesses remaining research"}
    rollback --> decide
    decide -->|Continue| load
    decide -->|Eligible for convergence| final["Fresh reviewers reconstruct the accepted proof and assess convergence"]
    final --> agree{"Reviewers clear convergence and MAIN agrees?"}
    agree -->|No| load
    agree -->|Yes| converged["Record CONVERGED"]
    decide -->|Mathematical obstruction| stopped["Record actual status and retain accepted work"]
    limits["Scheduler detects a budget limit or runtime failure"] --> stopped
    converged --> export["tamps export · accepted LaTeX, available PDF, audit and research report"]
    stopped --> export
```

Agent A works on alternative proofs. B follows identities, parameters and dependencies. C searches for counterexamples, endpoint failures and lost quantitative information. Each complete round has three independent native calls. Each completed round’s evidence becomes input to the next. Durable role-specific histories span cycles. A reviewer receives a new session, the frozen contract, the accepted and proposed sources, source records, computation evidence and structural comparisons.

The candidate must pass five gates covering contract preservation, proof correctness, computational reproduction, manuscript integrity and substantive simplification. A failed candidate stays in the audit trail. A targeted repair starts a new attempt and repeats verification. MAIN records a mathematical explanation for every disposition. The default convergence rule requires two consecutive completed cycles without substantive improvement, examination of remaining routes, independent final reviews and MAIN’s final decision. The scheduler records a reached cycle, token, time or cost limit as `BUDGET_EXHAUSTED`. An execution failure can suspend the run as `BLOCKED_RUNTIME`. In either case the latest accepted version and its evidence remain available.

## Installation

Use Python 3.10 or later on Linux or macOS. Install a TeX Live or MacTeX distribution providing pdfLaTeX and any packages and bibliography tools your paper uses. Install Bubblewrap on Linux and enable unprivileged user namespaces. On macOS the build uses the system Seatbelt sandbox. Native research requires a signed-in Codex CLI with the supported app-server protocol. The release wheel and source archive also work offline with the Python dependencies installed locally.

```sh
cd TAMPS
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[symbolic]'
codex login status
tamps doctor
```

For the dependency versions used in the local validation, add `-c configs/constraints-tested.txt` to the pip install command. The ordinary doctor lists local tools. To spend model tokens testing all seven roles, their isolation, concurrent execution and a real sandboxed TeX build, run `tamps doctor --live`. Each research launch performs a preflight before transmitting manuscript text.

## Quick start

```sh
tamps run examples/telescoping/main.tex --name telescoping --config configs/example-bounded.yaml
tamps history telescoping
tamps inspect telescoping
tamps export telescoping --output ./telescoping-export
```

This example configuration sets a three-cycle ceiling. One measured run used 804,171 reported tokens over 58 native sessions. Token use varies with the paper, model and number of repairs. The default configuration leaves cycle and token limits open.

The public example begins with a theorem that depends on two endpoint-reindexing lemmas. The empty-sum case belongs to the protected claim. An acceptable replacement must still prove that case. A simpler dependency graph can justify a longer exposition. The example directory also contains a short invalid argument and a longer single-identity derivation.

For your own paper, run `tamps init ./my-paper.tex`, edit the resulting project’s `tamps.yaml` if desired, and run `tamps start my-paper`. The entry file and its statically reachable local dependencies are imported. For dynamic inputs, local classes or supplementary materials, use `--source-root ./paper` on a dedicated manuscript directory. Set `TAMPS_HOME` to an external private directory if it would otherwise fall inside that explicit source root. Raw manuscripts, model exchanges and service logs belong in the private project store.

## Analysis benchmark

The public research benchmark studies the forced backward-Euler heat equation on a periodic grid with arbitrarily varying time steps. The original argument passes through row and column kernel estimates, a weighted convolution lemma and a scalar frequency estimate. The principal theorem controls spatial energy, the discrete Laplacian and the time derivative with explicit constants. Its scope includes complex data, nonzero means, zero diffusivity, two spatial nodes and empty time intervals.

At the frozen v0.2.0 release, MAIN accepted two successive simplifications. The first replaced the frequency and convolution estimates with a physical-space energy balance. The second removed the split between the responses to initial data and forcing. The principal theorem remained byte-for-byte identical, including its constants and endpoint cases.

| Measure | Original | First accepted proof | Final accepted proof |
|---|---:|---:|---:|
| Explicit proof dependency depth | 3 | 0 | 0 |
| Nontrivial auxiliary lemmas | 3 | 0 | 0 |
| Proof tokens | 931 | 904 | 836 |
| Manuscript pages | 2 | 2 | 2 |

Four independent AI mathematical reviews approved the two revisions. The run used **39 native Codex sessions** and **666,098 reported tokens**. After the second improvement it reached its configured two-cycle ceiling and recorded **`BUDGET_EXHAUSTED`**. Mathematical convergence remains open.

Replaying the v0.1.0 heat transcript with its responses held fixed reduced six measured context fields from 381,446 to 272,516 UTF-8 bytes, a **28.6% reduction**. This isolates the change in serialized data. The live v0.1.0 comparison used 793,744 reported tokens and took a different research path. All **153 automated tests passed on each of macOS and Debian ARM64**, with zero skips. The v0.2.0 validation bundle contains the full proofs, reviewer findings, receipt audits and platform test results. [Reproduction instructions](docs/reproduce-validation.md)

<details>
<summary>Earlier benchmark and development runs</summary>

The benchmark compares this proof with a physical-space energy argument. Each candidate must account for the coefficients of both the initial energy and the forcing, including the factors of one half. A correct leading idea can still fail a quantitative or typesetting review. The mathematical evaluation records accepted and rejected attempts separately. [Benchmark and proofs](docs/heat-benchmark.md) · [Reproduce the native experiment](docs/reproduce-validation.md)

On the first compiled v0.1.0 proposal both reviewers reconstructed a physical-space polarization identity. It replaced three auxiliary lemmas with a direct proof, reduced explicit dependency depth from three to zero and changed the proof-token count from 931 to 862. Both manuscripts occupied two pages. A 10.42 pt line overflow blocked promotion of that proposal. The benchmark includes its exact source and review outcome.

The baseline ultimately stopped at the original manuscript after two cycles. In a one-cycle v0.2.0 development run, both reviewers passed all five gates on a different physical-space proof. MAIN promoted it before the cycle ceiling. It preserved the theorem text byte-for-byte, removed all three auxiliary lemmas, and retained two pages. Its proof grew by two tokens (931 to 933). The improvement was the removal of the frequency decomposition and time-kernel convolution argument. The pilot recorded 24 native sessions, 369,749 reported tokens and four calculation receipts.

The nine first-cycle discussion calls on this heat problem consumed 159,517 reported tokens and 223,497 bytes of initial input data on v0.1.0. The v0.2.0 development run used 157,882 tokens and 222,651 bytes for the same nine roles and rounds. Both used the same model and reasoning level. The development run also received an explicit research question, and the generated responses differed. On a separate fixed transcript from the telescoping control, replay reduced the size of the measured context fields from 250,181 to 139,474 bytes. That comparison isolates serialization and context selection. Provider usage includes instructions, schemas, and responses in addition to those fields. [Measurement method](docs/efficiency.md)

</details>

Version 0.2.0 keeps a section index and a version-bound mathematical memory for each private project. The first research round sees the entire current source. In later rounds the harness can project out explicitly marked, unrelated auxiliary proof bodies while keeping theorem statements, the frozen contract and complete cross-round responses. A researcher can request the full accepted and original sources inside the same native session. Independent reviewers receive the complete candidate and accepted manuscripts.

## Working with a project

```sh
tamps status my-paper
tamps watch my-paper
tamps pause my-paper
tamps resume my-paper
tamps compare my-paper --from 0 --to 1
tamps export my-paper --output ./private-export
tamps stop my-paper
```

Version 0 is the imported manuscript. Use `resume` after an interruption or recoverable runtime blocker. Use `stop` for a terminal user decision. An explicit `restore` reinstates the saved database checkpoint after validating the referenced manuscript trees. Close all other project clients before restoring. A recovery copy preserves the prior database. Exports include the source, available verified PDF, contract, cycle evidence, decisions, dependency and complexity comparison, computation records, invocation receipts and a readable report.

## Settings and interfaces

The package ships its complete default `tamps.yaml`. Pass a partial YAML file using `--config` on import or edit the project copy before a run. Mathematical safeguards and the three-by-three discussion protocol are required. Individual roles support a model and reasoning setting. Literature policy defaults to `auto`; `always` and `never` are available. Python and SymPy work locally when installed. The adapter registry also supports SageMath, opt-in Mathematica and Lean. Symbolic and numerical receipts retain the input, actual output and replay evidence.

- [Configuration reference](docs/configuration.md)
- [Runtime, costs and native protocol](docs/runtime.md)
- [Mathematical workflow and review gates](docs/protocol.md)
- [Supported manuscript and calculation formats](docs/manuscripts.md)
- [Architecture and TANGO inspection](ARCHITECTURE.md)
- [v0.1.0 engineering report and control examples](docs/ENGINEERING_REPORT.md)
- [Process interruption and recovery tests](docs/reliability-v02.md)
- [Release and publication procedure](docs/release.md)

## Scientific interpretation and limits

Independent AI mathematical review does not constitute formal machine-checked proof verification. A model can miss a quantifier or accept an invalid argument. A successful compilation checks the TeX artifact. CAS and numerical replays establish only the computation described in their receipts. Inspect the frozen mathematical contract and review arguments before relying on a research result.

The structural dependency graph uses explicit LaTeX environments and references. Semantic reviewers examine implicit dependencies and quantitative strength. Available model context limits how much of a large paper fits in an invocation. The literature adapter reads original arXiv HTML. If it finds no accessible article and has public search terms, it searches Crossref journal and book records and can read numbered sections of supported Springer Nature articles. External results require an exact passage in retrieved full text. Unavailable statements remain unresolved. Convergence concerns the attempted methods and the current contract.

## Privacy, contribution and citation

Manuscript text is transmitted to the configured authenticated Codex provider for research and review. The project store and exports contain private material. Select a directory with appropriate access controls. The native backend uses isolated, text-only roles and the host executes only restricted mathematical and TeX jobs. See [SECURITY.md](SECURITY.md).

Development and testing instructions are in [CONTRIBUTING.md](CONTRIBUTING.md). Cite **TAMPS contributors, TAMPS — Tang’s Autonomous Mathematical Proof Simplification Harness, v0.2.0** using [CITATION.cff](CITATION.cff). Independently authored TAMPS source is distributed under the [MIT License](LICENSE).
