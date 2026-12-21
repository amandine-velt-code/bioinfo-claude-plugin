"""Fixtures partagées. Copier dans tests/conftest.py."""
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


@pytest.fixture
def data_dir() -> Path:
    """Dossier des données de référence (lecture seule)."""
    return DATA


@pytest.fixture
def outdir(tmp_path: Path) -> Path:
    """Dossier de sortie isolé pour chaque test : jamais d'écriture dans tests/data."""
    d = tmp_path / "out"
    d.mkdir()
    return d
