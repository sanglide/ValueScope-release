# Project Scanning and GitHub Issue Reporting Standard

## 1. Repository Selection Criteria

The sampling frame is the 1,000 public, non-archived, non-fork GitHub repositories
with the most Stars on one recorded UTC snapshot date. Sort by Stars in descending
order and use `owner/name` as the tie-break. Criteria 1-5 apply within this frame;
Criterion 6 applies to the final cohort.

1. **Active maintenance.** During the previous 180 days, the default branch must
   contain at least one non-bot production-code commit, or the project must publish
   a non-prerelease version. Documentation-only, test-only, generated-only,
   formatting-only, translation-only, and dependency-only changes do not count.
2. **Community impact.** The repository must have at least 5,000 GitHub Stars at
   the snapshot time.
3. **Active public issue channel.** GitHub Issues must accept external reports. At
   least three issue threads in the previous 180 days must contain a non-bot reply
   from someone other than the author. Bot actions alone do not count.
4. **Relevant functionality.** The project must implement a concrete user or
   administrator workflow involving data, permissions, collaboration, automation
   or AI, transactions, governance, accessibility, or user control. Record the
   workflow, affected stakeholder, and one supporting documentation or source path.
5. **Sufficient ValueScope inputs.** The previous 365 days must contain at least
   12 commits with an authentic first parent and a production-code change. Exclude
   merge-only and non-production changes. Each selected diff must change at most
   30 files and remain within the configured 90,000-character limit.
6. **Cohort diversity.** Label each selected repository by application domain,
   primary technical stack, and governance mode. The final cohort must follow the
   quotas and limits below.

For each decision, record the repository, snapshot time, evidence for Criteria
1-6, and `include`, `exclude`, or `uncertain`.

### Final cohort selection

1. Apply Criteria 1, 2, 3, and 5 to the 1,000-repository sampling frame.
2. Exclude the 14 repositories previously used for development or exploration.
3. Randomly order the remaining repositories using the fixed random seed `2026`.
   Record the seed so the same sample can be reproduced.
4. Review Criterion 4 in the randomized order. At the same time, assign the
   repository's domain, primary stack, and governance mode.
5. Select eight repositories from each domain, for 48 repositories in total:

| Domain | Quota |
|---|---:|
| Personal data, content, and document management | 8 |
| Collaboration, community, and platform governance | 8 |
| Developer, API, data, and AI tools | 8 |
| Business, payments, forms, and scheduling | 8 |
| Infrastructure, administration, security, and observability | 8 |
| Creative, educational, scientific, and public-interest software | 8 |

The final cohort must cover at least four primary stack families and all three
governance modes when eligible candidates exist. No stack may exceed 40% of the
cohort, no GitHub owner may contribute more than two repositories, and each product
family may contribute only one repository.

After selecting 48 repositories, keep the next four eligible repositories in each
domain as a 24-repository reserve list. A reserve may replace a selected repository
only when the selected repository is ineligible, unavailable, duplicated, unsafe to
study, or technically impossible to scan. Never replace a repository because
ValueScope finds no issue or produces an uninteresting result.

Criterion 4 does not need to be evaluated for every repository that passes the
automatic checks. Stop after the main and reserve quotas are filled. If a quota
cannot be filled, report the shortfall instead of silently changing the rule.

## 2. Existing Reference Projects and Issue Records

### 2.1 Existing 14-project reference cohort

These projects were used during exploration and development. They remain useful
for comparison and further scanning, but they must not be described as an
exhaustive or prospectively selected sample.

