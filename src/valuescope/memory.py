"""Revision-keyed project profile cache."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .util import canonical_json, read_json, sha256_text, write_json


class ProfileCache:
    """Cache only project profiles; never feed earlier predictions into a run."""

    def __init__(self, root: Path, enabled: bool):
        self.root = root
        self.enabled = enabled

    @staticmethod
    def key(
        *,
        repository: str,
        revision: str,
        models_fingerprint: str,
        prompt_fingerprint: str,
        taxonomy_fingerprint: str,
    ) -> str:
        """Build an immutable cache key from every profile-affecting input."""

        return sha256_text(
            canonical_json(
                {
                    "repository": repository,
                    "revision": revision,
                    "models_fingerprint": models_fingerprint,
                    "prompt_fingerprint": prompt_fingerprint,
                    "taxonomy_fingerprint": taxonomy_fingerprint,
                }
            )
        )

    def get(self, key: str) -> dict[str, Any] | None:
        """Read a cached profile if enabled and present."""

        path = self.root / f"{key}.json"
        if not self.enabled or not path.exists():
            return None
        return read_json(path)

    def put(self, key: str, profile: dict[str, Any]) -> None:
        """Persist a profile under its immutable key."""

        if self.enabled:
            write_json(self.root / f"{key}.json", profile)

