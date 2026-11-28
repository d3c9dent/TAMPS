# Manuscripts and mathematical tools

## Import scope

Give TAMPS a UTF-8 TeX entry file. By default the importer copies that file and follows literal local inputs, includes, classes, packages, bibliography files and figures. For example, a paper using `\input{proofs/main}` and `\bibliography{references}` brings those dependencies into the baseline. A neighboring paper stays outside this source closure. Standard packages come from the installed TeX distribution.

Use `--source-root` for projects with dynamically constructed filenames, figure paths declared across files, or supplements that the entry document never reads. Put the complete intended project in a dedicated directory first. This option imports all recognized manuscript files below the directory, including sibling TeX documents and text data. Keep your TAMPS runtime directory outside this root. The importer preserves relative paths and reads regular files. It rejects directory traversal, symbolic links and hidden dependency paths. Runtime trees have limits of 4,000 input files, 64 MiB per file, 256 MiB total input and a 12 MiB UTF-8 model text bundle. An error is visible when a supported bound is exceeded.

The model bundle contains imported text, including TeX, style and class definitions, bibliographies and text data. Binary figures and fonts are copied locally for compilation. A reviewer requiring scientific interpretation of a binary-only figure needs additional accessible mathematical evidence. Private source and build logs belong in the runtime directory.

## Candidate editing and builds

Each candidate starts from the accepted source. The constructor supplies a path and literal before/after strings for each proof edit. Every existing preimage must occur exactly once at the time the edit applies. An empty preimage can create a new TeX file. A failed batch discards the staging tree. Changes to class, package, geometry, spacing and other recognized layout declarations are rejected. Mathematical macros can be added. TeX allows dynamically constructed commands, so the independent reviews must also assess formatting and quantitative scope.

TAMPS builds a separate working copy from scratch. It invokes pdfLaTeX by default. An entry file can select XeLaTeX or LuaLaTeX using a directive on a comment line near its start.

```tex
% !TeX program = xelatex
```

Install the selected engine and its manuscript-specific packages. XeLaTeX requires `xdvipdfmx`. BibTeX or Biber runs when requested by the manuscript. TeX reruns until auxiliary information stabilizes or the pass limit is reached. The build checks unresolved references, citations, repeated labels, fatal engine errors and PDF output. When Poppler’s `pdfinfo` is installed, TAMPS checks the page count against the TeX transcript and records each page’s MediaBox, CropBox, BleedBox, TrimBox, ArtBox and rotation. Gate D compares these measurements with the cycle’s accepted input. If page counts differ, repeated pages of the same format can grow or shrink while the order of physical formats is preserved. A mismatch blocks acceptance. If neither build has geometry evidence, the review records that limitation and uses the source formatting checks. Older receipts with only first-page dimensions receive an explicitly limited comparison. The private output directory receives the PDF and `build.json` with the tool command lines, exit statuses, timing and diagnostics. Document-specific converters, non-UTF-8 sources, arbitrary build scripts and shell-escape packages require an operator-prepared compatible project.

Proof metrics record the approximate labeled dependency graph, the observed graph depth, theorem-environment counts, proof token count, source character count and page count. The graph associates a statement with the proofs before the next statement in the same file. Unlabeled statements get local identifiers, unmapped references remain visible and cycles suppress a finite depth estimate. Agent reviews assess nontriviality, mechanisms, estimates, parameters, uniformity, readability and quantitative strength from the actual proof.

## Execution isolation

macOS uses `sandbox-exec` with an OS deny-by-default profile. Linux uses `bubblewrap` with separate network, PID and filesystem namespaces. Linux installations must allow creation of a user namespace and a working `bwrap` sandbox. Nested environments that prohibit sandbox creation produce a runtime blocker. Installations elsewhere require a supported OS environment.

Each process receives a clean environment, a fresh private working copy, read access to required system toolchains, bounded runtime, file-size and descriptor limits, and no host network access. TeX shell escape is disabled, and TeX input and output are restricted. The TeX Live Biber archive on macOS needs specific trusted helper programs and extraction into its disposable build directory. The operator's tool installations and OS sandbox implementation are trusted components. Large or hostile projects are best run inside a further OS account, container or VM with a disk quota.

## Reproducible calculations

The model can supply an authorized adapter name and source code. TAMPS chooses the executable and arguments. For example, a Python worker can submit this record.

```json
{"adapter": "python", "code": "from fractions import Fraction\nprint(sum(Fraction(1, k*(k+1)) for k in range(1, 8)))"}
```

The exact output is `7/8` for this finite sum. An independent replay runs the same source in a new directory and compares the normalized standard output. The computation record includes the original code, its SHA-256 digest, stdout, stderr, exit status and elapsed time.

- `python` uses the TAMPS interpreter with isolated imports and the standard library.
- `sympy` uses the same interpreter with installed packages. Install the `symbolic` extra.
- `sage` invokes `sage calculation.sage`.
- `mathematica` invokes `wolframscript -file calculation.wls` after explicit authorization through `tools.allowed_adapters`. Wolfram licensing, kernel startup and any required local resources must work within the OS sandbox.
- `lean` invokes `lean calculation.lean`. Any formal-verification claim requires statement-level evidence, complete dependencies, and an audit of axioms or placeholders. A successful subprocess exit records only that the submitted file ran.

Use actual installed tools on PATH. User-home toolchain managers that need to download dependencies or write into host configuration may fail the isolation check. The SageMath, Wolfram and Lean adapters depend on local installations. New trusted adapters can be registered in Python using `tamps.computations.Adapter` and the `adapters` argument to `run_calculation`; exposing one to research workers also requires updating the configuration/protocol allowlist.

Reproducible examples, exact polynomial calculations and finite counterexample searches each have a mathematical scope. Reviewers must check the argument connecting that scope to the protected statement.
