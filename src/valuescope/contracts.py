"""Strict cross-stage input and output contracts."""

from __future__ import annotations

from collections.abc import Iterable
from copy import deepcopy
from typing import Any

from .errors import ContractError

SCHEMA_VERSION = 1
CAUSAL_RELATIONS = {"introduced", "aggravated", "retained_or_exposed", "unrelated"}
HISTORY_STATUSES = {"supports", "contradicts", "contextualizes", "unrelated", "none"}
EVIDENCE_STATUSES = {"confirmed", "rejected", "unverified"}


def _object(value: Any, location: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"Expected object at {location}")
    return deepcopy(value)


def _list(value: Any, location: str) -> list[Any]:
    if not isinstance(value, list):
        raise ContractError(f"Expected list at {location}")
    return deepcopy(value)


def _text(value: Any, location: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ContractError(f"Expected string at {location}")
    result = value.strip()
    if not result and not allow_empty:
        raise ContractError(f"Expected non-empty string at {location}")
    return result


def _number(value: Any, location: str, low: float, high: float) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ContractError(f"Expected number at {location}")
    result = float(value)
    if not low <= result <= high:
        raise ContractError(f"Expected {location} between {low} and {high}")
    return result


def _integer(value: Any, location: str, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise ContractError(f"Expected integer at {location} between {low} and {high}")
    return value


def _priority_score(value: Any, location: str) -> int:
    """Normalize an explicit 0-1 proportion or an integer 0-100 score."""

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ContractError(f"Expected numeric priority score at {location}")
    number = float(value)
    if 0.0 <= number <= 1.0:
        return round(number * 100)
    if 0.0 <= number <= 100.0 and number.is_integer():
        return int(number)
    raise ContractError(f"Expected {location} as 0-1 or an integer from 0 to 100")


def _text_list(value: Any, location: str) -> list[str]:
    items = _list(value, location)
    result = [_text(item, f"{location}[{index}]") for index, item in enumerate(items)]
    if len(result) != len(set(result)):
        raise ContractError(f"Duplicate strings at {location}")
    return result


def _ensure_exact_ids(actual: Iterable[str], expected: set[str], location: str) -> None:
    values = list(actual)
    if len(values) != len(set(values)):
        raise ContractError(f"Duplicate IDs at {location}")
    actual_set = set(values)
    if actual_set != expected:
        missing = sorted(expected - actual_set)
        extra = sorted(actual_set - expected)
        raise ContractError(f"ID mismatch at {location}; missing={missing}, extra={extra}")


def _normalize_layers(
    item: dict[str, Any],
    location: str,
    taxonomy: dict[str, set[str]],
) -> None:
    layer_fields = (
        ("l1_value_ids", "l1"),
        ("l2_value_ids", "l2"),
        ("l3_value_ids", "l3"),
    )
    for field, layer in layer_fields:
        raw_values = _text_list(item.get(field, []), f"{location}.{field}")
        values = [
            value.upper() if value.upper() in taxonomy[layer] else value
            for value in raw_values
        ]
        if len(values) != len(set(values)):
            raise ContractError(f"Duplicate normalized IDs at {location}.{field}")
        unknown = sorted(set(values) - taxonomy[layer])
        if unknown:
            raise ContractError(f"Unknown {layer.upper()} IDs at {location}: {unknown}")
        item[field] = values
    for field in (
        "emergent_l1_values",
        "emergent_l2_manifestations",
        "emergent_l3_manifestations",
    ):
        item[field] = _text_list(item.get(field, []), f"{location}.{field}")
    if not item["l1_value_ids"] and not item["emergent_l1_values"]:
        raise ContractError(f"Every value claim needs an L1 or emergent L1 value at {location}")


def normalize_profile(
    value: Any,
    *,
    document_ids: set[str],
    taxonomy: dict[str, set[str]],
    minimum_confidence: float,
) -> dict[str, Any]:
    """Validate a project profile and all evidence references."""

    profile = _object(value, "profile")
    profile["summary"] = _text(profile.get("summary"), "profile.summary")
    commitments = _list(profile.get("commitments"), "profile.commitments")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(commitments):
        location = f"profile.commitments[{index}]"
        item = _object(raw, location)
        commitment_id = _text(item.get("id"), f"{location}.id")
        if commitment_id in seen:
            raise ContractError(f"Duplicate profile commitment ID {commitment_id}")
        seen.add(commitment_id)
        item["id"] = commitment_id
        item["statement"] = _text(item.get("statement"), f"{location}.statement")
        _normalize_layers(item, location, taxonomy)
        item["evidence_ids"] = _text_list(
            item.get("evidence_ids"), f"{location}.evidence_ids"
        )
        if not item["evidence_ids"]:
            raise ContractError(f"Profile commitment {commitment_id} has no evidence")
        unknown_evidence = sorted(set(item["evidence_ids"]) - document_ids)
        if unknown_evidence:
            raise ContractError(
                f"Profile commitment {commitment_id} cites unknown documents {unknown_evidence}"
            )
        item["confidence"] = _number(
            item.get("confidence"), f"{location}.confidence", 0.0, 1.0
        )
        if item["confidence"] >= minimum_confidence:
            normalized.append(item)
    profile["commitments"] = normalized
    return profile


def normalize_hypotheses(
    value: Any,
    *,
    commitment_ids: set[str],
    taxonomy: dict[str, set[str]],
    max_hypotheses: int,
) -> tuple[list[dict[str, Any]], str]:
    """Validate hypotheses and their profile references."""

    root = _object(value, "hypothesis_output")
    rows = _list(root.get("hypotheses"), "hypothesis_output.hypotheses")
    if len(rows) > max_hypotheses:
        raise ContractError(f"Model returned {len(rows)} hypotheses; maximum is {max_hypotheses}")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows):
        location = f"hypotheses[{index}]"
        item = _object(raw, location)
        hypothesis_id = _text(item.get("id"), f"{location}.id")
        if hypothesis_id in seen:
            raise ContractError(f"Duplicate hypothesis ID {hypothesis_id}")
        seen.add(hypothesis_id)
        item["id"] = hypothesis_id
        for field in (
            "title",
            "code_fact",
            "mechanism",
            "stakeholder_impact",
            "value_implication",
        ):
            item[field] = _text(item.get(field), f"{location}.{field}")
        causal = _text(item.get("causal_relation"), f"{location}.causal_relation")
        if causal not in CAUSAL_RELATIONS:
            raise ContractError(f"Invalid causal relation {causal} at {location}")
        item["causal_relation"] = causal
        _normalize_layers(item, location, taxonomy)
        item["profile_commitment_ids"] = _text_list(
            item.get("profile_commitment_ids", []),
            f"{location}.profile_commitment_ids",
        )
        unknown_commitments = sorted(set(item["profile_commitment_ids"]) - commitment_ids)
        if unknown_commitments:
            raise ContractError(
                f"Hypothesis {hypothesis_id} cites unknown commitments {unknown_commitments}"
            )
        item["severity"] = _number(item.get("severity"), f"{location}.severity", 0.0, 1.0)
        item["uncertainties"] = _text_list(
            item.get("uncertainties", []), f"{location}.uncertainties"
        )
        normalized.append(item)
    no_reason = _text(
        root.get("no_hypothesis_reason", ""),
        "hypothesis_output.no_hypothesis_reason",
        allow_empty=True,
    )
    if not normalized and not no_reason:
        raise ContractError("An empty hypothesis result needs no_hypothesis_reason")
    return normalized, no_reason


def normalize_history_assessments(
    value: Any,
    *,
    hypothesis_ids: set[str],
    history_ids: set[str],
) -> list[dict[str, Any]]:
    """Validate one history assessment per hypothesis."""

    root = _object(value, "history_output")
    rows = _list(root.get("assessments"), "history_output.assessments")
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(rows):
        location = f"history_assessments[{index}]"
        item = _object(raw, location)
        item["hypothesis_id"] = _text(
            item.get("hypothesis_id"), f"{location}.hypothesis_id"
        )
        status = _text(item.get("status"), f"{location}.status")
        if status not in HISTORY_STATUSES:
            raise ContractError(f"Invalid history status {status} at {location}")
        item["status"] = status
        item["history_evidence_ids"] = _text_list(
            item.get("history_evidence_ids", []),
            f"{location}.history_evidence_ids",
        )
        unknown = sorted(set(item["history_evidence_ids"]) - history_ids)
        if unknown:
            raise ContractError(f"Unknown history evidence IDs at {location}: {unknown}")
        if status == "none" and item["history_evidence_ids"]:
            raise ContractError(f"History status none cannot cite evidence at {location}")
        item["reasoning"] = _text(item.get("reasoning"), f"{location}.reasoning")
        normalized.append(item)
    _ensure_exact_ids(
        (item["hypothesis_id"] for item in normalized),
        hypothesis_ids,
        "history_assessments",
    )
    return normalized


def normalize_evidence_assessments(
    value: Any,
    *,
    hypothesis_ids: set[str],
    evidence_ids: set[str],
) -> list[dict[str, Any]]:
    """Validate one evidence decision per hypothesis and all artifact references."""

    root = _object(value, "evidence_output")
    rows = _list(root.get("assessments"), "evidence_output.assessments")
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(rows):
        location = f"evidence_assessments[{index}]"
        item = _object(raw, location)
        item["hypothesis_id"] = _text(
            item.get("hypothesis_id"), f"{location}.hypothesis_id"
        )
        status = _text(item.get("status"), f"{location}.status")
        if status not in EVIDENCE_STATUSES:
            raise ContractError(f"Invalid evidence status {status} at {location}")
        item["status"] = status
        item["confidence"] = _number(
            item.get("confidence"), f"{location}.confidence", 0.0, 1.0
        )
        attribution = _text(
            item.get("change_attribution"), f"{location}.change_attribution"
        )
        if attribution not in CAUSAL_RELATIONS:
            raise ContractError(f"Invalid change attribution {attribution} at {location}")
        item["change_attribution"] = attribution
        item["supporting_evidence_ids"] = _text_list(
            item.get("supporting_evidence_ids", []),
            f"{location}.supporting_evidence_ids",
        )
        unknown = sorted(set(item["supporting_evidence_ids"]) - evidence_ids)
        if unknown:
            raise ContractError(f"Unknown evidence IDs at {location}: {unknown}")
        if status == "confirmed" and not item["supporting_evidence_ids"]:
            raise ContractError(f"Confirmed assessment lacks evidence at {location}")
        item["reasoning"] = _text(item.get("reasoning"), f"{location}.reasoning")
        item["needed_validation"] = _text_list(
            item.get("needed_validation", []), f"{location}.needed_validation"
        )
        normalized.append(item)
    _ensure_exact_ids(
        (item["hypothesis_id"] for item in normalized),
        hypothesis_ids,
        "evidence_assessments",
    )
    return normalized


def normalize_ranking(
    value: Any,
    *,
    hypothesis_ids: set[str],
) -> list[dict[str, Any]]:
    """Validate a complete project-level ranking."""

    root = _object(value, "ranking_output")
    rows = _list(root.get("ranked"), "ranking_output.ranked")
    normalized: list[dict[str, Any]] = []
    for index, raw in enumerate(rows):
        location = f"ranking[{index}]"
        item = _object(raw, location)
        item["hypothesis_id"] = _text(
            item.get("hypothesis_id"), f"{location}.hypothesis_id"
        )
        item["rank"] = _integer(item.get("rank"), f"{location}.rank", 1, max(1, len(rows)))
        item["priority_score"] = _priority_score(
            item.get("priority_score"), f"{location}.priority_score"
        )
        if not isinstance(item.get("issue_worthy"), bool):
            raise ContractError(f"Expected boolean at {location}.issue_worthy")
        item["reason"] = _text(item.get("reason"), f"{location}.reason")
        normalized.append(item)
    _ensure_exact_ids(
        (item["hypothesis_id"] for item in normalized), hypothesis_ids, "ranking"
    )
    ranks = [item["rank"] for item in normalized]
    if len(ranks) != len(set(ranks)):
        raise ContractError("Ranking contains duplicate rank numbers")
    return sorted(normalized, key=lambda item: item["rank"])


def build_candidates(
    hypotheses: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    ranking: list[dict[str, Any]],
    *,
    minimum_evidence_confidence: float,
    minimum_priority_score: int,
) -> list[dict[str, Any]]:
    """Join validated stage outputs into final issue candidates."""

    evidence_by_id = {item["hypothesis_id"]: item for item in evidence}
    ranking_by_id = {item["hypothesis_id"]: item for item in ranking}
    candidates: list[dict[str, Any]] = []
    for hypothesis in hypotheses:
        hypothesis_id = hypothesis["id"]
        assessment = evidence_by_id[hypothesis_id]
        rank = ranking_by_id[hypothesis_id]
        if assessment["status"] != "confirmed":
            continue
        if assessment["confidence"] < minimum_evidence_confidence:
            continue
        if assessment["change_attribution"] == "unrelated":
            continue
        if not rank["issue_worthy"] or rank["priority_score"] < minimum_priority_score:
            continue
        candidates.append(
            {
                "hypothesis_id": hypothesis_id,
                "title": hypothesis["title"],
                "priority_score": rank["priority_score"],
                "rank": rank["rank"],
                "causal_relation": assessment["change_attribution"],
                "severity": hypothesis["severity"],
                "confidence": assessment["confidence"],
                "code_fact": hypothesis["code_fact"],
                "mechanism": hypothesis["mechanism"],
                "stakeholder_impact": hypothesis["stakeholder_impact"],
                "value_implication": hypothesis["value_implication"],
                "l1_value_ids": hypothesis["l1_value_ids"],
                "emergent_l1_values": hypothesis["emergent_l1_values"],
                "l2_value_ids": hypothesis["l2_value_ids"],
                "l3_value_ids": hypothesis["l3_value_ids"],
                "supporting_evidence_ids": assessment["supporting_evidence_ids"],
                "evidence_reasoning": assessment["reasoning"],
                "ranking_reason": rank["reason"],
                "needed_validation": assessment["needed_validation"],
            }
        )
    return sorted(candidates, key=lambda item: (item["rank"], -item["priority_score"]))

