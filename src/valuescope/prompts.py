"""Central prompt rendering with one shared system template."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any

from .config import REQUIRED_ROLES, load_yaml_object
from .errors import ConfigurationError
from .util import canonical_json, sha256_text


@dataclass(frozen=True)
class RenderedPrompt:
    """One fully rendered model request."""

    stage: str
    system: str
    user: str


class PromptCatalog:
    """Load and render all prompts from one shared configuration."""

    def __init__(self, prompts_path: Path, taxonomy_path: Path):
        prompt_data = load_yaml_object(prompts_path)
        taxonomy_data = load_yaml_object(taxonomy_path)
        if prompt_data.get("schema_version") != 1:
            raise ConfigurationError("prompts.yaml must use schema_version 1")
        if taxonomy_data.get("schema_version") != 1:
            raise ConfigurationError("taxonomy.yaml must use schema_version 1")
        common = prompt_data.get("common_system")
        tasks = prompt_data.get("tasks")
        if not isinstance(common, str) or not isinstance(tasks, dict):
            raise ConfigurationError("Prompt configuration needs common_system and tasks")
        for stage in REQUIRED_ROLES:
            task = tasks.get(stage)
            if not isinstance(task, dict):
                raise ConfigurationError(f"Missing prompt task {stage}")
            required_fields = ("role", "instructions", "input_template")
            if not all(isinstance(task.get(key), str) for key in required_fields):
                raise ConfigurationError(f"Prompt task {stage} is incomplete")
        self._common = common
        self._tasks = tasks
        self.taxonomy = {
            layer: dict(taxonomy_data.get(layer, {})) for layer in ("l1", "l2", "l3")
        }
        self.prompt_fingerprint = sha256_text(canonical_json(prompt_data))
        self.taxonomy_fingerprint = sha256_text(canonical_json(taxonomy_data))

    def render(self, stage: str, **context: Any) -> RenderedPrompt:
        """Render one stage using the shared system template."""

        task = self._tasks.get(stage)
        if not isinstance(task, dict):
            raise ConfigurationError(f"Unknown prompt stage {stage}")
        safe_context = {key: self._stringify(value) for key, value in context.items()}
        safe_context.setdefault("taxonomy", canonical_json(self.taxonomy))
        try:
            instructions = Template(task["instructions"]).substitute(safe_context)
        except KeyError as exc:
            raise ConfigurationError(
                f"Missing prompt variable {exc.args[0]} for stage {stage}"
            ) from exc
        system = Template(self._common).substitute(
            role=task["role"], instructions=instructions
        )
        try:
            user = Template(task["input_template"]).substitute(safe_context)
        except KeyError as exc:
            raise ConfigurationError(
                f"Missing prompt variable {exc.args[0]} for stage {stage}"
            ) from exc
        return RenderedPrompt(stage=stage, system=system, user=user)

    @staticmethod
    def _stringify(value: Any) -> str:
        if isinstance(value, str):
            return value
        return canonical_json(value)

    def valid_taxonomy_ids(self, layer: str) -> set[str]:
        """Return configured IDs for a value layer."""

        return set(self.taxonomy[layer])

