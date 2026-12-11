# Architecture

ValueScope has five model stages and two deterministic boundaries.

## Deterministic collection boundary

The Git collector resolves the target commit and its authentic first parent,
reads project documents at the parent revision, computes the real parent-to-target
diff, reads paired file snapshots without checking out either revision, and
collects only history reachable from the parent. Every artifact receives a local
evidence ID and a content hash.

## Model stages

1. `project_profile` records evidence-backed project commitments.
2. `value_hypothesis` produces frozen, falsifiable change hypotheses.
3. `history_association` compares hypotheses with pre-cutoff project history.
4. `evidence_validation` checks the frozen claims against exact code artifacts.
5. `project_ranking` ranks evaluated hypotheses without rewriting them.

Each stage has an independent model role in `configs/models.yaml`, but every
stage uses the same system template in `configs/prompts.yaml`. The model output is
validated before the next stage can run. Unknown or dangling IDs fail the run.
Confirmed decisions may retain explicit follow-up checks for out-of-scope
uncertainty, but the prompt requires `unverified` when a check is necessary to
establish the core claim. Final thresholds and complete project ranking provide
an additional deterministic precision boundary.

## Deterministic decision boundary

The final candidate builder accepts only hypotheses that are confirmed above the
configured evidence threshold, have a non-unrelated change attribution, are
marked issue-worthy by the complete project ranking, and meet the priority
threshold. The builder cannot create a new hypothesis.

## Memory

The only inference memory is a project profile cache keyed by the exact profile
revision and all profile-affecting configuration fingerprints. Previous model
predictions are never read. Historical augmentation uses explicit Git artifacts,
which keeps time boundaries visible and prevents false-positive feedback loops.