| Functional level | Projects | Main value-risk entry points |
|---|---|---|
| Personal data and self-hosting | [Actual Budget](https://github.com/actualbudget/actual), [Immich](https://github.com/immich-app/immich), [Paperless-ngx](https://github.com/paperless-ngx/paperless-ngx), [Memos](https://github.com/usememos/memos), [AppFlowy](https://github.com/AppFlowy-IO/AppFlowy), [LocalSend](https://github.com/localsend/localsend) | Financial correctness, media and document control, backup, deletion, synchronization, and local data ownership |
| Multi-user collaboration and platform governance | [Zulip](https://github.com/zulip/zulip), [Mattermost](https://github.com/mattermost/mattermost), [Mastodon](https://github.com/mastodon/mastodon), [Formbricks](https://github.com/formbricks/formbricks), [Twenty](https://github.com/twentyhq/twenty) | Organizational permissions, content visibility, notifications, survey data, roles, and sharing |
| Developer and AI tools | [Hoppscotch](https://github.com/hoppscotch/hoppscotch), [Open WebUI](https://github.com/open-webui/open-webui) | Credentials, model access, tool authorization, import and export, and error diagnosability |
| Transactions and time coordination | [Cal.com / cal.diy](https://github.com/calcom/cal.diy) | Payment amounts, time zones, booking information, account administration, and notifications |

### 2.2 Existing issue-reporting cases

This table reproduces the user-maintained issue log. It is not automatically
synchronized with GitHub. Update the response notes and status manually whenever
the record is reviewed. The table contains eight records and nine issue URLs
because the Immich record includes an initial issue and a rewritten follow-up.

These cases are an operational record and are not necessarily a subset of the
14-project reference cohort.

| Case | Issue | User-maintained response record | Status |
|---|---|---|---|
| Excalidraw | [#12720](https://github.com/excalidraw/excalidraw/issues/12720) | Received a response and a draft pull request; waiting for the change to be merged into the application. | `Fixing` |
| Directus Docs | [#874](https://github.com/directus/docs/issues/874) | Automatically acknowledged by a bot and linked to the project's internal tracker, Linear `CONT-542`. | `Confirmed` |
| Penpot | [#13317](https://github.com/penpot/penpot/issues/13317) | Received an automated response. | `Pending` |
| Memos | [#6652](https://github.com/usememos/memos/issues/6652) | Received a response and a draft pull request; waiting for the change to be merged into the application. | `Fixing` |
| Formbricks | [#10261](https://github.com/formbricks/formbricks/issues/10261) | The fix was merged after the issue was reported. | `Fixed` |
| Immich | [#33692](https://github.com/immich-app/immich/issues/33692); [#33719](https://github.com/immich-app/immich/issues/33719) | The first issue received a response and a draft pull request, but was closed as `not planned`. A new issue was submitted with a rewritten description, after which the reporting account was blocked by the maintainer involved in the first issue. | `Fixing` |
| Cal.com / cal.diy | [#30644](https://github.com/calcom/cal.diy/issues/30644) | Received a response and two draft pull requests. | `Fixing` |
| Open WebUI | [#35156](https://github.com/open-webui/open-webui/issues/35156) | Closed as `not planned`. | `Rejected` |

## 3. Project Scan and Candidate Selection

For each project, sort eligible commits chronologically, divide them into six
strata, and select the midpoint of each stratum. Record the target and first-parent
SHAs, timestamp, changed files, and diff hash. Replace an unavailable commit only
with the nearest eligible commit in the same stratum, never because its result is
uninteresting.

Run the same stages for every change: project profile, hypothesis generation,
pre-target project history, evidence validation, ranking, and candidate emission.
History may support, contradict, or contextualize a hypothesis but may not rewrite
it. Revision-keyed profile caching is allowed; prediction memory remains disabled.

ValueScope 0.2.0 emits a candidate only when:

- `evidence.status == confirmed`;
- `evidence.confidence >= 0.75`;
- `change_attribution != unrelated`;
- `issue_worthy == true`; and
- `priority_score >= 60`.

These conditions match `configs/pipeline.yaml` and `build_candidates()` in the
release package; the current code has no extra severity threshold. Send every
emitted candidate to human verification without a second manual interest filter.
Merge candidates that describe the same root mechanism and retain the strongest
current evidence.

## 4. Narrow Human Verification

Human verification is limited to factual validation, evidence capture, and issue
preparation. For every automatic candidate, the reviewer must:

1. confirm that the current default branch still contains the reported mechanism;
2. reproduce the behavior in a safe environment, or establish the exact defect
   through current code when runtime reproduction is unnecessary or unsafe;
3. capture a screen recording or approved alternative evidence;
4. check duplicates, existing fixes, issue rules, and security policy; and
5. write or substantively edit the final issue body without private data, unsafe
   actions, or unsupported claims.

The human does not re-score the value hypothesis or decide whether it is important
enough to inspect.

Assign one disposition:

| Disposition | Meaning | Public issue action |
|---|---|---|
| `VERIFIED_REPRODUCED` | The behavior was reproduced safely | Eligible to submit |
| `VERIFIED_CODE` | Current code directly establishes the defect | Eligible with a code-inspection disclosure |
| `DUPLICATE_OR_FIXED` | The mechanism is already reported, fixed, or absent | Do not submit a new issue |
| `BLOCKED` | The reviewer cannot validate it safely or completely | Do not submit |
| `SECURITY_PRIVATE` | The finding may require private security disclosure | Follow `SECURITY.md`; do not post publicly |
| `REJECTED_FACTUAL` | Current evidence contradicts the core claim | Do not submit |

A later `not planned` decision is an issue outcome, not automatically a factual
rejection.

## 5. Screen Recording Standard

Provide a recording whenever the problem is safely observable in a user,
administrator, operator, developer, API, or command-line workflow. Use a disposable
or authorized environment and synthetic data. Show the version, initial state,
shortest trigger, and result; redact private information; preserve the original
file and SHA-256 hash. Prefer 30-120 seconds, and keep the issue understandable
without the recording.

If recording is unsafe or unsuitable, record one exemption: `STATIC_CODE_PROOF`,
`NO_SAFE_RUNTIME_PATH`, `DESTRUCTIVE_OPERATION`, `SECURITY_SENSITIVE`,
`ENVIRONMENT_UNAVAILABLE`, or `PROJECT_DOES_NOT_ACCEPT_MEDIA`. Provide replacement
evidence such as code links, a failing test, an API transcript, or terminal output.

## 6. Issue Drafting and Submission

The final issue is written or substantively edited by a human and follows the
project's template. Otherwise include: summary, affected revision and environment,
reproduction steps, actual behavior, expected behavior, recording or other evidence,
relevant code, and scope limitations. Report one concrete mechanism without model
prompts, raw responses, tokens, private data, or unsupported consequences.

Immediately before manual submission, recheck the default-branch SHA and search
issues and pull requests by symptom, mechanism, symbol/path, and exact UI or error
text. Open one issue per root mechanism and keep no more than two concurrent
ValueScope-originated reports per project unless maintainers invite more.

## 7. Minimum Records to Preserve

Preserve screening decisions, selected commit SHAs, configuration fingerprints,
machine-readable results, human dispositions, current-branch SHAs, recording
metadata or exemptions, duplicate-search records, issue drafts, and dated issue/PR
outcomes. Never publish `.env`, API tokens, private data, private source material,
or unredacted recordings.
