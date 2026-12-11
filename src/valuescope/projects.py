"""Project manifest loading and repository preparation."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import load_yaml_object
from .errors import ConfigurationError, RepositoryError

REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class ProjectSpec:
    """One public GitHub project in a batch manifest."""

    repository: str
    branch: str

    @property
    def slug(self) -> str:
        """Return a stable local directory name."""

        return self.repository.lower().replace("/", "_").replace("-", "_")

    @property
    def clone_url(self) -> str:
        """Return a credential-free public clone URL."""

        return f"https://github.com/{self.repository}.git"


def load_manifest(path: Path) -> list[ProjectSpec]:
    """Load and validate a project manifest."""

    data = load_yaml_object(path)
    if data.get("schema_version") != 1:
        raise ConfigurationError("Project manifest must use schema_version 1")
    rows = data.get("projects")
    if not isinstance(rows, list):
        raise ConfigurationError("Project manifest needs a projects list")
    projects: list[ProjectSpec] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            raise ConfigurationError(f"Project entry {index} must be a mapping")
        repository = str(raw.get("repository", ""))
        branch = str(raw.get("branch", ""))
        if not REPOSITORY_PATTERN.fullmatch(repository) or not branch:
            raise ConfigurationError(f"Invalid project entry {index}: {repository!r}")
        if repository.lower() in seen:
            raise ConfigurationError(f"Duplicate project {repository}")
        seen.add(repository.lower())
        projects.append(ProjectSpec(repository=repository, branch=branch))
    return projects


def prepare_projects(
    projects: list[ProjectSpec],
    root: Path,
    *,
    update: bool,
) -> list[dict[str, Any]]:
    """Clone missing repositories and optionally fetch existing repositories."""

    root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for project in projects:
        destination = root / project.slug
        if destination.exists():
            if not (destination / ".git").exists():
                raise RepositoryError(f"Destination is not a Git repository: {destination}")
            action = "kept"
            if update:
                _run(
                    [
                        "git",
                        "-C",
                        str(destination),
                        "fetch",
                        "--prune",
                        "origin",
                        project.branch,
                    ]
                )
                action = "fetched"
        else:
            _run(
                [
                    "git",
                    "clone",
                    "--branch",
                    project.branch,
                    "--single-branch",
                    project.clone_url,
                    str(destination),
                ],
                timeout=1800,
            )
            action = "cloned"
        results.append(
            {
                "repository": project.repository,
                "branch": project.branch,
                "path": str(destination.resolve()),
                "action": action,
            }
        )
    return results


def _run(command: list[str], timeout: int = 300) -> None:
    process = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
    )
    if process.returncode != 0:
        detail = process.stderr.strip() or process.stdout.strip()
        raise RepositoryError(f"Command failed: {command[0]} {command[1]}: {detail}")

