# Mathematical research protocol

TAMPS starts by compiling a private copy of the original TeX project. MAIN inventories its principal and supporting results. Every statement has a source file, an exact quotation, a stable identifier, a protection flag and a mathematical description. The description records hypotheses, quantifier order, domains, endpoints, regularity, constant dependence, uniformity, errors, rates, labels and dependencies. A separate reviewer inventories the original and checks for omissions. A failed inventory receives one targeted repair. The original and the frozen contract remain available to all later reviews.

A suspected original mathematical error triggers two independent examinations of the original statement and the proposed counterargument. The director records a baseline error when the reviewers corroborate it. A disagreement suspends the mathematical investigation with the competing evidence available for inspection.

## Discussion and research

Each cycle pins a particular accepted version. The director dispatches three distinct executions for each of three rounds. A proposes alternative proofs, B analyzes structure and C challenges the arguments. Round one explores the same mathematical problem independently. Round two examines all three first-round answers. Round three receives all six preceding answers and develops a replacement proof or a precise account of what remains open. Every role receives its own previous cycles' synthesis and the common research history.

At each barrier TAMPS checks three distinct provider sessions and a common interval in their recorded turn lifetimes. The native backend measures these intervals locally from turn submission through completion. They include provider admission latency. SQLite seals the three winning attempt IDs together before the next round begins.

A restart restores a sealed round without invoking its agents again. If all three overlapping responses reached SQLite just before a crash, recovery can seal and reuse them. A partial round restarts all three participants with the original round inputs. A failed member or disjoint turn lifetimes can trigger a whole-round retry within the configured retry and budget policy. Superseded attempts retain their private transcripts, receipts and recorded usage. Only the winning responses enter the next round.

MAIN selects a strategy after examining the nine responses. It records mathematical obstructions, whether literature is needed, and any proposed computations. A previously failed strategy with the same normalized name requires new evidence. MAIN also evaluates substantive overlap among differently worded proposals. A selects an explicit proof after receiving the research direction and admissible evidence, then submits literal source edits to the director.

## Literature and calculations

With the default `literature.policy: auto`, MAIN decides whether to retrieve original sources. The other supported values are `always` and `never`. The built-in client searches arXiv's Atom API with a fixed public mathematical vocabulary or retrieves papers by validated arXiv identifiers. This limits information sent to the external search service. Public subject keywords and requested IDs still disclose the general direction of the research. Raw manuscripts and free-form search prompts stay out of these requests.

The literature worker receives the retrieved article text and the mathematical contract. It records the source ID, precise result location, hypotheses, conclusion, applicability, limitations and a supporting quotation. The selector requires an exact quotation in the retrieved body before admitting a result. Each record retains the original HTTPS URL and the hash of the retrieved bytes. The reader supports three arXiv documents per search and 65,000 extracted characters per paper. A result absent from that accessible text remains unresolved. A transport failure can be retried after restoring access. [arXiv API manual](https://info.arxiv.org/help/api/user-manual.html) · [arXiv HTML coverage](https://info.arxiv.org/about/accessible_HTML.html)

When no arXiv article body is retrieved and public search terms exist, the client searches Crossref's works API using those same terms. It retains up to ten journal or book discovery records. Up to three journal articles under the supported Springer Nature DOI prefixes `10.1007` and `10.1186` are requested at fixed publisher URLs. An article must identify its own matching DOI and supply numbered full-text sections. A publisher theorem witness needs a verbatim quotation near its matching numbered theorem, lemma, proposition or corollary. Each witness still undergoes mathematical applicability review. The reader excludes publisher abstracts and bibliographies. A Crossref deposit alone cannot supply a proof dependency. Book full text, subscription-only content and publisher layouts outside this parser remain unresolved. [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)

A new external step needs source evidence even when a model recognizes the theorem from memory. Every reviewer checks the mathematical applicability and looks for undeclared dependencies. The verified references for an accepted revision carry forward. A reference outside the built-in collection can remain an explicit obstruction.

Authorized calculations run in isolated processes. Gate C reruns each submitted calculation in a clean work directory and compares normalized output. Scripts, adapter identity, stdout, stderr, exit status and input digests remain available in private receipts. A numerical check can find a counterexample to a universal claim. An analytic proof or a formally verified result with matching scope is required to establish that claim.

## Candidate verification

The author submits a complete derivation and exact source edits against the pinned parent. TAMPS materializes those edits in a separate tree and compiles it. Each reviewer receives the parent source, candidate source, frozen contract, references, tool evidence, compilation report and structural measurements in a fresh session. The construction discussion, author reasoning and the other reviewer's report stay outside that session.

- **A. Contract.** Every reviewer reports a separate comparison for every protected result. Missing coverage, a stronger assumption, a weaker bound or a lost endpoint prevents acceptance.
- **B. Proof.** Each reviewer reconstructs the new argument and checks the affected dependencies, including each newly invoked external result.
- **C. Computations.** TAMPS reproduces computations. Reviewers assess what each computation establishes.
- **D. Manuscript.** TAMPS compiles with shell escape disabled, checks the resulting document and records the build. Reviewers examine source structure, references and changes to layout.
- **E. Simplification.** Reviewers identify concrete differences in the technical mechanisms, estimates, auxiliary parameters, repeated arguments, unresolved assumptions, dependencies, readability and quantitative strength. The lexical graph and page count supplement those comparisons.

MAIN issues a reasoned disposition. Any failed gate prevents promotion even if MAIN requests acceptance. An actionable repair receives one new construction and a full round of verification. The original failed attempt remains in the rejection history. If the candidate reproduces an earlier accepted tree byte for byte, MAIN must identify new mathematical information and explain why reinstating the earlier proof improves the current manuscript. Near-duplicate strategies still require mathematical judgment. A successful version is committed atomically. Separate AI reviewers can share model failure modes. Their reports give scoped mathematical assessments; a proof-assistant run has only the scope of the statement it actually checks.

## Worked mathematical example

The public telescoping manuscript proves, for every integer $n\ge 0$ and real sequence $a_0,\ldots,a_n$,

$$
\sum_{k=1}^{n}(a_k-a_{k-1})=a_n-a_0.
$$

Its original proof invokes one lemma to expand each of the two sums. A direct argument pairs the two occurrences of each interior term. For $n\ge1$, each $a_j$ with $1\le j<n$ occurs positively at $k=j$ and negatively at $k=j+1$. The unmatched contributions are $a_n$ and $-a_0$. For $n=0$ the empty sum and the endpoint difference both vanish. This removes two dependencies and preserves the exact identity and its endpoint.

The sentence “All terms cancel in pairs, so the sum is zero” is shorter. Taking $n=1$, $a_0=0$, and $a_1=1$ gives a sum of one. A second example in the regression suite spells out the matching, the single-summand case and the empty-sum case. Its replacement proof is longer than the original principal proof while eliminating both auxiliary lemmas. The tests use scripted review judgments to exercise the refusal to accept the wrong proof, the targeted repair path, and acceptance of the longer correct proof.

## Convergence

Each completed cycle records the mathematical benefit or the remaining obstruction. MAIN reviews remaining difficult structures and previously untried approaches. It can propose convergence after at least two consecutive complete cycles without an accepted improvement. Fresh independent reviewers examine the accepted manuscript, the original contract and the proposed rationale. MAIN then makes the final decision. A reviewer objection prevents a convergence declaration.

A budget, a runtime failure, an unresolved mathematical obstruction and a user pause have distinct dispositions. A converged report covers the explored strategies, the frozen contract and the resources available for that research run. The search does not establish global minimality.
