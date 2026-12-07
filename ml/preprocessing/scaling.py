"""Feature scaling factories (fit-on-train only)."""

from __future__ import annotations

from sklearn.preprocessing import RobustScaler, StandardScaler


def build_scaler(method: str = "standard"):
    """Create a scikit-learn scaler matching ``method`` ('standard' or 'robust')."""
    if method == "standard":
        return StandardScaler()
    if method == "robust":
        return RobustScaler()
    raise ValueError(f"Unsupported scaler method: {method!r}. Expected 'standard' or 'robust'.")
