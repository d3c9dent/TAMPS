# Computational efficiency and mathematical context

Every accepted current-cycle discussion contains nine answers. Round 1 receives the full accepted TeX. Subsequent rounds receive all previous responses verbatim, with a dependency-selected view of the accepted TeX when the proof structure allows it. Authors receive full accepted source. Fresh independent reviewers receive the complete accepted and candidate manuscripts and the complete frozen contract.

## What is kept

A private content-addressed index retains the labels, references, candidate proof spans and location of each TeX section. Content changes trigger local lexical analysis. Unchanged sections reuse their cached facts. If a label changes its target, its referring sections rebuild their outgoing edges. The old and new graphs identify the transitive set of affected dependents. Insertions can conservatively invalidate additional locations. Accepted version reports reference the exact source tree and the previous version's index.

Scoped discussion preserves the full text of all claims, definitions, macro files and surrounding prose. All frozen hypotheses, endpoints, rates, quantifiers and constant dependencies remain in the packet. When the exact source is present, a longer duplicate quotation can be represented by its Unicode character span in the supplied file. Modified or missing quotations retain their frozen text. The protected statements, every result explicitly mentioned in the round, and their dependency closures retain their proof bodies. A long, disconnected auxiliary proof can be replaced by a visible omission marker and a manifest with its hash. Unknown declared dependencies, unresolved protected identifiers and duplicate labels force complete text. Proof bodies with detectable definitions or other global effects remain visible.

Lexical graphs can miss implicit mathematical dependencies. A role that needs more source returns a reserved request in a free text field of its response schema. The native client then sends the full original and accepted manuscripts to that same private ephemeral thread and requests the answer. This read is a bounded second turn, with zero file, shell, network or MCP tools. The first turn ID, final turn ID, supplemental payload byte count and SHA-256 are recorded. The returned mathematical answer passes the ordinary round barrier. The actual supplemental text stays in the private invocation log. If a backend cannot perform this continuation, the director includes the full text up front. A real two-turn native probe recovered a randomly generated public validation code from an omitted original manuscript and reported 16,883 cumulative tokens. The 132-byte supplemental packet contained only the two manuscript maps.

The private `knowledge/current.json` distinguishes the frozen baseline inventory from protected claims covered by all accepted AI reviews. It includes accepted proof derivations, independent proof reconstructions, exact source hashes, contract assumptions and references to the verification decision. Notes on proposed counterexamples are explicitly provisional. Failed attempts, reviewer obstructions, successful strategies and surviving questions persist across cycles. Exact spelling, punctuation and case variants of a failed strategy are recognized. Trying it again requires new mathematical information. The critic independently assesses that information against the actual prior failure before construction. Semantically equivalent ideas under substantially different names may still need to be recognized by the agents.

Full compiler streams remain in each build receipt. A successful compilation packet sent for review retains its integrity results, geometry, run statuses, stderr and diagnostic lines while avoiding repeated tool startup banners and package listings. Unsuccessful build information remains complete. A targeted repair receives all blocking findings, failed gate details, the previous author submission and MAIN's requested changes.

## Historical overhead

The v0.1.0 three-cycle telescoping run reported **804,171 tokens across 58 separate native sessions**. Its seven preflight turns used 58,162 input and 105 output tokens on small public arithmetic challenges. The 27 discussion calls used 378,948 input and 17,872 output tokens. Eight candidate reviews used 110,168 input and 11,552 output tokens. These figures include substantial provider/session overhead, repeated manuscript and contract data, prior rounds, schema requirements and generated answers. The provider does not separately identify the cost of each internal instruction. Cached input is a subset of reported input.

To isolate packet changes from different mathematical decisions, replay the exact historical requests against the context transformations:

```sh
python scripts/replay_context.py /path/to/recorded-v010-project
```

On the recorded three-cycle telescoping example, the measured UTF-8 canonical JSON sizes of the named fields changed as follows.

- The 27 discussion contract fields used 90,288 bytes originally and 84,159 with identical source quotations bound by span.
- The 27 discussion sources used 35,793 bytes in both representations. That short example supplied no removable proof text.
- Prior-role syntheses used 62,868 bytes originally and 10,374 when retaining prior plans, unresolved lemmas and potential counterexamples.
- The eight compilation fields in review packets used 46,314 bytes originally and 4,740 with summarized successful process output.
- The one targeted repair packet used 14,918 bytes originally and 4,408 after removing passing reviewer inventories.

These named fields total 250,181 original and 139,474 projected bytes. The replay fixes the historical sequence, replies and source versions. It excludes service prompts, tokenization, new instructions, supplemental source requests, variable model outputs, extra review attempts and any change in the number of cycles. Actual resource and scientific outcomes must be measured separately using native receipts.
