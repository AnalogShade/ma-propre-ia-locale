import base64
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import main
from app_data import storage
from memory_database import DATABASE_NAME, SCHEMA_VERSION, MemoryDatabase
from memory_manager import MemoryChange, MemoryManager, SummaryBatch
from memory_migration import prepare_memory
from memory_rules import EPISODES, FACTS, USER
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


@pytest.mark.parametrize("portable_only", [False, True])
def test_upgrade_v1_preserves_history_and_a_restorable_backup(portable_only):
    assert prepare_memory(storage, lambda _folder: True)
    memory = MemoryManager()
    original = memory.add_message("user", "La serre ouvre en avril.", pending_learning=True)
    memory.apply_changes([MemoryChange(FACTS, "horaire_serre", "La serre ouvre en avril.")], original, explicit=True)
    memory.save_summary(SummaryBatch("", [], original, 0), "La serre ouvre en avril.")
    database = storage.memory_database
    before = database.identity()
    with closing(sqlite3.connect(database.path)) as connection, connection:
        connection.execute("DROP TABLE memory_versions")
        connection.execute("PRAGMA user_version = 1")
    storage.save_memory_snapshot()
    if portable_only:
        database.path.unlink()

    assert prepare_memory(storage, lambda _folder: pytest.fail("Une base existe déjà"))
    assert database.schema_version() == SCHEMA_VERSION
    assert database.identity()[:2] == (before[0], before[1] + 1)
    archive, = (storage.control / "sauvegardes").glob("memoire-sqlite-v1-*.sqlite3")
    backup = MemoryDatabase(archive)
    backup.verify()
    assert backup.schema_version() == 1 and backup.identity() == before
    assert backup.messages() == database.messages()
    assert backup.read_collection("long_term_facts.json") == database.read_collection("long_term_facts.json")
    assert backup.read_document("compressed_context.json", None) == database.read_document("compressed_context.json", None)
    assert MemoryManager().next_pending()["message_id"] == original


def test_sqlite_publishes_every_change_and_finishes_a_turn_in_the_same_transaction():
    assert prepare_memory(storage, lambda _folder: True)
    memory = MemoryManager()
    message = memory.add_message("user", "Je joue du hautbois et la serre ouvre en avril.", pending_learning=True)
    changes = [
        MemoryChange(USER, "instrument", "hautbois"),
        MemoryChange(FACTS, "horaire_serre", "La serre ouvre en avril."),
    ]
    with closing(sqlite3.connect(memory.database_path)) as connection, connection:
        connection.execute("""
            CREATE TRIGGER fail_fact BEFORE INSERT ON memories WHEN NEW.collection = 'long_term_facts.json'
            BEGIN SELECT RAISE(ABORT, 'échec simulé'); END
        """)
    previous = storage.memory_database.identity()
    assert memory.apply_changes(changes, message, explicit=False, finish_pending=True) == ([], True)
    assert storage.memory_database.identity() == previous
    reopened = MemoryManager()
    assert not reopened.user_profile and not reopened.facts
    assert reopened.next_pending()["message_id"] == message

    with closing(sqlite3.connect(memory.database_path)) as connection, connection:
        connection.execute("DROP TRIGGER fail_fact")
    assert memory.apply_changes(changes, message, explicit=False, finish_pending=True) == (changes, False)
    assert memory.apply_changes(changes, message, explicit=False, finish_pending=True) == ([], False)
    assert MemoryManager().next_pending() is None
    assert MemoryManager().user_profile == {"instrument": "hautbois"}


def test_sqlite_correction_keeps_source_history_and_invalidates_derived_context():
    assert prepare_memory(storage, lambda _folder: True)
    memory = MemoryManager()
    old = memory.add_message("user", "La serre ouvre en avril.", pending_learning=True)
    memory.add_message("assistant", "La visite commence en avril.", learn_with=old)
    memory.apply_changes([
        MemoryChange(FACTS, "horaire_serre", "La serre ouvre en avril."),
        MemoryChange(EPISODES, "visite_serre", "« La serre ouvre en avril. » → « La visite commence en avril. »"),
    ], old, explicit=True)
    batch = SummaryBatch("", [], old, 0)
    memory.save_summary(batch, "La serre ouvre en avril.")
    correction = memory.add_message("user", "En fait, la serre ouvre en juin.")
    updated = MemoryChange(FACTS, "horaire_serre", "La serre ouvre en juin.", operation="correct")
    assert memory.apply_changes([updated], correction, explicit=False) == ([updated], False)
    reopened = MemoryManager()
    assert reopened.facts["horaire_serre"]["value"] == "La serre ouvre en juin."
    assert reopened.sources()["index"][EPISODES]["visite_serre"]["superseded"]
    assert not reopened.compressed_context()
    assert reopened.next_pending()["content"] == ""
    memory.save_summary(batch, "La serre ouvre en avril.")
    assert not memory.compressed_context()
    assert storage.memory_database.messages()[0]["content"] == "La serre ouvre en avril."
    with closing(sqlite3.connect(reopened.database_path)) as connection:
        previous, = connection.execute("SELECT value FROM memory_versions WHERE key = 'horaire_serre'").fetchone()
    assert json.loads(previous)["value"] == "La serre ouvre en avril."

    repeat = reopened.add_message("user", "J’ai entendu dire que la serre ouvre en avril.")
    stale = MemoryChange(FACTS, "horaire_serre", "La serre ouvre en avril.")
    assert reopened.apply_changes([stale], repeat, explicit=False) == ([], False)
    forget = reopened.add_message("user", "Oublie l’horaire de la serre.")
    reopened.apply_changes([MemoryChange(FACTS, "horaire_serre", None)], forget, explicit=True)
    with closing(sqlite3.connect(reopened.database_path)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM memory_versions").fetchone() == (0,)


def test_sqlite_rejects_a_revision_prepared_from_an_older_snapshot():
    assert prepare_memory(storage, lambda _folder: True)
    first = MemoryManager()
    first.add_fact("couleur_voile", "La voile est rouge.")
    stale = MemoryManager()
    correction = first.add_message("user", "La voile est verte.")
    first.apply_changes([MemoryChange(FACTS, "couleur_voile", "La voile est verte.")], correction, explicit=True)
    retry = first.add_message("user", "La voile rouge ?")
    candidate = MemoryChange(FACTS, "couleur_voile", "La voile est rouge.")
    assert stale.apply_changes([candidate], retry, explicit=True) == ([], True)
    assert MemoryManager().facts["couleur_voile"]["value"] == "La voile est verte."
