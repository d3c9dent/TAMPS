# Reproducing the heat-equation benchmark

The public paper studies a fully discrete forced heat equation on a periodic mesh with arbitrary positive time steps. The entry file includes the complete proof and needs no network references. The benchmark contract and mathematical outcomes are described in [the mathematical evaluation](heat-benchmark.md).

## Version-pinned native execution

Use a signed-in Codex CLI, an available supported OS sandbox and TeX. Install Python dependencies as in the README. These commands each perform genuine, potentially substantial model work. Run them from the repository root. The command-line entry point resolves the Git revision, extracts tracked files into a fresh directory and verifies each extracted file against its versioned Git blob before and after execution. It starts an isolated Python interpreter with the archived package first on its import path. The emitted provenance records the commit, tree, package version, benchmark and config digests, CLI exit and research disposition.

```sh
python scripts/benchmark_release.py --revision v0.1.0 \
  --paper examples/heat-grid/main.tex --config configs/heat-grid-comparison.yaml \
  --output ../tamps-v010-heat
python scripts/benchmark_release.py --revision v0.2.0 \
  --config configs/heat-grid-validation.yaml --output ../tamps-v020-heat
```

The first command imports the public benchmark into the historical version, which predates its addition to the repository. Both examples use low reasoning, the same named model, two cycles, two reviewers, conditional literature and the same wall-clock ceiling. The v0.2.0 settings explicitly request a different strategy and a bounded computation for a proposed structural identity. All model calls use real execution receipts. Different research trajectories, output lengths, caching and repairs affect runtime token counts. The two-run comparison is an observation on this paper. Runtime return code 2 accompanies a budget or blocker; inspect the saved disposition. If a launch is interrupted, repeat its command with `--resume` and retain the same configuration.

```sh
python scripts/audit_run.py ../tamps-v020-heat/projects/heat-grid
python scripts/measure_run.py ../tamps-v020-heat/projects/heat-grid
tamps export ../tamps-v020-heat/projects/heat-grid --output ../heat-export
```

The audit checks actual session and turn identities, responses and request fingerprints, round barriers and manuscript artifacts. The usage report attributes provider tokens by stage and counts bytes in the JSON packets matched to receipts. Cached input and reasoning output are subsets of provider input/output. Do not add them to reported totals. A run with zero mathematical improvements can still contain valid independent research.

## Release records

The local validation report, full proof versions, quantitative comparisons, authenticated-session receipt IDs, transcripts, review decisions, computation logs and compiled PDFs are supplied beside the tagged release. Full project archives, user-specific paths and unpublished manuscripts are excluded from the public source distribution. The signed-in provider receives the paper used in a live run. The supplied examples contain no private user research.
