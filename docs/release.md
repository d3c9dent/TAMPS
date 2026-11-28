# Release and publication

The current version is v0.2.0. The immutable v0.1.0 baseline is commit e096399. Its repository name is TAMPS, Python distribution and import are tamps, and its installed command is tamps. The default config filename is tamps.yaml. The release includes original MIT-licensed material. TANGO is a design reference. The distribution bundles no third-party runtime, TeX installation or model credentials.

From a clean checkout with the build dependencies installed:

```sh
python scripts/check_publication.py
python -m pytest -q
python -m ruff check src tests scripts
python -m mypy src/tamps
python -m build
python -m twine check dist/*
git archive --format=zip --prefix=TAMPS-v0.2.0/ -o dist/TAMPS-v0.2.0-source.zip v0.2.0
```

The complete tagged local release can also be reproduced using `python scripts/build_release.py --output ../TAMPS-release` in a clean checkout with setuptools, wheel, build and twine installed. It validates both distributions and writes SHA256SUMS.

The tag-triggered Actions workflow validates the package and saves its distributions as workflow artifacts. Deployment to a public package index is a separate owner decision.

## Name checks and owner-authorized GitHub publication

On 2026-11-28 the public PyPI JSON endpoint for tamps returned HTTP 404. Several unrelated owners already had public repositories with the case-insensitive name TAMPS. GitHub repository names are scoped to an owner. This validation was authorized for local release only. The project has no remote. The host has standard Git with the macOS credential helper, no GitHub CLI, and no available noninteractive GitHub HTTPS credential. A read-only GitHub SSH authentication probe returned public-key permission denied. An intended GitHub owner has not been designated. A PyPI lookup neither reserves a name nor guarantees upload permission.

Once the intended owner has authorized a private GitHub publication, run the following from the tagged checkout. Replace YOUR_OWNER with the actual account or organization.

```sh
gh auth status
owner=YOUR_OWNER
gh repo view "$owner/TAMPS" --json nameWithOwner,visibility,url
git status --short
git remote -v
python scripts/check_publication.py
```

Check the authenticated owner’s access. If the target is genuinely absent, create it privately and push the verified branch and tag:

```sh
gh repo create "$owner/TAMPS" --private --source=. --remote=origin --push
git push origin v0.2.0
gh repo view "$owner/TAMPS" --json url,visibility,defaultBranchRef
git rev-parse HEAD
git ls-remote origin refs/heads/main refs/tags/v0.2.0
```

For an existing repo, establish ownership, project identity and compatible history first. A permission error does not establish absence. Retain unrelated repositories and never force-push. The light tag and main branch should match the local release commit when publishing this tagged checkout. Check the PyPI name again before any separately authorized package upload. An authenticated organization member may also need to confirm private-name availability.

Suggested description: An autonomous multi-agent harness for mathematical proof discovery, simplification, verification, and iterative LaTeX manuscript optimization.

Suggested topics: ai-for-science, mathematics, multi-agent, research-agents, mathematical-reasoning, proof-simplification, latex, codex, agent-harness, symbolic-computation, scientific-discovery.
