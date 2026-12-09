import base64
import io
import json
from pathlib import Path

import pytest

import main
from app_data import storage
from memory_database import DATABASE_NAME, MemoryDatabase
from memory_manager import MemoryManager
from memory_migration import prepare_memory
from stable_diffusion_service import StableDiffusionService


def write(folder, name, value):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def test_migration_preserves_every_message_and_legacy_metadata(tmp_path):
    source = tmp_path / "dossier personnalisé"
    storage._save(root=str(source))
    history = [
        {"role": "user", "content": f"Message {index}", "timestamp": "2025-03-01 10:00:00"}
        for index in range(130)
    ]
    original = write(source, "history.json", history)
    original_bytes = original.read_bytes()
    metadata = {"blocked": True, "message_id": 500, "hidden_source": 40, "hidden_through": 500}
    write(source, "user_profile.json", {"nom": "Camille", "_memoire": {"adresse": metadata}})
    write(source, "conversation_episodes.json", {"récit": {"value": "« Une gare. » → « Une affiche. »"}})
    (source / "compressed_context.txt").write_text("Un ancien résumé.", encoding="utf-8")
    confirmed = []

    assert prepare_memory(storage, lambda folder: confirmed.append(folder) or True)
    assert confirmed == [source]
    assert original.read_bytes() == original_bytes
    backups = list((source / "sauvegardes").glob("*/history.json"))
    assert len(backups) == 1 and backups[0].read_bytes() == original_bytes
    assert storage.memory_database.messages()[0] == {**history[0], "message_id": 1}
    assert len(storage.memory_database.messages()) == len(history)
    assert storage.memory_database.read_collection("user_profile.json")["_memoire"]["adresse"] == metadata

    memory = MemoryManager()
    assert memory.compressed_context() == "Un ancien résumé."
    assert memory.user_profile == {"nom": "Camille"}
    assert memory.add_message("user", "Une nouvelle conversation") == 501
    assert len(storage.memory_database.messages()) == len(history) + 1
    assert len(MemoryDatabase(source / DATABASE_NAME).messages()) == len(history)
    assert original.read_bytes() == original_bytes
    assert prepare_memory(storage, lambda _folder: pytest.fail("Une seconde confirmation ne doit pas apparaître"))
    reopened = MemoryManager()
    assert reopened.database_path == storage.memory_database.path
    assert reopened.history[-1]["content"] == "Une nouvelle conversation"


def test_startup_announces_sqlite_only_after_confirmed_migration(monkeypatch):
    write(storage.default, "history.json", [{"role": "user", "content": "Un échange avant la migration."}])
    monkeypatch.setattr(main.sys, "argv", ["main.py", "--console"])
    events = []

    def notify(is_console):
        assert is_console
        assert storage.memory_migrated
        assert MemoryManager().database_path == storage.memory_database.path
        events.append("réussite")

    def run(is_console):
        assert is_console
        events.append("démarrage")
        return 0

    monkeypatch.setattr(main, "_confirm_memory_import", lambda _source, _console: True)
    monkeypatch.setattr(main, "_show_memory_import_success", notify)
    monkeypatch.setattr(main, "_run", run)
    assert main.main() == 0
    assert events == ["réussite", "démarrage"]

    events.clear()
    monkeypatch.setattr(main, "_confirm_memory_import", lambda *_: pytest.fail("Migration déjà terminée"))
    assert main.main() == 0
    assert events == ["démarrage"]


def test_declining_or_failing_migration_keeps_originals(tmp_path):
    source = tmp_path / "données en JSON"
    storage._save(root=str(source))
    original = write(source, "history.json", [{"role": "user", "content": "Un message à garder."}])
    assert prepare_memory(storage, lambda _folder: False) is False
    assert not list(source.glob("sauvegardes"))
    assert not storage.memory_database.path.exists()

    damaged = source / "user_profile.json"
    damaged.write_text('{"nom":', encoding="utf-8")
    with pytest.raises(OSError, match="user_profile.json"):
        prepare_memory(storage, lambda _folder: True)
    assert not storage.memory_database.path.exists()
    assert not (source / DATABASE_NAME).exists()
    assert original.is_file()
    assert damaged.read_text(encoding="utf-8") == '{"nom":'


