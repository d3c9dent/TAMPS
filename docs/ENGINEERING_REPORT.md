# TAMPS v0.1.0 engineering report

Tang’s Autonomous Mathematical Proof Simplification Harness is an installable POSIX Python application with a separately versioned local Git repository. This report covers the macOS release validation on 2026-11-28. Only public, purpose-written mathematics was used.

## What ships

The director runs a frozen-contract inventory and audit, three concurrent research roles in three rounds, conditional primary-source retrieval, derivation and tool replay, isolated source editing, PDF compilation, fresh independent reviews, targeted repair, atomic promotion, further cycles and final independent assessment. Runtime state includes immutable-by-content versions, fenced attempts, transcript digests, heartbeats, events, recoverable checkpoints and explicit dispositions. An interrupted partial discussion round restarts as a whole cohort; fully sealed rounds can be reused.

The installable command is `tamps`, configuration is `tamps.yaml`, and the private project-store override is `TAMPS_HOME`. PyYAML and jsonschema are package dependencies. SymPy is optional. The CLI exposes init, run, start, status, watch, inspect, history, compare, pause, resume, stop, restore, export, and doctor. The Python process calls a native authenticated Codex app-server with separate ephemeral sessions. Persistent mathematical roles are reconstructed from their recorded exchanges.

TANGO 0.4.0 was inspected at source level, including broker claims, participant binding, round responses, native execution, verifier separation, scheduling and recovery. TAMPS independently implements corresponding design decisions. The inspected TANGO distribution contained no license grant. No TANGO source, prompts or assets were incorporated. There is no TANGO installation prerequisite or wire-level compatibility claim.

## Native mathematical evidence

All three projects negotiated **gpt-6.2-astra**, low reasoning, through Codex CLI **0.171.0-alpha.13.2**. The observations are provider turn receipts and persisted artifacts. A successful model turn count includes preflight, MAIN, literature and reviewer roles. Reported tokens include provider input overhead and any cached-input tokens.

- **Telescoping demonstration.** 58 distinct successful native sessions completed three cycles using 804,171 reported tokens. Each cycle had nine real research responses. Each round had a positive three-way intersection of native turn lifetimes. Three revisions were accepted after a total of 6 independent reviews of the promoted candidates. A repair was necessary in the first cycle. The configured three-cycle limit produced BUDGET_EXHAUSTED. [Audit record](native-telescoping.json)
- **Checkpoint and continuation.** The first development run stopped at four cycles with three accepted versions. Raising its validation ceiling to six resumed the existing paper. The final audit found 112 successful native sessions, six completed cycles, 5 accepted revisions and 10 reviews of promoted versions, with 1,729,027 reported tokens. Its disposition was BUDGET_EXHAUSTED. [Audit record](native-resumption.json)
- **Convergence control.** A separate paper proved equality reflexivity for every real x. Two complete cycles left its proof intact. Both final reviewers judged the proof valid, but one raised a documentation issue concerning the current cycle’s missing assessment in the summarized history. The veto prevented convergence. The final-review packet was corrected to include the current and earlier assessments, receipt-backed discussion counts, the stopping threshold and exact blocking findings. Mandatory vetoes were retained. The director recorded CONVERGED on the third completed cycle after new independent final reviews. The original proof remained the accepted version. The project used 57 successful sessions, 563,979 reported tokens and 4 final reviewer turns across its launches. [Audit record](native-control.json)

The telescoping example’s frozen contract protected the theorem for every integer n ≥ 0 and every finite real sequence, including the empty sum. It also protected both stated lemmas. Its first accepted revision used induction on the prefix and one endpoint cancellation. The exported third revision used the identity

```tex
a_0 + \sum_{k=1}^n a_k
  = \sum_{j=0}^n a_j
  = \sum_{k=1}^n a_{k-1} + a_n.
```

Subtracting the two outer expressions proves the theorem, including n = 0. Both lemmas and their own proofs remain present. The theorem lost both named lemma dependencies; observed maximum graph depth fell from one to zero. The paper grew from 117 to 204 proof tokens and remained one A4 page. The exported PDF passed its stored SHA-256 check. Rendered baseline and revised pages were also inspected for legibility and visible layout defects.

The reader can reproduce the journal audit with `python scripts/audit_run.py /path/to/release-example --require-e2e`. For the reflexivity control omit `--require-e2e`: that flag requires an actual accepted modification, while the control intentionally retains its original proof. Native runs used successive development snapshots. The completed test suite additionally covers subsequent hardening for interruption, reinstatement of an old source tree, PDF geometry, receipt accounting and review packets.

## Software and tool validation

- **129 automated tests passed**, zero skips, on ARM macOS with Python 3.13.9 and a working OS sandbox. Native protocol tests use a scripted stdio peer. Mathematical regressions use scripted assessments to test gate control flow. The separately audited native projects establish live execution.
- Coverage includes cross-round isolation and sharing, rejected short proofs, strengthened hypotheses, weakened conclusions, lost quantitative estimates, longer structural improvements, conditional sources, exact edits, independent reviews, computational disagreement, repair, stale responses, duplicate MAIN prevention, actual director-process death, cohort recovery, checkpoint restore, pause/resume, separate budgets and convergence, and export.
- pdfLaTeX, XeLaTeX, LuaLaTeX, BibTeX, Biber, Python and SymPy ran in the actual macOS sandbox. Tests detected second-page crop changes and allowed additional pages with unchanged physical format. The telescoping derivation required no essential CAS calculation. The software separately tested symbolic execution and reproduction.
- A live public Crossref query returned nine bibliographic records. A separate public DOI probe retrieved 11,692 characters and a numbered theorem from a Springer Nature original article. The query transmitted only public terms. Bibliographic records alone cannot support an external proof step.
- Ruff and mypy passed. Setuptools built the wheel and source distribution. Strict Twine metadata checks passed. Editable install, regular wheel installation and a source-distribution installation were checked. The tagged archive contains only tracked release files. The dependency advisory check reported no known vulnerabilities for the nine pinned runtime/symbolic dependency versions at validation time.
- The release includes GitHub Actions for Python 3.10–3.13, real Linux tool integration, packaging and dependency auditing. Hosted Actions jobs were not run locally. Linux Bubblewrap, SageMath, Mathematica and Lean remain runtime-dependent and were not exercised on this host. Publication scans cover tracked filenames, host paths and common credential signatures.

## Scope and use

Model-based verification can miss mathematical errors. Inferred proof dependencies are approximate, especially for custom environments, implicit arguments and joint proofs. Repeated stylistic or strategically equivalent candidates can still consume cycles even when the source hash changes. Configure a suitable stopping budget. No global proof minimality or formal verification is claimed. Large papers remain subject to the model context window and source bundle limits. The host OS sandbox, installed toolchains and authenticated Codex provider are trusted dependencies.

Start in the extracted repository. Use a Python virtual environment and install the pinned configuration if you want to reproduce the tested dependency set.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -c configs/constraints-tested.txt -e '.[symbolic]'
tamps doctor
tamps run examples/telescoping/main.tex --name telescoping --config configs/example-bounded.yaml
tamps export telescoping --output ./telescoping-export
```

The local Git tag is `v0.1.0`. The repository and wheel use the official TAMPS/tamps naming. PyPI returned HTTP 404 for tamps on the check date. Multiple GitHub owners already use the repository name; the designated owner was unspecified. The host lacked `gh`. No GitHub push or package-index publication was performed. The private-repository publication commands and tag-verification procedure are in [the release guide](release.md).
