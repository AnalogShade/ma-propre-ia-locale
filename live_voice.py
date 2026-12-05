import asyncio
import queue
import re
import threading
from collections import deque
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Coroutine, Iterator, Optional

from ai_engine import AIEngine
from memory_manager import MemoryManager
from stt_manager import STTManager
from tts_manager import TTSManager

if TYPE_CHECKING:
    from duplex_audio import DuplexAudio


_SENTENCE_END = re.compile(r'[.!?…]+[»”"]?(?=\s)|\n')


@dataclass
class _VoiceReply:
    phrases: queue.SimpleQueue[Optional[str]] = field(default_factory=queue.SimpleQueue)
    cancelled: threading.Event = field(default_factory=threading.Event)
    playback_marks: list[tuple[str, threading.Event]] = field(default_factory=list)
    playback_error: Optional[Exception] = None

    def feed(self, text: str) -> str:
        """Envoie les phrases complètes à Piper et conserve la fin incomplète."""
        while match := _SENTENCE_END.search(text):
            phrase = text[:match.end()].strip()
            if phrase:
                self.phrases.put(phrase)
            text = text[match.end():]
        return text

    def playback_texts(self) -> Iterator[str]:
        """Récupère les phrases dans l'ordre, jusqu'à la fin ou à une interruption."""
        while not self.cancelled.is_set():
            phrase = self.phrases.get()
            if phrase is None or self.cancelled.is_set():
                return
            yield phrase


