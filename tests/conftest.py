import pytest

import openpedalboard.pedals  # noqa: F401  registra pedais


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path_factory, monkeypatch):
    """Biblioteca do app em pasta temporária: testes nunca escrevem no $HOME."""
    monkeypatch.setenv("OPENPEDALBOARD_DATA_DIR", str(tmp_path_factory.mktemp("opb-data")))
