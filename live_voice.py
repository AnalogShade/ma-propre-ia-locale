import asyncio
import queue
import re
import threading
from collections import deque
from contextlib import aclosing, nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from time import monotonic
from typing import TYPE_CHECKING, Callable, Coroutine, Iterator, Optional
from uuid import uuid4

from ai_engine import AIEngine
from config import log_diagnostic
from memory_manager import MemoryManager
from stt_manager import STTManager, SpeechConfirmation
from tts_manager import TTSManager

if TYPE_CHECKING:
    from conversation_memory import ConversationContext, ConversationMemory, MemoryTurn
    from duplex_audio import DuplexAudio


_SENTENCE_END = re.compile(r'[.!?…]+[»”"]?(?=\s)|\n')


@dataclass
class _VoiceReply:
    phrases: queue.SimpleQueue[Optional[str]] = field(default_factory=queue.SimpleQueue)
    cancelled: threading.Event = field(default_factory=threading.Event)
    playback_marks: list[tuple[str, threading.Event]] = field(default_factory=list)
    playback_error: Optional[Exception] = None
    playback_started: bool = False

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

    def __init__(
        self, stt: STTManager, tts: TTSManager, engine: AIEngine, memory: MemoryManager,
        *, conversation: Optional["ConversationMemory"] = None,
    ):
        self.events: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        self._stt = stt
        self._tts = tts
        self._engine = engine
        self._memory = memory
        self._conversation = conversation
        self._stopped = threading.Event()
        self._reply_lock = threading.Lock()
        self._reply: Optional[_VoiceReply] = None
        self._turn_id = 0
        self._diagnostic_id = uuid4().hex[:8]
        self._utterances: queue.SimpleQueue[Optional[tuple[int, list]]] = queue.SimpleQueue()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self) -> None:
        """Ferme la session et abandonne toute phrase en cours."""
        self._stopped.set()
        with self._reply_lock:
            self._cancel_reply()

    def interrupt(self) -> bool:
        """Coupe la réponse en cours tout en conservant la capture du micro."""
        with self._reply_lock:
            phase = self._reply_phase()
            turn_id = self._turn_id
            interrupted = self._cancel_reply()
        if interrupted:
            self._diagnose("interruption", turn=turn_id, source="button", phase=phase)
        return interrupted

    def _reply_phase(self) -> str:
        reply = self._reply
        if reply is None or reply.cancelled.is_set():
            return "listening"
        return "speaking" if reply.playback_started else "responding"

    def _diagnose(self, event: str, **details) -> None:
        """Note les décisions du direct sous forme de mesures, sans audio ni texte dicté."""
        timestamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
        fields = " ".join(f"{key}={value}" for key, value in details.items())
        log_diagnostic(f"[DIRECT AUDIO] {timestamp} session={self._diagnostic_id} event={event} {fields}".rstrip())

    def _diagnose_activity(self, event: str, audio: "DuplexAudio", phase: str, votes: int, **details) -> None:
        activity = audio.last_activity
        self._diagnose(
            event, phase=phase, rms=round(activity.rms, 4),
            webrtc=round(activity.speech_probability, 3), votes=votes,
            playback=activity.recent_playback,
            echo=round(activity.echo_similarity, 3), echo_delay_ms=activity.echo_delay_ms,
            **details,
        )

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

            confirmation = SpeechConfirmation(self._stt.sample_rate)
            if self._stopped.is_set():
                return
            with DuplexAudio() as audio:
                self._diagnose("opened", echo_delay_hint_ms=audio.delay_hint_ms)
                worker = threading.Thread(target=self._process_utterances, args=(audio,), daemon=True)
                worker.start()
                self.events.put(("state", "listening"))
                self._capture(audio, confirmation)
        except Exception as exc:
            if not self._stopped.is_set():
                self.events.put(("error", str(exc)))
        finally:
            self.stop()
            if worker is not None:
                self._utterances.put(None)
                worker.join()
                self._diagnose("closed")
            self.events.put(("finished", ""))

    def _capture(self, audio: "DuplexAudio", confirmation: SpeechConfirmation) -> None:
        phrase_buffer = self._stt.create_phrase_buffer(live=True)
        recent_voice = deque(maxlen=14)
        active_turn = None
        rejection_logged_at = {}

        while not self._stopped.is_set():
            block = audio.read()
            if block is None or self._stopped.is_set():
                continue
            samples, voiced = block
            recent_voice.append(voiced)
            phrase = phrase_buffer.push(samples, voiced=voiced)

            # Confirmer au moins 60 ms de voix dans les 140 dernières ms.
            votes = sum(recent_voice)
            candidate = active_turn is None and voiced and votes >= 6
            decision = confirmation.observe(samples, candidate)
            if self._stopped.is_set():
                return
            if decision:
                with self._reply_lock:
                    previous_phase = self._reply_phase()
                    self._turn_id += 1
                    active_turn = self._turn_id
                    interrupted = self._cancel_reply()
                    self.events.put(("state", "barge_in" if interrupted else "user_speaking"))
                if self._conversation is not None:
                    self._conversation.defer_background()
                self._diagnose_activity(
                    "interruption" if interrupted else "speech_started",
                    audio, previous_phase, votes, turn=active_turn, source="voice", silero="confirmed",
                )
            elif active_turn is None:
                reason = None
                if audio.last_activity.is_echo:
                    reason = "echo"
                elif decision is False:
                    reason = "silero"
                now = monotonic()
                if reason and now >= rejection_logged_at.get(reason, float("-inf")) + 2:
                    with self._reply_lock:
                        phase = self._reply_phase()
                    self._diagnose_activity("candidate_rejected", audio, phase, votes, reason=reason)
                    rejection_logged_at[reason] = now

            if active_turn is not None and not phrase_buffer.audio:
                if phrase is not None:
                    self._publish_state(active_turn, "transcribing")
                    self._utterances.put((active_turn, phrase))
                else:
                    self._diagnose("utterance_too_short", turn=active_turn)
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
                result = self._stt.transcribe_live(phrase)
                self._diagnose(
                    "transcription", turn=turn_id, accepted=bool(result.text),
                    length_ms=round(1000 * len(phrase) / self._stt.sample_rate),
                    segments=result.segments, rejected=result.rejected,
                    max_no_speech=result.max_no_speech, min_log_probability=result.min_log_probability,
                )
                if self._stopped.is_set():
                    return
                if result.text:
                    turn_context = self._conversation.turn(result.text) if self._conversation is not None else nullcontext()
                    with turn_context as turn:
                        if turn is None:
                            self._memory.add_message("user", result.text)
                        self.events.put(("user", result.text))
                        self._respond(turn_id, audio, turn)
                self._publish_state(turn_id, "listening")
        except Exception as exc:
            if not self._stopped.is_set():
                self.events.put(("error", str(exc)))
                self.stop()

    def _respond(self, turn_id: int, audio: "DuplexAudio", turn: Optional["MemoryTurn"] = None) -> None:
        reply = _VoiceReply()
        with self._reply_lock:
            if self._stopped.is_set() or turn_id != self._turn_id:
                return
            self._reply = reply
            self.events.put(("state", "responding"))

        playback = threading.Thread(target=self._play_reply, args=(reply, audio), daemon=True)
        playback.start()
        try:
            recalled = self._conversation.context_for(turn) if turn is not None and not turn.intent.explicit else None
            context = [
                {"role": message["role"], "content": message["content"]}
                for message in (recalled.history if recalled is not None else self._memory.get_context(10))
                if message.get("role") in ("user", "assistant")
                and isinstance(message.get("content"), str)
                and message["content"].strip()
            ]
            asyncio.run(self._stream_reply(reply, context, turn, recalled))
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
                                reply.playback_started = True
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

    async def _stream_reply(
        self, reply: _VoiceReply, context: list[dict[str, str]],
        turn: Optional["MemoryTurn"], recalled: Optional["ConversationContext"],
    ) -> None:
        async def generate() -> None:
            if turn is not None and turn.intent.explicit:
                text = await self._conversation.explicit_reply(turn)
                if not reply.cancelled.is_set():
                    reply.phrases.put(text)
                return
            pending = ""
            if recalled is None:
                assistant_name = self._memory.assistant_profile.get("nom", "Anna")
                stream = self._engine.stream_voice_response(context, assistant_name, self._engine.model)
            else:
                stream = self._engine.stream_voice_response(
                    context, recalled.assistant_name, turn.model, memory_prompt=recalled.voice_prompt(),
                )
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
