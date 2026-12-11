from __future__ import annotations

import subprocess
from pathlib import Path

from valuescope.config import load_config
from valuescope.pipeline import ScanRequest, ValueScopePipeline
from valuescope.prompts import PromptCatalog, RenderedPrompt

ROOT = Path(__file__).resolve().parents[1]


class FormbricksFixtureModel:
    def complete(self, prompt: RenderedPrompt):
        if prompt.stage == "project_profile":
            return {
                "summary": "The project promises predictable and safe survey operations.",
                "commitments": [
                    {
                        "id": "PC001",
                        "statement": "Survey operations should preserve user control.",
                        "l1_value_ids": ["L1_SD_ACTION"],
                        "emergent_l1_values": [],
                        "l2_value_ids": ["HV6"],
                        "emergent_l2_manifestations": [],
                        "l3_value_ids": ["SV1"],
                        "emergent_l3_manifestations": [],
                        "evidence_ids": ["DOC001"],
                        "confidence": 0.8,
                    }
                ],
            }
        if prompt.stage == "value_hypothesis":
            assert "archive_survey" in prompt.user
            assert "ZMcpSurveyIdInput" in prompt.user
            return {
                "hypotheses": [
                    {
                        "id": "H001",
                        "title": "archive_survey does not enforce its required confirmation",
                        "causal_relation": "introduced",
                        "code_fact": (
                            "The description requires confirmation but the schema "
                            "accepts only surveyId."
                        ),
                        "mechanism": (
                            "The handler calls archiveV3Survey without a confirmation gate."
                        ),
                        "stakeholder_impact": (
                            "An automated client can archive an active survey without "
                            "explicit approval."
                        ),
                        "value_implication": (
                            "The flow weakens user control over a high-impact operation."
                        ),
                        "l1_value_ids": ["L1_SD_ACTION"],
                        "emergent_l1_values": [],
                        "l2_value_ids": ["HV6"],
                        "emergent_l2_manifestations": [],
                        "l3_value_ids": ["SV1"],
                        "emergent_l3_manifestations": [],
                        "profile_commitment_ids": ["PC001"],
                        "severity": 0.65,
                        "uncertainties": ["Archiving is recoverable."],
                    }
                ],
                "no_hypothesis_reason": "",
            }
        if prompt.stage == "evidence_validation":
            return {
                "assessments": [
                    {
                        "hypothesis_id": "H001",
                        "status": "confirmed",
                        "confidence": 0.95,
                        "change_attribution": "introduced",
                        "supporting_evidence_ids": ["CHG001", "FILE001"],
                        "reasoning": (
                            "The diff and target file show the description-schema-handler "
                            "mismatch."
                        ),
                        "needed_validation": [],
                    }
                ]
            }
        if prompt.stage == "project_ranking":
            return {
                "ranked": [
                    {
                        "hypothesis_id": "H001",
                        "rank": 1,
                        "priority_score": 91,
                        "issue_worthy": True,
                        "reason": "The executable contract does not enforce the stated safeguard.",
                    }
                ]
            }
        raise AssertionError(f"Unexpected stage {prompt.stage}")


def git(repo: Path, *args: str) -> str:
    process = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return process.stdout.strip()


def test_formbricks_shaped_change_becomes_an_issue_candidate(tmp_path: Path) -> None:
    repo = tmp_path / "formbricks"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.com")
    git(repo, "config", "user.name", "ValueScope Test")
    (repo / "README.md").write_text(
        "# Survey Platform\n\nSurvey operations should preserve user control.\n",
        encoding="utf-8",
    )
    git(repo, "add", "README.md")
    git(repo, "commit", "-q", "-m", "initial project")
    source = repo / "surveys.ts"
    source.write_text(
        """const archiveSurvey = tool({
  name: 'archive_survey',
  description: 'Ask for confirmation before archiving a survey with responses.',
  inputSchema: ZMcpSurveyIdInput,
  handler: async ({ surveyId }) => archiveV3Survey({ surveyId }),
});
""",
        encoding="utf-8",
    )
    git(repo, "add", "surveys.ts")
    git(repo, "commit", "-q", "-m", "add survey archive tool")
    target = git(repo, "rev-parse", "HEAD")

    config = load_config(ROOT / "configs/models.yaml", ROOT / "configs/pipeline.yaml")
    prompts = PromptCatalog(
        ROOT / "configs/prompts.yaml", ROOT / "configs/taxonomy.yaml"
    )
    pipeline = ValueScopePipeline(
        config=config,
        prompts=prompts,
        llm=FormbricksFixtureModel(),
        cache_root=tmp_path / "cache",
    )
    result = pipeline.scan(
        ScanRequest(
            repository="formbricks/formbricks",
            repo_path=repo,
            target_revision=target,
        )
    )

    assert result["request"]["target_revision"] == target
    assert result["run_metadata"]["prediction_memory_used"] is False
    assert result["history_assessments"][0]["status"] == "none"
    assert result["evidence_assessments"][0]["status"] == "confirmed"
    assert len(result["issue_candidates"]) == 1
    candidate = result["issue_candidates"][0]
    assert "archive_survey" in candidate["title"]
    assert "confirmation" in candidate["title"]
    assert candidate["supporting_evidence_ids"] == ["CHG001", "FILE001"]

