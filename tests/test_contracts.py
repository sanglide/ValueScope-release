from __future__ import annotations

import pytest

from valuescope.contracts import (
    normalize_evidence_assessments,
    normalize_history_assessments,
    normalize_ranking,
)
from valuescope.errors import ContractError


def test_dangling_evidence_reference_fails() -> None:
    with pytest.raises(ContractError, match="Unknown evidence IDs"):
        normalize_evidence_assessments(
            {
                "assessments": [
                    {
                        "hypothesis_id": "H001",
                        "status": "confirmed",
                        "confidence": 0.9,
                        "change_attribution": "introduced",
                        "supporting_evidence_ids": ["FILE999"],
                        "reasoning": "Direct path evidence.",
                        "needed_validation": [],
                    }
                ]
            },
            hypothesis_ids={"H001"},
            evidence_ids={"CHG001"},
        )


def test_each_hypothesis_requires_a_history_row() -> None:
    with pytest.raises(ContractError, match="ID mismatch"):
        normalize_history_assessments(
            {
                "assessments": [
                    {
                        "hypothesis_id": "H001",
                        "status": "none",
                        "history_evidence_ids": [],
                        "reasoning": "No match.",
                    }
                ]
            },
            hypothesis_ids={"H001", "H002"},
            history_ids=set(),
        )


def test_ranking_cannot_drop_a_hypothesis() -> None:
    with pytest.raises(ContractError, match="ID mismatch"):
        normalize_ranking(
            {
                "ranked": [
                    {
                        "hypothesis_id": "H001",
                        "rank": 1,
                        "priority_score": 80,
                        "issue_worthy": True,
                        "reason": "Confirmed and actionable.",
                    }
                ]
            },
            hypothesis_ids={"H001", "H002"},
        )


def test_ranking_normalizes_a_proportional_score() -> None:
    ranking = normalize_ranking(
        {
            "ranked": [
                {
                    "hypothesis_id": "H001",
                    "rank": 1,
                    "priority_score": 0.82,
                    "issue_worthy": True,
                    "reason": "Confirmed and actionable.",
                }
            ]
        },
        hypothesis_ids={"H001"},
    )
    assert ranking[0]["priority_score"] == 82


def test_confirmation_preserves_visible_follow_up_validation() -> None:
    assessments = normalize_evidence_assessments(
        {
            "assessments": [
                {
                    "hypothesis_id": "H001",
                    "status": "confirmed",
                    "confidence": 0.8,
                    "change_attribution": "introduced",
                    "supporting_evidence_ids": ["CHG001"],
                    "reasoning": "The supplied diff is suggestive but incomplete.",
                    "needed_validation": ["Inspect the delegated implementation."],
                }
            ]
        },
        hypothesis_ids={"H001"},
        evidence_ids={"CHG001"},
    )
    assert assessments[0]["status"] == "confirmed"
    assert assessments[0]["needed_validation"] == [
        "Inspect the delegated implementation."
    ]

