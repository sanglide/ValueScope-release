"""Package-specific exceptions."""


class ValueScopeError(Exception):
    """Base exception for expected ValueScope failures."""


class ConfigurationError(ValueScopeError):
    """Raised when configuration is missing or inconsistent."""


class ContractError(ValueScopeError):
    """Raised when a pipeline stage violates its input or output contract."""


class RepositoryError(ValueScopeError):
    """Raised when a Git repository cannot supply a requested artifact."""


class ModelError(ValueScopeError):
    """Raised when a model call or response cannot be used safely."""

