"""Custom exceptions for GridGuardAI Digital Twin and MILP optimization."""


class DigitalTwinError(RuntimeError):
    """Base error for Digital Twin subsystem."""


class NetworkLoadError(DigitalTwinError):
    """Raised when SimBench network tables fail to load or form an invalid graph."""


class ForecastIntegrationError(DigitalTwinError):
    """Raised when ML forecast integration or contract validation fails."""


class OptimizationInfeasibleError(DigitalTwinError):
    """Raised cleanly when MILP formulation has no feasible solution."""


class SolverFailureError(DigitalTwinError):
    """Raised when Pyomo/HiGHS solver encounters an error or missing binary."""


class PowerFlowValidationError(DigitalTwinError):
    """Raised when independent power-flow validation detects critical violations."""
