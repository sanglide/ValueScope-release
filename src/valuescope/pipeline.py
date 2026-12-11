"""End-to-end project-aware ValueScope pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import AppConfig
from .contracts import (
    SCHEMA_VERSION,
    build_candidates,
    normalize_evidence_assessments,
    normalize_history_assessments,
    normalize_hypotheses,
    normalize_profile,
    normalize_ranking,
)
from .errors import RepositoryError
from .git import GitRepository
from .llm import LanguageModel
from .memory import ProfileCache
from .prompts import PromptCatalog
from .util import canonical_json, sha256_text


@dataclass(frozen=True)
class ScanRequest:
    """Stable input contract for one real Git change."""

    repository: str
    repo_path: Path
    target_revision: str
    base_revision: str | None = None


class ValueScopePipeline:
    """Coordinate profile, hypothesis, history, evidence, and ranking stages."""

    def __init__(
        self,
        *,
        config: AppConfig,
        prompts: PromptCatalog,
        llm: LanguageModel,
        cache_root: Path | None = None,
    ):
        self.config = config
        self.prompts = prompts
        self.llm = llm
        self.profile_cache = ProfileCache(
            cache_root or config.memory.profile_cache_path,
            config.memory.profile_cache_enabled,
        )
        self.taxonomy = {
            layer: prompts.valid_taxonomy_ids(layer) for layer in ("l1", "l2", "l3")
        }

    def scan(self, request: ScanRequest) -> dict[str, Any]:
        """Analyze one target commit and return a validated result object."""

        if not request.repository or "/" not in request.repository:
            raise RepositoryError("repository must use the owner/name form")
        repository = GitRepository(request.repo_path)
        target = repository.resolve(request.target_revision)
        first_parent = repository.first_parent(target)
        base = repository.resolve(request.base_revision) if request.base_revision else first_parent
        if base != first_parent:
            raise RepositoryError(
                "base_revision must be the target commit's authentic first parent"
            )
        if not repository.is_ancestor(base, target):
            raise RepositoryError(f"Base {base} is not an ancestor of target {target}")
        cutoff = repository.commit_time(target)

        documents = repository.collect_documents(
            base, self.config.limits.max_document_chars
        )
        change, snapshots = repository.collect_change(
            base,
            target,
            max_diff_chars=self.config.limits.max_diff_chars,
            max_file_chars=self.config.limits.max_file_snapshot_chars,
        )
        profile, profile_cache_hit = self._profile(
            request.repository, base, documents
        )
        hypotheses, no_hypothesis_reason = self._hypotheses(
            repository=request.repository,
            base=base,
            target=target,
            cutoff=cutoff,
            profile=profile,
            change=change,
        )

        history_records: list[dict[str, object]] = []
        history_assessments: list[dict[str, Any]] = []
        evidence_assessments: list[dict[str, Any]] = []
        ranking: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        if hypotheses:
            if self.config.history.enabled and self.config.history.include_local_git:
                history_records = repository.collect_history(
                    base,
                    list(change["changed_files"]),
                    cutoff=cutoff,
                    limit=self.config.limits.max_history_records,
                )
            history_assessments = self._history(
                repository=request.repository,
                cutoff=cutoff,
                hypotheses=hypotheses,
                records=history_records,
            )
            evidence_artifacts = [change, *snapshots]
            evidence_assessments = self._evidence(
                repository=request.repository,
                base=base,
                target=target,
                hypotheses=hypotheses,
                history_assessments=history_assessments,
                artifacts=evidence_artifacts,
            )
            ranking = self._ranking(
                repository=request.repository,
                hypotheses=hypotheses,
                history_assessments=history_assessments,
                evidence_assessments=evidence_assessments,
            )
            candidates = build_candidates(
                hypotheses,
                evidence_assessments,
                ranking,
                minimum_evidence_confidence=(
                    self.config.thresholds.minimum_evidence_confidence
                ),
                minimum_priority_score=self.config.thresholds.minimum_priority_score,
            )

        result = {
            "schema_version": SCHEMA_VERSION,
            "run_metadata": {
                "pipeline_version": "0.2.0",
                "completed_at": datetime.now(timezone.utc).isoformat(),
                "models_fingerprint": self.config.models_fingerprint,
                "pipeline_fingerprint": self.config.pipeline_fingerprint,
                "prompt_fingerprint": self.prompts.prompt_fingerprint,
                "taxonomy_fingerprint": self.prompts.taxonomy_fingerprint,
                "profile_cache_hit": profile_cache_hit,
                "prediction_memory_used": False,
                "history_enabled": self.config.history.enabled,
                "github_history_enabled": self.config.history.include_github,
            },
            "request": {
                "repository": request.repository,
                "repo_path": str(request.repo_path.resolve()),
                "base_revision": base,
                "target_revision": target,
                "cutoff": cutoff,
            },
            "change": {
                "evidence_id": change["evidence_id"],
                "changed_files": change["changed_files"],
                "diff_sha256": change["diff_sha256"],
                "commit_subject_held_out_from_generation": repository.commit_subject(target),
            },
            "profile_documents": [self._without_content(item) for item in documents],
            "project_profile": profile,
            "hypotheses": hypotheses,
            "no_hypothesis_reason": no_hypothesis_reason,
            "history_records": [self._without_content(item) for item in history_records],
            "history_assessments": history_assessments,
            "evidence_artifacts": [
                self._evidence_summary(item) for item in [change, *snapshots]
            ],
            "evidence_assessments": evidence_assessments,
            "project_ranking": ranking,
            "issue_candidates": candidates,
            "result_sha256": "",
        }
        result["result_sha256"] = sha256_text(
            canonical_json({**result, "result_sha256": ""})
        )
        return result

    def _profile(
        self,
        repository: str,
        base: str,
        documents: list[dict[str, object]],
    ) -> tuple[dict[str, Any], bool]:
        cache_key = ProfileCache.key(
            repository=repository,
            revision=base,
            models_fingerprint=(
                self.config.models_fingerprint + self.config.pipeline_fingerprint
            ),
            prompt_fingerprint=self.prompts.prompt_fingerprint,
            taxonomy_fingerprint=self.prompts.taxonomy_fingerprint,
        )
        cached = self.profile_cache.get(cache_key)
        if cached is not None:
            return (
                normalize_profile(
                    cached,
                    document_ids={str(item["evidence_id"]) for item in documents},
                    taxonomy=self.taxonomy,
                    minimum_confidence=(
                        self.config.thresholds.minimum_profile_confidence
                    ),
                ),
                True,
            )
        prompt = self.prompts.render(
            "project_profile",
            repository=repository,
            base_revision=base,
            documents=documents,
        )
        profile = normalize_profile(
            self.llm.complete(prompt),
            document_ids={str(item["evidence_id"]) for item in documents},
            taxonomy=self.taxonomy,
            minimum_confidence=self.config.thresholds.minimum_profile_confidence,
        )
        self.profile_cache.put(cache_key, profile)
        return profile, False

    def _hypotheses(
        self,
        *,
        repository: str,
        base: str,
        target: str,
        cutoff: str,
        profile: dict[str, Any],
        change: dict[str, object],
    ) -> tuple[list[dict[str, Any]], str]:
        prompt = self.prompts.render(
            "value_hypothesis",
            repository=repository,
            base_revision=base,
            target_revision=target,
            cutoff=cutoff,
            max_hypotheses=self.config.limits.max_hypotheses,
            profile=profile,
            change=change,
        )
        return normalize_hypotheses(
            self.llm.complete(prompt),
            commitment_ids={item["id"] for item in profile["commitments"]},
            taxonomy=self.taxonomy,
            max_hypotheses=self.config.limits.max_hypotheses,
        )

    def _history(
        self,
        *,
        repository: str,
        cutoff: str,
        hypotheses: list[dict[str, Any]],
        records: list[dict[str, object]],
    ) -> list[dict[str, Any]]:
        hypothesis_ids = {item["id"] for item in hypotheses}
        if not records:
            return [
                {
                    "hypothesis_id": item["id"],
                    "status": "none",
                    "history_evidence_ids": [],
                    "reasoning": "No eligible pre-cutoff history record was retrieved.",
                }
                for item in hypotheses
            ]
        prompt = self.prompts.render(
            "history_association",
            repository=repository,
            cutoff=cutoff,
            hypotheses=hypotheses,
            history_records=records,
        )
        return normalize_history_assessments(
            self.llm.complete(prompt),
            hypothesis_ids=hypothesis_ids,
            history_ids={str(item["evidence_id"]) for item in records},
        )

    def _evidence(
        self,
        *,
        repository: str,
        base: str,
        target: str,
        hypotheses: list[dict[str, Any]],
        history_assessments: list[dict[str, Any]],
        artifacts: list[dict[str, object]],
    ) -> list[dict[str, Any]]:
        prompt = self.prompts.render(
            "evidence_validation",
            repository=repository,
            base_revision=base,
            target_revision=target,
            hypotheses=hypotheses,
            history_assessments=history_assessments,
            evidence_artifacts=artifacts,
        )
        return normalize_evidence_assessments(
            self.llm.complete(prompt),
            hypothesis_ids={item["id"] for item in hypotheses},
            evidence_ids={str(item["evidence_id"]) for item in artifacts},
        )

    def _ranking(
        self,
        *,
        repository: str,
        hypotheses: list[dict[str, Any]],
        history_assessments: list[dict[str, Any]],
        evidence_assessments: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        history_by_id = {
            item["hypothesis_id"]: item for item in history_assessments
        }
        evidence_by_id = {
            item["hypothesis_id"]: item for item in evidence_assessments
        }
        evaluated = [
            {
                **item,
                "history_assessment": history_by_id[item["id"]],
                "evidence_assessment": evidence_by_id[item["id"]],
            }
            for item in hypotheses
        ]
        prompt = self.prompts.render(
            "project_ranking",
            repository=repository,
            evaluated_hypotheses=evaluated,
        )
        return normalize_ranking(
            self.llm.complete(prompt),
            hypothesis_ids={item["id"] for item in hypotheses},
        )

    @staticmethod
    def _without_content(item: dict[str, object]) -> dict[str, object]:
        return {
            key: value
            for key, value in item.items()
            if key not in {"content", "diff", "base_content", "target_content"}
        }

    @staticmethod
    def _evidence_summary(item: dict[str, object]) -> dict[str, object]:
        summary = ValueScopePipeline._without_content(item)
        if "base_content_sha256" in item:
            summary["base_content_sha256"] = item["base_content_sha256"]
        if "target_content_sha256" in item:
            summary["target_content_sha256"] = item["target_content_sha256"]
        return summary

