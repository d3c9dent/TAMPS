# Architecture

TAMPS is a Python application with a foreground asynchronous director and a project-local SQLite journal. The public CLI has a native backend. Tests inject scripted backends through the same execution interface. Python never impersonates the authenticated model or calls desktop-only collaboration tools.

## Execution boundaries

- The CLI creates the private project, validates YAML and resolves the entry point. SQLite owns the authoritative accepted version and cycle outcomes.
- The domain workflow owns prompts, cross-round barriers, conditionally retrieved reference evidence, candidate edits and decisions. A stable task key and input digest identify each logical call. A new opaque generation identifies each execution attempt.
- The backend starts an ephemeral Codex app-server session per invocation. Configured identities and reasoning settings are checked against the native response. A journal of role-specific exchanges supplies cross-cycle continuity.
- Model outputs are structured proposals. The manuscript and computation modules implement bounded operations in private staging directories. The director controls publication into the local accepted-version store.
- The review protocol evaluates the frozen contract and candidate proof in fresh sessions. The candidate tree and compiled PDF have digests. Numeric scores, word counts and individual agent declarations cannot promote a version.
- The export command assembles a private snapshot, including the complete human-readable decisions. Public release packaging operates exclusively on repository source.

## Durability

A POSIX advisory file lock grants one MAIN process ownership. SQLite transactions fence completions against the current attempt, enforce unique model sessions, and commit accepted-version pointers and events together. A content-addressed source directory is installed before its version is made visible. A crash between those steps may leave an unreferenced object. Replaying the commit validates the object and reuses the version. The cycle’s base version is pinned before the first discussion. A crash after acceptance can therefore resume against the original cycle inputs. A heartbeat and active-time accounting support monitoring and cancellation. Recovery reuses completed tasks. An interrupted provider request can incur a charge before returning a receipt.

SQLite maintains its own WAL. TAMPS additionally captures a portable database snapshot at acceptance and completed-cycle boundaries. Source trees are retained independently of the database snapshot. The original and currently accepted tree are checked on launch. The restored database must reference intact snapshots. A user can copy the whole private project while quiescent for off-device recovery.

## TANGO compatibility and licensing

The inspected TANGO 0.4.0 distribution exposes a transactional broker in `program/tango.py`, a native CLI backend in `program/codex_backend.py`, a retrying director in `program/autonomous.py` and a supervisor. Its meeting methods reserve, bind and submit individual participants under a context hash. Its execution journals distinguish a claim from an actual receipt. The native-parent guide describes an adapter driven by the parent’s genuine collaboration tools. The autonomous runner launches local Codex sessions itself.

TAMPS adopts these design decisions independently: explicit task ownership, generation-fenced results, distinct transport receipts, round barriers, durable state and a fresh mathematical verifier. The inspected TANGO distribution explicitly records that it contains no license grant. TAMPS includes no TANGO implementation, installer, artwork or prompts and has no TANGO dependency. Compatibility is architectural. The two programs have different schemas and no database interchange or registered TANGO plugin.
