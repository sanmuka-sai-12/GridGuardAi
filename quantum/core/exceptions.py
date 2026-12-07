"""Domain exceptions for QUBO, Ising, QAOA, Validation, and Hardware Providers."""


class QuantumOptimizationError(RuntimeError):
    """Base error for all GridGuardAI quantum optimization operations."""


class QUBOFormulationError(QuantumOptimizationError):
    """Raised on invalid binary variable setup, dimensions, or QUBO encoding errors."""


class QAOAExecutionError(QuantumOptimizationError):
    """Raised when circuit simulation, parameter tuning, or backend execution fails."""


class QuantumCandidateInfeasibleError(QuantumOptimizationError):
    """Raised when no measured bitstring survives classical AC feasibility validation."""


class HardwareProviderUnavailableError(QuantumOptimizationError):
    """Raised when optional quantum hardware credentials or provider packages are absent."""
