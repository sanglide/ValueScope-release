"""Typed loading and validation for release configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigurationError
from .util import canonical_json, sha256_text

REQUIRED_ROLES = (
    "project_profile",
    "value_hypothesis",
    "history_association",
    "evidence_validation",
    "project_ranking",
)


@dataclass(frozen=True)
class ProviderConfig:
    """Connection information that never contains a credential value."""

    name: str
    protocol: str
    base_url: str
    api_key_env: str

    def api_key(self) -> str:
        """Read the provider credential from the configured environment variable."""

        value = os.getenv(self.api_key_env, "")
        if not value:
            raise ConfigurationError(
                f"Missing environment variable {self.api_key_env} for provider {self.name}"
            )
        return value


@dataclass(frozen=True)
class ModelConfig:
    """One concrete model deployment."""

    name: str
    provider: str
    model_name: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class LimitsConfig:
    """Input size and cardinality limits."""

    max_document_chars: int
    max_diff_chars: int
    max_file_snapshot_chars: int
    max_history_records: int
    max_hypotheses: int


@dataclass(frozen=True)
class ThresholdConfig:
    """Decision thresholds shared across pipeline stages."""

    minimum_profile_confidence: float
    minimum_evidence_confidence: float
    minimum_priority_score: int


@dataclass(frozen=True)
class HistoryConfig:
    """Auditable history source policy."""

    enabled: bool
    include_local_git: bool
    include_github: bool


@dataclass(frozen=True)
class MemoryConfig:
    """Memory policy. Prediction feedback is intentionally unsupported."""

    profile_cache_enabled: bool
    profile_cache_path: Path
    prediction_memory_enabled: bool


@dataclass(frozen=True)
class OutputConfig:
    """Controls potentially large audit fields."""

    include_model_prompts: bool
    include_raw_model_responses: bool


@dataclass(frozen=True)
class AppConfig:
    """Complete validated configuration for one run."""

    providers: dict[str, ProviderConfig]
    models: dict[str, ModelConfig]
    roles: dict[str, str]
    limits: LimitsConfig
    thresholds: ThresholdConfig
    history: HistoryConfig
    memory: MemoryConfig
    output: OutputConfig
    models_fingerprint: str
    pipeline_fingerprint: str

    def model_for_role(self, role: str) -> tuple[ProviderConfig, ModelConfig]:
        """Resolve a stage role to its provider and model."""

        model_key = self.roles.get(role)
        if not model_key:
            raise ConfigurationError(f"No model is configured for role {role}")
        model = self.models[model_key]
        return self.providers[model.provider], model


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigurationError(f"Configuration file does not exist: {path}")
    value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected a YAML object in {path}")
    return value


def _require_mapping(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected mapping at {key}")
    return value


def _positive_int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigurationError(f"Expected a positive integer at {key}")
    return value


def _probability(data: dict[str, Any], key: str) -> float:
    value = data.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ConfigurationError(f"Expected a number at {key}")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ConfigurationError(f"Expected {key} to be between 0 and 1")
    return number


def load_config(models_path: Path, pipeline_path: Path) -> AppConfig:
    """Load and validate provider, model, role, and pipeline settings."""

    model_data = _load_yaml(models_path)
    pipeline_data = _load_yaml(pipeline_path)
    if model_data.get("schema_version") != 1:
        raise ConfigurationError("models.yaml must use schema_version 1")
    if pipeline_data.get("schema_version") != 1:
        raise ConfigurationError("pipeline.yaml must use schema_version 1")

    forbidden = {"api_key", "token", "authorization"}
    for key in _walk_keys(model_data):
        if key.lower() in forbidden:
            raise ConfigurationError(
                f"Secret field {key!r} is forbidden; configure an environment variable name"
            )

    providers: dict[str, ProviderConfig] = {}
    for name, raw in _require_mapping(model_data, "providers").items():
        if not isinstance(raw, dict):
            raise ConfigurationError(f"Provider {name} must be a mapping")
        protocol = str(raw.get("protocol", ""))
        if protocol != "openai_compatible":
            raise ConfigurationError(f"Unsupported protocol for provider {name}: {protocol}")
        base_url = str(raw.get("base_url", "")).rstrip("/")
        api_key_env = str(raw.get("api_key_env", ""))
        if not base_url.startswith("https://") or not api_key_env:
            raise ConfigurationError(f"Provider {name} needs HTTPS base_url and api_key_env")
        providers[name] = ProviderConfig(name, protocol, base_url, api_key_env)

    models: dict[str, ModelConfig] = {}
    for name, raw in _require_mapping(model_data, "models").items():
        if not isinstance(raw, dict):
            raise ConfigurationError(f"Model {name} must be a mapping")
        provider = str(raw.get("provider", ""))
        if provider not in providers:
            raise ConfigurationError(f"Model {name} references unknown provider {provider}")
        max_tokens = raw.get("max_tokens")
        temperature = raw.get("temperature")
        if not isinstance(max_tokens, int) or max_tokens <= 0:
            raise ConfigurationError(f"Model {name} needs positive max_tokens")
        if not isinstance(temperature, (int, float)):
            raise ConfigurationError(f"Model {name} needs numeric temperature")
        models[name] = ModelConfig(
            name=name,
            provider=provider,
            model_name=str(raw.get("model_name", "")),
            temperature=float(temperature),
            max_tokens=max_tokens,
        )
        if not models[name].model_name:
            raise ConfigurationError(f"Model {name} needs model_name")

    roles_raw = _require_mapping(model_data, "roles")
    roles = {str(key): str(value) for key, value in roles_raw.items()}
    for role in REQUIRED_ROLES:
        if roles.get(role) not in models:
            raise ConfigurationError(f"Role {role} must reference a configured model")

    limits_raw = _require_mapping(pipeline_data, "limits")
    limits = LimitsConfig(
        max_document_chars=_positive_int(limits_raw, "max_document_chars"),
        max_diff_chars=_positive_int(limits_raw, "max_diff_chars"),
        max_file_snapshot_chars=_positive_int(limits_raw, "max_file_snapshot_chars"),
        max_history_records=_positive_int(limits_raw, "max_history_records"),
        max_hypotheses=_positive_int(limits_raw, "max_hypotheses"),
    )
    thresholds_raw = _require_mapping(pipeline_data, "thresholds")
    priority = thresholds_raw.get("minimum_priority_score")
    if not isinstance(priority, int) or isinstance(priority, bool) or not 0 <= priority <= 100:
        raise ConfigurationError("minimum_priority_score must be an integer from 0 to 100")
    thresholds = ThresholdConfig(
        minimum_profile_confidence=_probability(
            thresholds_raw, "minimum_profile_confidence"
        ),
        minimum_evidence_confidence=_probability(
            thresholds_raw, "minimum_evidence_confidence"
        ),
        minimum_priority_score=priority,
    )
    history_raw = _require_mapping(pipeline_data, "history")
    history = HistoryConfig(
        enabled=bool(history_raw.get("enabled", True)),
        include_local_git=bool(history_raw.get("include_local_git", True)),
        include_github=bool(history_raw.get("include_github", False)),
    )
    memory_raw = _require_mapping(pipeline_data, "memory")
    memory = MemoryConfig(
        profile_cache_enabled=bool(memory_raw.get("profile_cache_enabled", True)),
        profile_cache_path=Path(str(memory_raw.get("profile_cache_path", ".valuescope/cache"))),
        prediction_memory_enabled=bool(memory_raw.get("prediction_memory_enabled", False)),
    )
    if memory.prediction_memory_enabled:
        raise ConfigurationError(
            "prediction_memory_enabled must remain false; use explicit pre-cutoff history"
        )
    output_raw = _require_mapping(pipeline_data, "output")
    output = OutputConfig(
        include_model_prompts=bool(output_raw.get("include_model_prompts", False)),
        include_raw_model_responses=bool(
            output_raw.get("include_raw_model_responses", False)
        ),
    )
    return AppConfig(
        providers=providers,
        models=models,
        roles=roles,
        limits=limits,
        thresholds=thresholds,
        history=history,
        memory=memory,
        output=output,
        models_fingerprint=sha256_text(canonical_json(model_data)),
        pipeline_fingerprint=sha256_text(canonical_json(pipeline_data)),
    )


def load_yaml_object(path: Path) -> dict[str, Any]:
    """Public loader for prompts, taxonomy, and manifests."""

    return _load_yaml(path)


def _walk_keys(value: Any) -> list[str]:
    keys: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            keys.append(str(key))
            keys.extend(_walk_keys(item))
    elif isinstance(value, list):
        for item in value:
            keys.extend(_walk_keys(item))
    return keys

