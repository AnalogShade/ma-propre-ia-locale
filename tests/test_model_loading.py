import asyncio
import json
from contextlib import nullcontext
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from ai_engine import AIEngine
from model_loading import ModelLoading, ModelLoadState
from settings_manager import SettingsManager


def wait_for(predicate):
    deadline = monotonic() + 3
    while not predicate() and monotonic() < deadline:
        sleep(0.01)
    assert predicate()


def test_catalog_uses_a_short_timeout_on_the_configured_ollama_host(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:10101")
    client = Mock()
    client.return_value.list.return_value = {"models": [{"name": "selected:latest"}]}
    monkeypatch.setattr("ai_engine.ollama.Client", client)

    assert AIEngine().get_installed_models() == ["selected:latest"]
    client.assert_called_once_with(host="http://127.0.0.1:10101", timeout=3, trust_env=False)


def test_switch_cancels_inflight_load_and_keeps_only_latest_selection(monkeypatch):
    started = Event()
    cancelled = Event()
    releasing = Event()
    release = Event()
    requests = []
    running = set()

    async def request_handler(request):
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": name} for name in running]})

        payload = json.loads(request.content)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})

        assert request.url.path == "/api/generate"
        model, keep_alive = payload["model"], payload["keep_alive"]
        requests.append((model, keep_alive))
        if keep_alive == 0:
            if model == "first:latest":
                assert cancelled.is_set()
                releasing.set()
                while not release.is_set():
                    await asyncio.sleep(0.01)
            running.discard(model)
        else:
            assert payload["options"] == {"num_ctx": 8192}
            if model == "first:latest":
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            running.add(model)
        return httpx.Response(200, json={"done": True})

    engine = AIEngine()
    monkeypatch.setattr(engine, "_local_voice_client", lambda: httpx.AsyncClient(
        base_url="http://ollama.test", transport=httpx.MockTransport(request_handler),
    ))
    loading = ModelLoading(engine, SimpleNamespace(reserve_model=nullcontext))
    try:
        loading.select("first:latest", 8192)
        assert started.wait(3)
        assert loading.state.phase == "loading"
        loading.select("skipped:latest", 8192)
        assert releasing.wait(3)
        assert loading.state.phase == "loading"
        loading.select("selected:latest", 8192)
        release.set()
        wait_for(lambda: loading.state.phase == "ready")
        assert loading.state.model == "selected:latest"
        assert running == {"selected:latest"}

        loading.select("next:latest", 8192)
        wait_for(lambda: loading.state.phase == "ready")
        assert running == {"next:latest"}
    finally:
        release.set()
        loading.close()
        wait_for(lambda: not running)

    assert requests == [
        ("first:latest", -1), ("first:latest", 0),
        ("selected:latest", -1), ("selected:latest", 0),
        ("next:latest", -1), ("next:latest", 0),
    ]


def test_gui_status_and_pending_message_follow_preload():
    from gui import AnnaGUI

    app = AnnaGUI.__new__(AnnaGUI)
    app.root = Mock()
    app.ctrl = Mock()
    app.status_label = Mock()
    app.status_dot = Mock()
    app.set_input_state = Mock()
    app.model_loading = SimpleNamespace(state=ModelLoadState("loading", "selected:latest", 8192))
    app._model_list_pending = False
    app._last_model_state = ModelLoadState()
    app._send_when_model_ready = True

    app.update_status("Prêt", active=False)
    assert app.status_label.config.call_args.kwargs["text"] == "Chargement du modèle selected:latest…"
    app._poll_model_loading()
    app.root.after.assert_called_once_with(40, app._poll_model_loading)
    app.set_input_state.assert_not_called()
    app.ctrl.conversation.resume_learning.assert_not_called()

    app.model_loading.state = ModelLoadState("ready", "selected:latest", 8192)
    app._poll_model_loading()
    app.ctrl.conversation.resume_learning.assert_called_once_with()
    assert app.status_label.config.call_args.kwargs["text"] == "Prêt"
    app.set_input_state.assert_called_once_with(True)
    app.root.after.assert_called_with(0, app.send_message)


@pytest.mark.parametrize("catalog", [["other:latest", "selected:latest"], []])
def test_gui_preloads_saved_model_while_catalog_is_pending(monkeypatch, catalog):
    tk = pytest.importorskip("tkinter")
    from gui import AnnaGUI

    allow_catalog = Event()
    load_requests = []

    def get_catalog(engine):
        assert allow_catalog.wait(5)
        return catalog

    async def load_model(engine, name, context_size):
        load_requests.append(name)
        return True

    async def unload_model(engine, name):
        pass

    SettingsManager().set_setting("selected_model", "selected")
    monkeypatch.setattr(AIEngine, "get_installed_models", get_catalog)
    monkeypatch.setattr(AIEngine, "load_model", load_model)
    monkeypatch.setattr(AIEngine, "unload_model", unload_model)
    monkeypatch.setattr(AnnaGUI, "_size_main_window", lambda self: None)
    monkeypatch.setattr(AnnaGUI, "_detect_sd_checkpoints_thread", lambda self: None)
    monkeypatch.setattr(AnnaGUI, "_check_for_updates_bg", lambda *args: None)
    monkeypatch.setattr("gui.TTSManager", lambda: SimpleNamespace(has_deps=False))
    monkeypatch.setattr("gui.debug_export_service.setup_terminal_capture", lambda: None)

    try:
        app = AnnaGUI(checker_results={"disabled_features": ["stt", "sd"]})
    except tk.TclError as exc:
        if "display" in str(exc).lower():
            pytest.skip("Affichage Tk indisponible")
        raise

    try:
        wait_for(lambda: app.model_loading.state.phase == "ready")
        assert app.model_var.get() == "selected:latest"
        assert app._model_list_pending

        # The catalog can arrive while Tk's main loop has yet to start.
        allow_catalog.set()
        wait_for(lambda: not app._model_list_results.empty())
        app.root.after(140, app.root.quit)
        app.run()

        menu = app.model_dropdown["menu"]
        assert [menu.entrycget(index, "label") for index in range(menu.index("end") + 1)] == (
            catalog or ["Actualiser la liste des modèles"]
        )
        assert not app._model_list_pending
        assert app.status_label.cget("text") == "Prêt"
        assert load_requests == ["selected:latest"]
    finally:
        allow_catalog.set()
        app.on_close()
