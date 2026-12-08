"""Gère le modèle Ollama sélectionné par l’interface graphique."""

import asyncio
from dataclasses import dataclass, replace
from threading import Condition, Thread
from time import monotonic

from config import log_diagnostic


@dataclass(frozen=True)
class ModelLoadState:
    phase: str = "idle"
    model: str | None = None
    context_size: int | None = None
    error: str = ""


class ModelLoading:
    def __init__(self, engine, conversation):
        self._engine = engine
        self._conversation = conversation
        self._condition = Condition()
        self._state = ModelLoadState()
        self._worker = None
        self._model_to_release = None

    @property
    def state(self):
        with self._condition:
            return self._state

    def select(self, model, context_size):
        with self._condition:
            current = self._state
            if current.phase == "closed":
                return
            if current.phase in ("loading", "ready", "remote") and (current.model, current.context_size) == (model, context_size):
                return
            self._publish(ModelLoadState("loading", model, context_size))
            self._start_worker()

    def wait_for_local_model(self, cancelled):
        """Attend la sélection la plus récente sans lancer un second chargement."""
        with self._condition:
            while not cancelled():
                if self._state.phase == "ready":
                    return True
                if self._state.phase == "closed":
                    return False
                if self._state.phase == "remote":
                    raise RuntimeError("Choisis un modèle Ollama local pour la conversation vocale.")
                if self._state.error:
                    raise RuntimeError(self._state.error)
                self._condition.wait(0.04)
        return False

    def close(self):
        with self._condition:
            self._publish(ModelLoadState("closed"))
            if self._model_to_release is not None:
                self._start_worker()

    def _publish(self, state):
        self._state = state
        self._condition.notify_all()

    def _start_worker(self):
        if self._worker is None:
            self._worker = Thread(target=self._run, name="Anna-model", daemon=False)
            self._worker.start()

    def _run(self):
        with self._conversation.reserve_model():
            asyncio.run(self._switch_models())

    async def _switch_models(self):
        while True:
            with self._condition:
                if self._state.phase not in ("loading", "closed"):
                    self._worker = None
                    return
                previous, self._model_to_release = self._model_to_release, None

            if previous is not None:
                try:
                    await self._engine.unload_model(previous)
                except Exception as exc:
                    log_diagnostic(f"[OLLAMA] Impossible de décharger {previous} : {str(exc) or type(exc).__name__}")

            with self._condition:
                requested = self._state
                if requested.phase == "closed":
                    self._worker = None
                    return
                self._model_to_release = requested.model

            try:
                started = monotonic()
                log_diagnostic(f"[OLLAMA] Préchargement de {requested.model}.")
                local = await self._load_until_replaced(requested)
                result = replace(requested, phase="ready" if local else "remote")
            except Exception as exc:
                error = f"Impossible de charger {requested.model}. {exc}"
                result = replace(requested, phase="failed", error=error)

            with self._condition:
                if self._state is not requested:
                    continue
                if result.phase == "remote":
                    self._model_to_release = None
                self._publish(result)
            if result.phase == "ready":
                log_diagnostic(f"[OLLAMA] {requested.model} prêt en {monotonic() - started:.1f} s.")
            elif result.error:
                log_diagnostic(f"[OLLAMA] {result.error}")

    async def _load_until_replaced(self, requested):
        task = asyncio.create_task(self._engine.load_model(requested.model, requested.context_size))
        while not task.done():
            if self.state is not requested:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return False
            await asyncio.wait((task,), timeout=0.025)
        return task.result()