class LiveVoiceSession:
    """Traite l'entrée micro en continu, même pendant une réponse ou sa lecture."""

    def __init__(self, stt: STTManager, tts: TTSManager, engine: AIEngine, memory: MemoryManager):
        self.events: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        self._stt = stt
        self._tts = tts
        self._engine = engine
        self._memory = memory
        self._stopped = threading.Event()
        self._reply_lock = threading.Lock()
        self._reply: Optional[_VoiceReply] = None
        self._turn_id = 0
        self._utterances: queue.SimpleQueue[Optional[tuple[int, list]]] = queue.SimpleQueue()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        """Ferme la session et abandonne toute phrase en cours."""
        self._stopped.set()
        self.interrupt()

    def interrupt(self) -> bool:
        """Coupe la réponse en cours tout en conservant la capture du micro."""
        with self._reply_lock:
            return self._cancel_reply()

    def _cancel_reply(self) -> bool:
        reply = self._reply
        if reply is None or reply.cancelled.is_set():
            return False
        reply.cancelled.set()
        reply.phrases.put(None)
        return True

    def _run(self) -> None:
        worker = None
        try:
            if self._stopped.is_set():
                return
            try:
                from duplex_audio import DuplexAudio
            except ImportError as exc:
                raise RuntimeError("Installe les dépendances audio du direct avec le lanceur d’Anna.") from exc

            self.events.put(("state", "warming"))
            asyncio.run(self._run_until_cancelled(
                self._engine.warm_voice_model(self._engine.model), self._stopped.is_set,
            ))
            if self._stopped.is_set():
                return
            if self._stt.is_model_loading:
                self.events.put(("state", "starting"))
            while self._stt.is_model_loading:
                if self._stopped.wait(0.05):
                    return
            if not self._stt.is_model_ready:
                detail = self._stt.model_load_error or "modèle de transcription introuvable"
                raise RuntimeError(f"Whisper n’a pas pu démarrer ({detail}).")

            with DuplexAudio() as audio:
                worker = threading.Thread(target=self._process_utterances, args=(audio,), daemon=True)
                worker.start()
                self.events.put(("state", "listening"))
                self._capture(audio)
        except Exception as exc:
            if not self._stopped.is_set():
                self.events.put(("error", str(exc)))
        finally:
            self.stop()
            if worker is not None:
                self._utterances.put(None)
                worker.join()
            self.events.put(("finished", ""))

    def _capture(self, audio: "DuplexAudio") -> None:
        phrase_buffer = self._stt.create_phrase_buffer(live=True)
        recent_voice = deque(maxlen=14)
        active_turn = None

        while not self._stopped.is_set():
            block = audio.read()
            if block is None or self._stopped.is_set():
                continue
            samples, voiced = block
            recent_voice.append(voiced)
            phrase = phrase_buffer.push(samples, voiced=voiced)

            # Confirmer au moins 60 ms de voix dans les 140 dernières ms.
            if active_turn is None and voiced and sum(recent_voice) >= 6:
                with self._reply_lock:
                    self._turn_id += 1
                    active_turn = self._turn_id
                    phase = "barge_in" if self._cancel_reply() else "user_speaking"
                    self.events.put(("state", phase))

            if active_turn is not None and not phrase_buffer.audio:
                if phrase is not None:
                    self._publish_state(active_turn, "transcribing")
                    self._utterances.put((active_turn, phrase))
                else:
                    self._publish_state(active_turn, "listening")
                active_turn = None
                recent_voice.clear()

    def _publish_state(self, turn_id: int, phase: str) -> None:
        with self._reply_lock:
            if not self._stopped.is_set() and turn_id == self._turn_id:
                self.events.put(("state", phase))

    def _process_utterances(self, audio: "DuplexAudio") -> None:
        try:
            while not self._stopped.is_set():
                item = self._utterances.get()
                if item is None or self._stopped.is_set():
                    return
                turn_id, phrase = item
                transcript = self._stt.transcribe_live(phrase)
                if self._stopped.is_set():
                    return
                if transcript:
                    self._memory.add_message("user", transcript)
                    self.events.put(("user", transcript))
                    self._respond(turn_id, audio)
                self._publish_state(turn_id, "listening")
        except Exception as exc:
            if not self._stopped.is_set():
                self.events.put(("error", str(exc)))
                self.stop()

    def _respond(self, turn_id: int, audio: "DuplexAudio") -> None:
        reply = _VoiceReply()
        with self._reply_lock:
            if self._stopped.is_set() or turn_id != self._turn_id:
                return
            self._reply = reply
            self.events.put(("state", "responding"))

        playback = threading.Thread(target=self._play_reply, args=(reply, audio), daemon=True)
        playback.start()
        try:
            context = [
                {"role": message["role"], "content": message["content"]}
                for message in self._memory.get_context(10)
                if message.get("role") in ("user", "assistant")
                and isinstance(message.get("content"), str)
                and message["content"].strip()
            ]
            asyncio.run(self._stream_reply(reply, context))
        finally:
            reply.phrases.put(None)
            playback.join()
            with self._reply_lock:
                self._reply = None
            played = [text for text, mark in reply.playback_marks if mark.is_set()]
            if played:
                text = " ".join(played)
                self._memory.add_message("assistant", text)
                self.events.put(("assistant", text))

        if reply.playback_error is not None:
            raise RuntimeError(f"La sortie audio a échoué ({reply.playback_error}).")
        if not reply.playback_marks and not reply.cancelled.is_set():
            raise RuntimeError("Ollama n’a fourni aucun texte à lire.")

    def _play_reply(self, reply: _VoiceReply, audio: "DuplexAudio") -> None:
        announced = False
        try:
            for text in reply.playback_texts():
                has_audio = False
                for pcm, rate in self._tts.synthesize_pcm(text):
                    if reply.cancelled.is_set():
                        return
                    if not announced:
                        with self._reply_lock:
                            if not reply.cancelled.is_set():
                                self.events.put(("state", "speaking"))
                        announced = True
                    if not audio.write(pcm, rate, self._tts.volume, reply.cancelled):
                        return
                    has_audio = True
                if has_audio:
                    reply.playback_marks.append((text, audio.mark_playback(reply.cancelled)))
            if reply.playback_marks:
                last_mark = reply.playback_marks[-1][1]
                while not reply.cancelled.is_set() and not last_mark.wait(0.02):
                    pass
        except Exception as exc:
            reply.playback_error = exc

    async def _stream_reply(self, reply: _VoiceReply, context: list[dict[str, str]]) -> None:
        async def generate() -> None:
            pending = ""
            assistant_name = self._memory.assistant_profile.get("nom", "Anna")
            stream = self._engine.stream_voice_response(context, assistant_name, self._engine.model)
            async with aclosing(stream):
                async for text in stream:
                    if reply.cancelled.is_set():
                        return
                    pending = reply.feed(pending + text)
            if pending.strip() and not reply.cancelled.is_set():
                reply.phrases.put(pending.strip())

        if reply.cancelled.is_set():
            return
        await self._run_until_cancelled(
            generate(), lambda: reply.cancelled.is_set() or reply.playback_error is not None,
        )

    @staticmethod
    async def _run_until_cancelled(operation: Coroutine, cancelled: Callable[[], bool]) -> None:
        task = asyncio.create_task(operation)
        while not task.done():
            if cancelled():
                task.cancel()
                break
            await asyncio.wait((task,), timeout=0.04)
        try:
            await task
        except (asyncio.CancelledError, Exception):
            if not cancelled():
                raise
