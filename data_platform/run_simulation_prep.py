"""CLI entry point for Milestone 11 simulation & optimization data prep."""

from __future__ import annotations

from data_platform.simulation_preparation.sim_prep import run_milestone11


def main() -> int:
    summary = run_milestone11()
    print(
        f"Milestone 11 completed: scenarios={summary['scenarios_count']}, "
        f"optimization_files={summary['optimization_files']}, "
        f"simbench_buses={summary['simbench_buses']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
