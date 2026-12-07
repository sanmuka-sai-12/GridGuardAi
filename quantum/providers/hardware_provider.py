"""Optional quantum hardware provider interface using strictly sandboxed env-var credentials (Q10)."""

from __future__ import annotations

import os
from typing import Any

from quantum.circuits import QAOACircuitBundle
from quantum.core.config_loader import QuantumConfig, load_quantum_config
from quantum.core.exceptions import HardwareProviderUnavailableError


def inspect_quantum_provider_status(cfg: QuantumConfig | None = None) -> dict[str, Any]:
    """Safely check hardware provider readiness WITHOUT logging or exposing credentials."""
    cfg = cfg or load_quantum_config()
    hw = cfg.hardware
    enabled = os.getenv(str(hw["enabled_env_var"]), "false").strip().lower() in ("1", "true", "yes")
    has_token = bool((os.getenv(str(hw["token_env_var"])) or "").strip())

    try:
        import qiskit_ibm_runtime  # type: ignore[import-not-found]

        runtime_installed = True
        runtime_ver = getattr(qiskit_ibm_runtime, "__version__", "installed")
    except ImportError:
        runtime_installed = False
        runtime_ver = None

    return {
        "hardware_execution_enabled": enabled,
        "token_configured_in_env": has_token,
        "token_env_var_name": hw["token_env_var"],
        "qiskit_ibm_runtime_installed": runtime_installed,
        "qiskit_ibm_runtime_version": runtime_ver,
        "default_channel": hw["default_channel"],
        "default_backend_name": hw["default_backend_name"],
        "ready_for_real_qpu": bool(enabled and has_token and runtime_installed),
        "fallback_mode": "local_qiskit_aer_simulator",
    }


class IBMQuantumProviderAdapter:
    """Safe QPU submission wrapper (transpile + qubit check + fail-closed fallback to Aer simulator)."""

    def __init__(self, cfg: QuantumConfig | None = None) -> None:
        self.cfg = cfg or load_quantum_config()

    def execute_on_hardware(
        self,
        bundle: QAOACircuitBundle,
        *,
        backend_name: str | None = None,
        shots: int = 1024,
    ) -> dict[str, Any]:
        status = inspect_quantum_provider_status(self.cfg)
        if not status["qiskit_ibm_runtime_installed"]:
            raise HardwareProviderUnavailableError(
                "Optional package 'qiskit-ibm-runtime' is not installed in .venv; local simulator remains active."
            )
        if not status["hardware_execution_enabled"] or not status["token_configured_in_env"]:
            raise HardwareProviderUnavailableError(
                f"Real hardware execution disabled or {self.cfg.hardware['token_env_var']} missing in environment."
            )

        # Lazy import strictly when credentials & package are confirmed present
        from qiskit import transpile
        from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2  # type: ignore[import-not-found]

        token = os.environ[str(self.cfg.hardware["token_env_var"])]
        target_name = backend_name or str(self.cfg.hardware["default_backend_name"])
        service = QiskitRuntimeService(channel=str(self.cfg.hardware["default_channel"]), token=token)
        backend = service.backend(target_name)
        backend_status = backend.status()
        if not getattr(backend_status, "operational", False):
            raise HardwareProviderUnavailableError(f"QPU backend {target_name!r} is currently offline/non-operational.")
        if int(backend.num_qubits) < bundle.num_qubits:
            raise HardwareProviderUnavailableError(
                f"QPU backend {target_name!r} has {backend.num_qubits} qubits < required {bundle.num_qubits}."
            )

        bound = bundle.circuit.assign_parameters([0.5] * (2 * bundle.reps))
        tqc = transpile(bound, backend=backend, optimization_level=2)
        sampler = SamplerV2(mode=backend)
        job = sampler.run([tqc], shots=int(shots))
        result = job.result()
        pub_data = result[0].data
        counts = pub_data.meas.get_counts() if hasattr(pub_data, "meas") else {}
        return {
            "is_real_quantum_hardware": True,
            "backend_name": target_name,
            "job_id": str(job.job_id()),
            "backend_num_qubits": int(backend.num_qubits),
            "transpiled_depth": int(tqc.depth()),
            "counts": counts,
        }
