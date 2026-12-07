"""Pytest fixtures and package marker for GridGuardAI ML tests."""

from __future__ import annotations

import pytest

from ml.common.config_loader import load_all_task_contracts, load_ml_config


@pytest.fixture(scope="session")
def ml_cfg():
    return load_ml_config()


@pytest.fixture(scope="session")
def task_contracts(ml_cfg):
    return load_all_task_contracts(ml_cfg)
