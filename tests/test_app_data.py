import base64
import io
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

import app_data
from app_data import AppData, storage
from config import log_diagnostic
from memory_manager import MemoryManager
from settings_manager import SettingsManager
from stable_diffusion_service import StableDiffusionService


def put(path, text="exemple"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_legacy_data_moves_once_and_existing_managers_write_to_new_folder(tmp_path):
    old = storage.project / "data"
    custom = storage.project / "ancien dossier d’images"
    history = put(old / "history.json", '[{"role":"user","content":"salut"}]')
    user = put(old / "user_profile.json", '{"nom":"Exemple"}')
    anna = put(old / "assistant_profile.json", '{"nom":"Anna"}')
    put(old / "long_term_facts.json", '{"jeu":"échecs"}')
    put(old / "compressed_context.txt", "Résumé fictif")
    put(old / "settings.json", json.dumps({"selected_model": "test", "sd_output_dir": str(custom)}))
    files = [
        (put(custom / "image_123_45.png"), Path("output_images/image_123_45.png")),
        (put(old / "output_images/image_123_45.png", "autre"), Path("output_images/image_123_45 (1).png")),
        (put(old / "attachments (1)/temp.jpg"), Path("attachments (1)/temp.jpg")),
        (put(old / "diagnostic.log"), Path("diagnostic.log")),
        (put(storage.project / "avatar/portrait.jpg"), Path("avatar/portrait.jpg")),
        (put(storage.project / ".anna/changes_session.json"), storage.session_name(storage.project)),
    ]
    retained = [
        put(old / "attachments/test_dummy.jpg"),
        put(old / "output_images/.gitkeep"),
        put(storage.project / "avatar/default/anna_avatar.png"),
        put(custom / "photo-personnelle.png"),
    ]
    memory = MemoryManager()
    settings = SettingsManager()
    assert storage.legacy_pending
    assert memory.get_context()[0]["content"] == "salut"
    assert settings.get_setting("selected_model") == "test"
    settings.set_setting("selected_model", "en attente")
    assert SettingsManager().get_setting("selected_model") == "en attente"
    staged_settings = storage.settings_path()
    log_diagnostic("en attente")
    assert "en attente" not in (old / "diagnostic.log").read_text(encoding="utf-8")
    assert "en attente" not in (old / "settings.json").read_text(encoding="utf-8")

    target = tmp_path / "Données d’Anna"
    storage.move_to(target)
    assert not storage.legacy_pending
    assert AppData(storage.project, storage.control).root == target
    assert SettingsManager().get_setting("selected_model") == "en attente"
    assert not staged_settings.exists()
    assert all(path.exists() for path in retained)
    assert all(not path.exists() for path in (history, user, anna))
    for source, relative in files:
        assert not source.exists()
        assert (target / relative).is_file()

    memory.add_message("assistant", "Bonjour")
    settings.set_setting("selected_model", "nouveau modèle")
    log_diagnostic("après migration")
    assert json.loads((target / "history.json").read_text(encoding="utf-8"))[-1]["content"] == "Bonjour"
    assert SettingsManager().get_setting("selected_model") == "nouveau modèle"
    assert "après migration" in (target / "diagnostic.log").read_text(encoding="utf-8")
    assert not history.exists()

    second = tmp_path / "Anna sur un autre disque"
    storage.move_to(second)
    assert not (target / "history.json").exists()
    assert (second / "history.json").is_file()


def test_bad_destination_and_failed_copy_leave_originals(tmp_path, monkeypatch):
    first = put(storage.project / "data/assistant_profile.json", "{}")
    second = put(storage.project / "data/history.json", "[]")
    with pytest.raises(OSError, match="en dehors"):
        storage.move_to(storage.project / "nouveau")
    existing = put(tmp_path / "Documents/fichier.txt")
    with pytest.raises(OSError, match="dossier vide"):
        storage.move_to(existing.parent)
    assert existing.exists()

    copy = shutil.copyfileobj

    def interrupted(incoming, outgoing, length):
        if Path(incoming.name) == second:
            outgoing.write(b"incomplet")
            raise OSError("disque plein")
        return copy(incoming, outgoing, length)

    monkeypatch.setattr(shutil, "copyfileobj", interrupted)
    destination = tmp_path / "données"
    with pytest.raises(OSError, match="disque plein"):
        storage.move_to(destination)
    assert first.is_file() and second.is_file()
    assert list(destination.iterdir()) == []
    assert storage.legacy_pending and storage.pending_destination is None


def test_interrupted_transfer_and_cleanup_resume_after_restart(tmp_path, monkeypatch):
    old_file = put(storage.project / "data/history.json", "[]")
    old_settings = put(storage.project / "data/settings.json", '{"history_context_size": 10}')
    destination = tmp_path / "données"
    save_state = storage._save

    def terminate_before_switch(**changes):
        if changes.get("root"):
            raise KeyboardInterrupt
        save_state(**changes)

    monkeypatch.setattr(storage, "_save", terminate_before_switch)
    with pytest.raises(KeyboardInterrupt):
        storage.move_to(destination)
    assert old_file.is_file() and (destination / "history.json").is_file()
    restarted = AppData(storage.project, storage.control)
    assert restarted.pending_destination == destination and not restarted.writable
    monkeypatch.setattr(storage, "_state", None)
    SettingsManager().set_setting("history_context_size", 20)
    assert old_settings.read_text(encoding="utf-8") == '{"history_context_size": 10}'

    unlink = Path.unlink

    def locked_history(path, *args, **kwargs):
        if path == old_file:
            raise PermissionError("fichier verrouillé")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", locked_history)
        with pytest.raises(OSError, match="nettoyage reste"):
            restarted.move_to(destination)
    restarted = AppData(storage.project, storage.control)
    assert restarted.writable and restarted.cleanup_pending and restarted.root == destination
    restarted.move_to(destination)
    assert not old_file.exists() and not restarted.cleanup_pending
    assert (destination / "history.json").read_text(encoding="utf-8") == "[]"
    assert json.loads((destination / "settings.json").read_text(encoding="utf-8"))["history_context_size"] == 20


def test_batch_is_verified_before_any_original_is_removed(tmp_path, monkeypatch):
    first = put(storage.project / "data/assistant_profile.json", "{}")
    second = put(storage.project / "data/history.json", '["message fictif"]')
    destination = tmp_path / "données"

    def interrupt_cleanup(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(storage, "_remove_sources", interrupt_cleanup)
        with pytest.raises(KeyboardInterrupt):
            storage.move_to(destination)

    damaged = destination / "history.json"
    damaged.write_text('[]', encoding="utf-8")
    restarted = AppData(storage.project, storage.control)
    assert restarted.cleanup_pending
    with pytest.raises(OSError, match="history.json"):
        restarted.move_to(destination)
    assert first.is_file() and second.is_file()

    shutil.copyfile(second, damaged)
    restarted.move_to(destination)
    assert not first.exists() and not second.exists()
    assert damaged.read_text(encoding="utf-8") == '["message fictif"]'


def test_commit_write_error_leaves_original_and_copy_for_retry(tmp_path, monkeypatch):
    original = put(storage.project / "data/history.json", "[]")
    destination = tmp_path / "données"
    replace = app_data._replace_durably

    def fail_after_replace(source, target):
        confirmed = target == storage._location and json.loads(source.read_text(encoding="utf-8"))["root"]
        replace(source, target)
        if confirmed:
            raise OSError("synchronisation interrompue")

    with monkeypatch.context() as patch:
        patch.setattr(app_data, "_replace_durably", fail_after_replace)
        with pytest.raises(OSError, match="synchronisation interrompue"):
            storage.move_to(destination)

    assert original.is_file() and (destination / "history.json").is_file()
    restarted = AppData(storage.project, storage.control)
    restarted.move_to(destination)
    assert not original.exists()


def test_settings_menu_can_save_before_migration(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from gui import AnnaGUI
    from ui import neon_theme as neon
    from ui.speech_language import SpeechLanguagePicker

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Affichage Tk indisponible")

    def children(parent):
        for widget in parent.winfo_children():
            yield widget
            yield from children(widget)

    def button(parent, label):
        return next(widget for widget in children(parent) if isinstance(widget, neon.Button) and widget.cget("text") == label)

    try:
        root.withdraw()
        neon.install(root)
        legacy = {"history_context_size": 10, "stt_prefer_quebec_french": True}
        old_settings = put(storage.project / "data/settings.json", json.dumps(legacy))
        assert storage.legacy_pending

        app = AnnaGUI.__new__(AnnaGUI)
        app.root = root
        app.ctrl = SimpleNamespace(settings=SettingsManager(), memory=MemoryManager())
        app.tts_manager = None
        app.stt_manager = None
        monkeypatch.setattr("gui.messagebox.showinfo", lambda *args, **kwargs: None)

        app.show_context_settings_dialog()
        dialog = next(widget for widget in children(root) if isinstance(widget, tk.Toplevel))
        button(dialog, "Déplacer mes données…")
        labels = [widget.cget("text") for widget in children(dialog) if isinstance(widget, (tk.Label, tk.Checkbutton))]
        assert "Dictée vocale (STT)" in labels and "Synthèse vocale (TTS)" in labels
        assert "Gérer automatiquement le démarrage/arrêt d'Ollama" in labels
        next(widget for widget in children(dialog) if isinstance(widget, tk.Scale)).set(17)
        speech_preference = next(widget for widget in children(dialog) if isinstance(widget, SpeechLanguagePicker))
        assert speech_preference.get_language() == "fr"
        for query, language in (
            ("français québécois", "fr"), ("español", "es"), ("한국어", "ko"), ("en-CA", "en"), ("Automatique", None),
        ):
            speech_preference.set(query)
            assert speech_preference.get_language() == language
        speech_preference.set("langue inconnue")
        with pytest.raises(ValueError, match="Sélectionnez une langue"):
            speech_preference.get_language()
        speech_preference.set("español")

        button(dialog, "Conversation…").invoke()
        conversation = next(widget for widget in children(dialog) if isinstance(widget, tk.Toplevel))
        next(widget for widget in children(conversation) if isinstance(widget, tk.Text)).insert("1.0", "Réponses concises")
        button(conversation, "Enregistrer").invoke()
        button(dialog, "✓ Enregistrer").invoke()

        assert SettingsManager().get_setting("history_context_size") == 17
        assert SettingsManager().get_preferred_speech_language() == "es"
        assert "stt_prefer_quebec_french" not in SettingsManager().settings
        assert SettingsManager().get_conversation_preferences().style == "Réponses concises"
        assert json.loads(old_settings.read_text(encoding="utf-8")) == legacy
    finally:
        root.destroy()


def test_speech_language_defaults_to_automatic_and_can_clear_the_legacy_preference(tmp_path):
    settings = SettingsManager(tmp_path / "settings.json")
    assert settings.get_preferred_speech_language() is None
    settings.set_setting("stt_prefer_quebec_french", True)
    assert settings.get_preferred_speech_language() == "fr"
    settings.set_preferred_speech_language(None)
    reloaded = SettingsManager(settings.file_path)
    assert reloaded.get_preferred_speech_language() is None
    assert reloaded.settings == {"stt_preferred_language": None}


def test_data_settings_show_the_working_sqlite_path(monkeypatch):
    from gui import AnnaGUI
    from memory_migration import prepare_memory

    labels = []
    widget = SimpleNamespace(pack=lambda **_: None, config=lambda **_: None)

    def label(_parent, *, text="", **_options):
        labels.append(text)
        return widget

    monkeypatch.setattr("gui.tk.Frame", lambda *_args, **_options: widget)
    monkeypatch.setattr("gui.tk.Label", label)
    monkeypatch.setattr("gui.neon.Button", lambda *_args, **_options: widget)
    assert prepare_memory(storage, lambda _source: pytest.fail("Installation neuve"))
    app = AnnaGUI.__new__(AnnaGUI)
    app.ctrl = SimpleNamespace(memory=MemoryManager())
    app._build_data_settings(None)
    assert f"Mémoire SQLite active\n{storage.memory_database.path}" in labels


def test_generated_images_use_active_data_folder(tmp_path, monkeypatch):
    settings = SettingsManager()
    settings.set_setting("sd_output_dir", str(storage.project / "ancien"))
    destination = tmp_path / "données"
    storage.move_to(destination)

    def generate(request, timeout):
        payload = json.loads(request.data)
        assert payload["send_images"] and not payload["save_images"]
        encoded = base64.b64encode(b"image fictive").decode()
        return io.BytesIO(json.dumps({"images": [encoded]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", generate)
    result = StableDiffusionService().generate_image({"seed": 42})
    assert result["status"] == "success"
    output = Path(result["image_path"])
    assert output.parent == destination / "output_images"
    assert output.read_bytes() == b"image fictive"
    assert not (storage.project / "ancien").exists()