def test_interrupted_activation_restores_verified_portable_copy(monkeypatch):
    path = write(storage.default, "history.json", [{"role": "user", "content": "À reprendre."}])
    activate = storage.activate_memory

    def interrupted(_prepared):
        raise OSError("Coupure avant activation")

    monkeypatch.setattr(storage, "activate_memory", interrupted)
    with pytest.raises(OSError, match="Coupure"):
        prepare_memory(storage, lambda _folder: True)
    assert path.is_file()
    assert not storage.memory_database.path.exists()
    assert (storage.root / DATABASE_NAME).is_file()

    monkeypatch.setattr(storage, "activate_memory", activate)
    assert prepare_memory(storage, lambda _folder: pytest.fail("La copie a déjà été vérifiée"))
    assert [row["content"] for row in storage.memory_database.messages()] == ["À reprendre."]


def test_legacy_root_and_later_move_include_memory_assets_and_new_images(tmp_path, monkeypatch):
    legacy = storage.project / "data"
    json_history = write(legacy, "history.json", [{"role": "user", "content": "Premier échange"}])
    write(legacy, "settings.json", {"history_context_size": 20})
    attachment = legacy / "attachments" / "note.txt"
    attachment.parent.mkdir(parents=True)
    attachment.write_bytes(b"piece jointe")
    assert prepare_memory(storage, lambda source: source == legacy)
    assert json_history.is_file()
    assert (storage.root / "attachments" / "note.txt").read_bytes() == b"piece jointe"

    def generate(_request, *, timeout):
        encoded = base64.b64encode(b"contenu de l'image").decode()
        return io.BytesIO(json.dumps({"images": [encoded]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", generate)
    memory = MemoryManager()
    memory.add_message("user", "Juste avant le déplacement")
    first = StableDiffusionService().generate_image({"seed": 42})
    assert first["status"] == "success", first["message"]
    first_path = Path(first["image_path"])
    assert first_path.parent == storage.root / "output_images"
    destination = tmp_path / "autre dossier"
    storage.move_to(destination)

    snapshot = MemoryDatabase(destination / DATABASE_NAME)
    assert [row["content"] for row in snapshot.messages()] == ["Premier échange", "Juste avant le déplacement"]
    assert (destination / "output_images" / first_path.name).read_bytes() == b"contenu de l'image"
    assert (destination / "attachments" / "note.txt").read_bytes() == b"piece jointe"
    assert json.loads((destination / "settings.json").read_text(encoding="utf-8"))["history_context_size"] == 20
    second = StableDiffusionService().generate_image({"seed": 43})
    assert second["status"] == "success", second["message"]
    assert Path(second["image_path"]).parent == destination / "output_images"
    memory.add_message("user", "Après le déplacement")
    storage.save_memory_snapshot()
    assert snapshot.messages()[-1]["content"] == "Après le déplacement"


def test_pending_work_survives_the_recent_window_and_clear_removes_archived_messages():
    assert prepare_memory(storage, lambda _folder: pytest.fail("Une installation neuve démarre directement"))
    memory = MemoryManager(new_session=True)
    first = memory.add_message("user", "Un échange en attente.", pending_learning=True)
    memory.add_message("assistant", "La réponse liée.", learn_with=first)
    for index in range(110):
        memory.add_message("user", f"Échange {index}")
    batch = memory.summary_batch(10)
    assert batch is not None
    assert batch.messages[0]["content"] == "Un échange en attente."
    reopened = MemoryManager(new_session=True)
    assert reopened.get_context() == []
    assert reopened.next_pending()["reply"] == "La réponse liée."
    reopened.finish_pending(first)
    assert reopened.next_pending() is None
    assert len(storage.memory_database.messages()) == 112
    reopened.clear()
    assert storage.memory_database.messages() == []
