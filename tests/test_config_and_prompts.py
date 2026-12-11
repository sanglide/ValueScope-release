from __future__ import annotations

from pathlib import Path

from valuescope.config import REQUIRED_ROLES, load_config
from valuescope.projects import load_manifest
from valuescope.prompts import PromptCatalog

ROOT = Path(__file__).resolve().parents[1]


def test_models_and_roles_are_centralized() -> None:
    config = load_config(ROOT / "configs/models.yaml", ROOT / "configs/pipeline.yaml")
    assert set(REQUIRED_ROLES).issubset(config.roles)
    assert all(config.roles[role] in config.models for role in REQUIRED_ROLES)
    assert all(provider.api_key_env.endswith("_API_KEY") for provider in config.providers.values())


def test_prompts_share_one_system_template() -> None:
    prompts = PromptCatalog(
        ROOT / "configs/prompts.yaml", ROOT / "configs/taxonomy.yaml"
    )
    profile = prompts.render(
        "project_profile",
        repository="owner/repo",
        base_revision="a" * 40,
        documents=[],
    )
    hypothesis = prompts.render(
        "value_hypothesis",
        repository="owner/repo",
        base_revision="a" * 40,
        target_revision="b" * 40,
        cutoff="2026-01-01T00:00:00+00:00",
        max_hypotheses=8,
        profile={"summary": "x", "commitments": []},
        change={"evidence_id": "CHG001", "diff": "example"},
    )
    shared_rule = "Separate code fact, executable behavior, stakeholder outcome"
    assert shared_rule in profile.system
    assert shared_rule in hypothesis.system
    assert profile.system.count("Follow these rules for every task") == 1
    assert hypothesis.system.count("Follow these rules for every task") == 1
    assert "L1_SD_ACTION" not in profile.system
    assert "L1_SD_ACTION" in profile.user


def test_project_manifest_preserves_the_existing_project_list() -> None:
    projects = load_manifest(ROOT / "examples/projects.yaml")
    assert len(projects) == 14
    assert any(item.repository == "formbricks/formbricks" for item in projects)
    assert len({item.slug for item in projects}) == len(projects)

