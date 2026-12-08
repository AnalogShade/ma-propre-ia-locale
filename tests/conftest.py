import pytest

from app_data import AppData, storage


@pytest.fixture(autouse=True)
def isolate_app_data(tmp_path, monkeypatch):
    """Isole les données de test de l’installation et du profil réels."""
    monkeypatch.chdir(tmp_path)
    isolated = AppData(tmp_path / "project", tmp_path / "local")
    isolated.default = tmp_path / "data"
    monkeypatch.setattr(storage, "__dict__", isolated.__dict__)
