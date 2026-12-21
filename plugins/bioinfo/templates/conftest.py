"""Shared fixtures. Copy to tests/conftest.py."""
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


@pytest.fixture
def data_dir() -> Path:
    """Reference data folder (read-only)."""
    return DATA


@pytest.fixture
def outdir(tmp_path: Path) -> Path:
    """Isolated output folder for each test: never write into tests/data."""
    d = tmp_path / "out"
    d.mkdir()
    return d
