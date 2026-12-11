# ValueScope

ValueScope is a project-aware pipeline for discovering software changes that may
create human-value risks. It builds an evidence-backed project value profile,
generates change hypotheses, checks project-local resolved history, validates
each hypothesis against the exact base and target revisions, and ranks only
traceable issue candidates.

This release contains the reusable discovery pipeline. Paper-specific metrics,
one-off rebuttal scripts, downloaded repositories, raw model transcripts, and
private datasets are intentionally excluded.

## Pipeline

1. Resolve an authentic Git base and target revision without changing the worktree.
2. Build or reuse a revision-keyed project value profile from pre-change documents.
3. Generate multi-layer value hypotheses from the real diff.
4. Retrieve project-local history that existed before the target change.
5. Validate code facts, causal attribution, stakeholder impact, and evidence IDs.
6. Rank confirmed hypotheses and emit issue candidates with a stable JSON contract.

The value layers are parallel annotations:

- L1: primary human values.
- L2: stakeholder-facing manifestations.
- L3: system-facing manifestations.

L2 and L3 never gate L1 discovery. Free-text emergent fields preserve concepts
that the configured taxonomy does not cover.

The repository-selection, batch-scanning, human-verification, screen-recording,
and GitHub issue-submission standard is defined in
[the project scanning and issue reporting protocol](docs/PROJECT_SCAN_AND_ISSUE_REPORTING_PROTOCOL.md).

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Token configuration

Copy `.env.example` to `.env` in the repository root:

```bash
cp .env.example .env
```

Set the environment variable named by the selected provider in
`configs/models.yaml`. For the default configuration, set `DEEPSEEK_API_KEY`.
`GITHUB_TOKEN` is optional and is reserved for supplemental GitHub history
collection. Local Git history works without it.

Tokens are read from the environment only. They are never accepted in YAML,
written to audit files, or printed by the CLI. The `.env` file is ignored by Git.
You may also keep credentials outside this directory and pass `--env-file`.

## Model configuration

All providers, models, and stage-to-model assignments live in
`configs/models.yaml`. To use different models for profiling, hypothesis
generation, history association, evidence validation, and ranking, change only
the `roles` mapping. Prompts do not contain provider or model names.

All prompts live in `configs/prompts.yaml`. Every stage uses one shared system
template plus one stage-specific instruction and input template. The taxonomy is
stored separately in `configs/taxonomy.yaml`, so it is not duplicated across
prompts.

## Scan one real change

```bash
valuescope scan \
  --repo /path/to/repository \
  --repository owner/name \
  --target TARGET_COMMIT \
  --output outputs/result.json
```

The base defaults to the target's first parent. To select a different model
configuration or environment file:

```bash
valuescope --models configs/models.yaml --env-file /secure/path/api.env scan \
  --repo /path/to/repository \
  --repository owner/name \
  --target TARGET_COMMIT \
  --output outputs/result.json
```

## Reproduce the Formbricks discovery

The change that introduced the relevant MCP archive flow is commit
`8826324bdee85b9cb4db9cc4df1c1d9ba3f45d99`.

```bash
valuescope scan \
  --repo /path/to/formbricks \
  --repository formbricks/formbricks \
  --target 8826324bdee85b9cb4db9cc4df1c1d9ba3f45d99 \
  --output outputs/formbricks-archive.json
```

A successful reproduction should emit a confirmed candidate about the mismatch
between the `archive_survey` description and its executable schema or handler.
The exact wording may vary by model. The semantic assertion is covered by the
integration test and can also be checked with:

```bash
valuescope assert-candidate \
  --result outputs/formbricks-archive.json \
  --contains archive_survey \
  --contains confirmation
```

## Project lists

The earlier project-list workflow is preserved in a clean form. Inspect the
included list without network access:

```bash
valuescope projects list --manifest examples/projects.yaml
```

Clone missing repositories into an ignored directory:

```bash
valuescope projects prepare \
  --manifest examples/projects.yaml \
  --root repositories
```

Use `--update` to fetch existing clones. The command never places credentials in
the manifest or a remote URL.

## Output contract

Each result uses `schema_version: 1` and contains:

- exact repository, base, target, cutoff, and content hashes;
- the project profile and its document evidence IDs;
- normalized hypotheses with explicit L1, L2, and L3 fields;
- pre-cutoff history records and per-hypothesis history assessments;
- evidence assessments with valid references to supplied artifacts;
- project-level ranking and final issue candidates;
- configuration and prompt fingerprints for replay.

The pipeline fails on missing IDs, duplicate IDs, unknown taxonomy IDs, dangling
evidence references, invalid causal labels, incomplete stage outputs, or a base
that is not an ancestor of the target.

## Memory decision

ValueScope uses only an immutable project-profile cache. The cache key includes
the repository, profile revision, prompt fingerprint, taxonomy fingerprint, and
model configuration fingerprint. This avoids repeated profiling calls without
allowing a later profile to leak into an earlier change.

Prior model predictions are not read as memory. Analysis history is already
represented by explicit, pre-cutoff Git evidence, which is auditable and less
likely to amplify earlier false positives. Each run result is still saved for
reproducibility, but it does not influence future inference.

## Tests

```bash
pytest
ruff check .
```

The test suite covers configuration, token safety, prompt centralization,
cross-stage ID consistency, profile cache isolation, project manifests, and an
end-to-end Formbricks-shaped fixture.

## Publication notes

Before a public archival release, replace the provisional license field with the
chosen license, add final author and citation metadata, pin the archived dataset
version, and record the release commit and model endpoint dates. Do not publish
`.env`, downloaded repositories, raw private datasets, or local audit outputs.

