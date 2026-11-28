# Native model execution

TAMPS launches the authenticated OpenAI Codex CLI as a local stdio app server. Version 0.171.0-alpha.13.2 was used for the release validation. A different build must support the v2 thread and turn protocol, ephemeral threads, empty environment lists, tool inventory, structured output and token usage events. The harness fails a request if the runtime cannot attest those capabilities.

Install the CLI separately, sign in with the account intended for the manuscript and inspect its local diagnostics.

```sh
codex --version
codex login status
tamps doctor
```

The start and run commands perform a live preflight. Every configured role answers a public arithmetic challenge in a fresh process and session before receiving manuscript text. The three research turns must have overlapping start and completion intervals, and all session identities must be distinct. Every restart uses a new cohort so that an interrupted probe cannot stand in for a current model execution. Successful login and executable discovery establish only local readiness. The live preflight incurs provider usage.

## Role configuration

Set each role's model and reasoning effort under `models` in `tamps.yaml`. A null model requests the runtime's default and the receipt records the model the runtime negotiated. A named model must match the negotiated model exactly. The provider fallback flag is disabled and a subsequent rerouting event fails the turn. A null reasoning effort uses the runtime default. An explicit effort must match the negotiated value. Use an account-authorized model identifier and a reasoning level it supports.

A research agent's persistent identity is the TAMPS role. The supervisor supplies that role's approved evidence and completed discussion rounds on every turn. Every invocation starts a fresh model context. Reviewers see only the verification packet assembled by the supervisor. Agents have separate native thread and turn identifiers even when they use the same model and account.

## Transmitted data and local access

Model requests go to the configured account's native OpenAI provider. The current manuscript sources, original contract, evidence and proposed changes are transmitted when a role's task needs them. Each packet is recorded in the private project's invocation journal. Provider retention and organizational controls depend on the chosen account. A user should authorize that account for the manuscript before running TAMPS.

The adapter sets a fresh temporary working directory, clears runtime workspace roots and passes an empty environment list. It disables model shell execution, browser access, web search, plugins, hooks, memories, subordinate agents and computer-use features. It checks the negotiated read-only sandbox with network access disabled, verifies fresh thread ancestry, checks for inherited project instructions and enumerates MCP tools and resources before sending each data packet. Available MCP capabilities or client action requests stop execution. Literature retrieval and compilation occur in dedicated harness components.

Only standard account discovery, locale, trust-store and transport environment variables are passed to the CLI. Research prompts contain the provided data objects. Authentication is handled by Codex. TAMPS does not copy account files into research projects. The security boundary assumes a trusted local CLI, operating system and provider configuration. Administratively configured integrations that expose extra capabilities can cause the preflight to fail. A dedicated, signed-in Codex profile without third-party integrations is appropriate for that case.

## Receipts, time and interruption

A successful receipt records the requested and negotiated model, reasoning level, native session and turn IDs, process execution interval, protocol event-stream hash, request/response fingerprints and the provider's reported usage. The three-way concurrency check compares the latest research turn start with the earliest finish. These intervals measure overlapping observable turn lifetimes. They do not measure the provider's internal scheduling.

The receipt includes input and output tokens with cached-input and reasoning-output subsets. The provider's total is counted once. Monetary accounting uses caller-configured rates. The unit tests simulate the stdio peer, exercise cancellation and timeout, and verify rejection of a model substitution, tool use, malformed answers, missing usage and repeated preflight identities. Mock transcripts are restricted to tests.

A timed-out or cancelled call terminates its process group. An interrupted or failed call can still incur provider usage. A partial receipt records any usage already observed, and the provider's own account records govern billing. The supervisor fences recovered attempts and only promotes a verified manuscript. See the release report for the actual public-example execution evidence.

## Auditing a recorded run

From the source repository, run the read-only audit against the private project directory.

```sh
python scripts/audit_run.py /path/to/project --require-e2e
```

The script compares SQLite checkpoints with saved requests, responses, token receipts, source trees, compiled PDFs and recorded calculation inputs. For completed cycles it checks that each response reached every next-round participant behind a barrier. It reports the overlap of each set of three native turn lifetimes. For promoted versions it checks the reviewer packets against accepted text and checks all five reported gates. The output contains counts, durations and artifact SHA-256 fingerprints only, plus the research disposition and standardized role names. Only share even a digest when disclosure of an identical artifact is acceptable.

Exit code 0 means the requested checks passed. Exit code 1 indicates missing or inconsistent evidence. With `--require-e2e`, exit code 2 indicates an intact but incomplete demonstration. Omit that option for a running or interrupted project. Receipts are local consistency evidence; access to the provider's billing records or a separate formalization is a different validation task.
