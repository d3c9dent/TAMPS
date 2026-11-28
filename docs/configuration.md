# The project configuration

`tamps init --config overrides.yaml` merges overrides with packaged defaults when validating settings. The project reads its own `tamps.yaml` on each launch. Unknown fields, invalid types and attempts to disable fixed safeguards are rejected. A nullable field uses YAML `null`.

## Research and sources

- `project.name` is the descriptive project name. The CLI `--name` selects the store directory. Public prompts and CLI use `project.language: en`.
- `research.mode: deep`, `discussion_agents: 3`, `discussion_rounds: 3` and `parallel_execution: true` define the mandatory discussion protocol.
- `literature.policy` accepts `auto`, `always` and `never`. `verify_original_sources` must be true. The director records its search decision every cycle.
- `mathematics.analytic_derivation` and `preserve_theorem_contract` must be true. `symbolic_computation`, `numerical_experiments` and `counterexample_search` control research planning and computation requests.
- `tools.allowed_adapters` permits named mathematical tools. Defaults are python, sympy, sage and lean. Add mathematica explicitly to authorize local Wolfram execution. Availability also depends on installed programs and sandbox compatibility.
- `verification.independent_reviewers: 2` runs two fresh reviewers by default. Set a count from 2 to 32 and optionally configure additional REVIEW_3, REVIEW_4, etc. roles. Each added role uses the packaged default reviewer settings unless overridden. Contract, proof, compilation and computational reproduction requirements must be true. `auto_repair` permits one targeted reconstruction per candidate. `auto_rollback` must be true; rejection preserves the accepted pointer.

## Convergence and runtime

- `convergence.authority: main_agent` and `final_independent_review: true` are required. `stagnation_cycles` is an integer of at least two. `max_cycles` defaults to null. Any configured positive limit is a budget.
- `models` has seven default entries: MAIN, A, B, C, REVIEW_1, REVIEW_2 and LITERATURE. Each accepts `model` (exact provider model ID or null for the account default) and `reasoning` (null, none, minimal, low, medium, high, xhigh, max or ultra). Availability varies by account, CLI and model. The native handshake must honor the request.
- `runtime.backend: native_codex`, `persistent_state: true`, `auto_checkpoint: true` and `crash_recovery: true` are fixed. `codex_executable` defaults to codex. `agent_timeout_seconds` bounds each turn. `retries` counts additional attempts after a recoverable failure.
- `resources.max_runtime` caps observed active seconds across launches; downtime is excluded. `max_tokens` caps observed provider tokens. `max_cost` caps estimated USD and requires both `runtime.input_usd_per_million` and `runtime.output_usd_per_million`. Set conservative rates appropriate to all configured roles. Rates also enable cost estimates when a cost budget is absent. On resume the current rates apply to all recorded input and output counts. The input rate applies to all input, including cached input. An unpriced run reports a null USD estimate. Incomplete attempts without reported tokens are counted separately. Null means unbounded. Runtime quotas are checked during execution and before dispatch. Concurrent and interrupted calls can incur charges before usage is observable. These limits are local stopping thresholds. The account provider controls billing.
- `security.allow_shell_escape: false`, `publish_manuscripts: false` and `isolate_candidate_workspaces: true` are fixed.
- `TAMPS_HOME` selects the private project store. The default is `.tamps/projects` under the current directory. Use the same directory or absolute project path for subsequent commands. The application reads credentials through the installed Codex client.

## Resumption

Increasing a budget can permit resumption after exhaustion. Model, prompt and input settings participate in memoized-call identities. Changing semantic instructions during a partially completed cycle can produce a checkpoint input mismatch. Use a separate project for a different mathematical contract. Terminal dispositions are CONVERGED, BLOCKED_MATHEMATICS, BLOCKED_RUNTIME, BASELINE_ERROR, BUDGET_EXHAUSTED, PAUSED and STOPPED_BY_USER. A corrected original mathematical claim requires a new baseline.

## Research allocation and manuscript access

`research.question` is an optional operator-supplied research question, up to 4,000 characters. It is available to the research roles and MAIN. The frozen contract and verification gates continue to apply. Use it to call for a particular alternative argument or an exact finite computational check.

`research.context_policy` is `dependency_aware` by default. `complete` disables source selection and quotation-span packing. In either mode all three roles receive every current-cycle preceding response; authors and reviewers receive full applicable source. Each agent can request the original and latest accepted TeX through a bounded continuation of its private native session. The director sends only the two authorized manuscript maps through that channel.

`research.allowed_reasoning` is an optional list of admissible native effort settings. The empty default preserves the fixed effort of each configured role. An entry such as `[low, medium, high]` asks MAIN to select proof-author and reviewer efforts separately with a written rationale. The same authorized review effort applies to each independent reviewer. The native session must attest the exact selected effort and model. Native capability or quota failures remain visible. An alternative backend must support this capability to use adaptive allocation.

See [efficiency measurements and mathematical context](efficiency.md).
