"""Custom exceptions for GridGuardAI Classical ML."""


class MLContractError(ValueError):
    """Raised when a task contract or dataset input schema is violated."""


class LeakageViolationError(RuntimeError):
    """Raised when forbidden/future/proxy leakage features or split overlaps are detected."""


class ModelValidationError(RuntimeError):
    """Raised when a trained model fails validation or serialization verification."""


class InvalidInputError(MLContractError):
    """Raised when inference or CLI inputs fail schema/contract checks."""


class ModelNotFoundError(FileNotFoundError):
    """Raised when a packaged model artifact or registry entry is missing/corrupted."""
