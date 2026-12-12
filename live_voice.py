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
from emotion_manager import detect_emotion
from avatar_gestures import reaction_for
from memory_manager import MemoryManager
from settings_manager import SettingsManager
from stt_manager import STTManager, SpeechConfirmation
from tts_manager import TTSManager

if TYPE_CHECKING:
    from conversation_memory import ConversationContext, ConversationMemory, MemoryTurn
    from duplex_audio import DuplexAudio
    from model_loading import ModelLoading


_SENTENCE_END = re.compile(r'[.!?…]+[»”"]?(?=\s)|\n')
_VOICE_MARKER = re.compile(r"\[\[voix\b([^\]\r\n]*)(?:\]\]|$)", re.IGNORECASE)
_VOICE_VALUES = re.compile(r"\s+(\d{1,3})\s+(\d{1,3})\s*")


@dataclass(frozen=True)
class _SpokenPhrase:
    text: str
    length_scale: Optional[float] = None
    pause_ms: int = 0


@dataclass
class _VoiceReply:
    adaptive_pacing: bool = False
    phrases: queue.SimpleQueue[Optional[_SpokenPhrase]] = field(default_factory=queue.SimpleQueue)
    cancelled: threading.Event = field(default_factory=threading.Event)
    playback_marks: list[tuple[str, threading.Event]] = field(default_factory=list)
    playback_error: Optional[Exception] = None
    playback_started: bool = False
    _next_length_scale: Optional[float] = None
    _next_pause_ms: int = 0

    def feed(self, text: str) -> str:
        """Envoie les phrases complètes à Piper et conserve la fin incomplète."""
        while match := _SENTENCE_END.search(text):
            self.queue_phrase(text[:match.end()])
            text = text[match.end():]
        return text

    def queue_phrase(self, text: str) -> None:
        """Conserve uniquement le texte à dire et les paramètres de lecture pour la phrase."""
        if self.adaptive_pacing and (marker := _VOICE_MARKER.search(text)):
            # Un marqueur seul sur une ligne s'applique à la prochaine phrase.
            text = _VOICE_MARKER.sub("", text)
            if (values := _VOICE_VALUES.fullmatch(marker[1])) and marker[0].endswith("]]"):
                speed = min(115, max(85, int(values[1])))
                self._next_length_scale = 100 / speed
                self._next_pause_ms = min(300, int(values[2]))
            else:
                self._next_length_scale = None
                self._next_pause_ms = 0

        if text := text.strip():
            self.phrases.put(_SpokenPhrase(text, self._next_length_scale, self._next_pause_ms))
            self._next_length_scale = None
            self._next_pause_ms = 0

    def playback_phrases(self) -> Iterator[_SpokenPhrase]:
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
        *, conversation: Optional["ConversationMemory"] = None, model_loading: Optional["ModelLoading"] = None,
    ):
        self.events: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        self._stt = stt
        self._tts = tts
        self._engine = engine
        self._memory = memory
        self._conversation = conversation
        self._model_loading = model_loading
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

            if self._model_loading is None:
                asyncio.run(self._warm_selected_model())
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

            if self._model_loading is not None and not self._model_loading.wait_for_local_model(self._stopped.is_set):
                return
            self.events.put(("state", "opening_audio"))
            confirmation = SpeechConfirmation(self._stt.sample_rate)
            if self._stopped.is_set():
                return
            with DuplexAudio(get_volume=lambda: self._tts.volume) as audio:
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

    async def _warm_selected_model(self) -> None:
        reservation = self._conversation.reserve_model() if self._conversation is not None else nullcontext()
        with reservation:
            while not self._stopped.is_set():
                model_name = self._engine.model
                started = monotonic()
                self._diagnose("model_load_started", model=model_name)
                self.events.put(("state", "warming"))
                try:
                    loaded = await self._run_until_cancelled(
                        self._engine.warm_voice_model(model_name),
                        lambda: self._stopped.is_set() or self._engine.model != model_name,
                    )
                except Exception as exc:
                    self._diagnose("model_load_failed", model=model_name, error=type(exc).__name__)
                    raise RuntimeError(f"Impossible de charger {model_name}. {exc}") from exc
                if loaded and self._engine.model == model_name:
                    self._diagnose("model_loaded", model=model_name, elapsed_ms=round(1000 * (monotonic() - started)))
                    return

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
                    detected_language=result.detected_language, language_probability=result.language_probability,
                    language=result.language,
                )
                if self._stopped.is_set():
                    return
                if result.text:
                    if self._model_loading is not None and not self._model_loading.wait_for_local_model(
                        lambda: self._stopped.is_set() or turn_id != self._turn_id,
                    ):
                        continue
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
        preferences = SettingsManager().get_conversation_preferences()
        reply = _VoiceReply(adaptive_pacing=preferences.adaptive_pacing)
        with self._reply_lock:
            if self._stopped.is_set() or turn_id != self._turn_id:
                return
            self._reply = reply
            self.events.put(("state", "responding"))

        playback = threading.Thread(target=self._play_reply, args=(reply, audio), daemon=True)
        playback.start()
        recalled = None
        generation_finished = False
        try:
            recalled = self._conversation.context_for(turn) if turn is not None and not turn.intent.explicit else None
            context = self._voice_messages(recalled.history if recalled is not None else self._memory.get_context(10))
            if recalled is not None:
                self.events.put(("trace", (
                    f"[Direct vocal] {turn.model} · Consignes de dialogue · "
                    f"{len(context)} messages et {len(recalled.retrieved.injected_facts)} souvenirs injectés · "
                    f"Résumé : {len(recalled.compressed_context)} caractères."
                )))
            asyncio.run(self._stream_reply(reply, context, turn, recalled))
            generation_finished = True
        finally:
            reply.phrases.put(None)
            playback.join()
            with self._reply_lock:
                self._reply = None
            played = [text for text, mark in reply.playback_marks if mark.is_set()]
            if played:
                text = " ".join(played)
                if recalled is not None and generation_finished and not reply.cancelled.is_set() and reply.playback_error is None:
                    self._conversation.record_reply(turn, text)
                else:
                    self._memory.add_message("assistant", text)
                self.events.put(("assistant", text))

        if reply.playback_error is not None:
            raise RuntimeError(f"La sortie audio a échoué ({reply.playback_error}).")
        if not reply.playback_marks and not reply.cancelled.is_set():
            raise RuntimeError("Ollama n’a fourni aucun texte à lire.")

    def _play_reply(self, reply: _VoiceReply, audio: "DuplexAudio") -> None:
        previous_emotion = None
        pause_ms = 0
        try:
            for phrase in reply.playback_phrases():
                if pause_ms and not audio.write_pause(pause_ms, reply.cancelled):
                    return
                options = {}
                if phrase.length_scale is not None:
                    options["length_scale"] = phrase.length_scale
                has_audio = False
                if getattr(self._tts, "animate", False):
                    blocks = self._tts.speech_blocks(phrase.text, **options)
                else:
                    blocks = ((pcm, rate, None) for pcm, rate in self._tts.synthesize_pcm(phrase.text, **options))
                for pcm, rate, track in blocks:
                    if reply.cancelled.is_set():
                        return
                    if not has_audio:
                        emotion = detect_emotion(phrase.text)
                        with self._reply_lock:
                            if self._stopped.is_set() or reply.cancelled.is_set():
                                return
                            if not reply.playback_started:
                                reply.playback_started = True
                                self.events.put(("state", "speaking"))
                                if gesture := reaction_for(phrase.text):
                                    self.events.put(("gesture", gesture))
                            # Une phrase neutre en milieu de réponse conserve l'expression affichée.
                            if emotion != previous_emotion and (previous_emotion is None or emotion != "neutral"):
                                self.events.put(("emotion", emotion))
                                previous_emotion = emotion
                    sync = {"mouth": self._tts.mouth, "track": track} if track is not None else {}
                    if not audio.write(pcm, rate, reply.cancelled, **sync):
                        return
                    has_audio = True
                if has_audio:
                    reply.playback_marks.append((phrase.text, audio.mark_playback(reply.cancelled)))
                pause_ms = phrase.pause_ms if has_audio else 0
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
        model_name = turn.model if turn is not None else self._engine.model

        async def generate() -> None:
            voice_context, memory_context = context, recalled
            if turn is not None and turn.intent.explicit:
                response = await self._conversation.explicit_reply(turn)
                if reply.cancelled.is_set():
                    return
                if not response.followup:
                    reply.phrases.put(_SpokenPhrase(response.text))
                    return
                memory_context = self._conversation.context_for(turn.after_memory(response))
                voice_context = self._voice_messages(memory_context.history)
            pending = ""
            options = {"adaptive_pacing": True} if reply.adaptive_pacing else {}
            if memory_context is None:
                assistant_name = self._memory.assistant_profile.get("nom", "Anna")
            else:
                assistant_name = memory_context.assistant_name
                options["memory_prompt"] = memory_context.voice_prompt()
            stream = self._engine.stream_voice_response(voice_context, assistant_name, model_name, **options)
            async with aclosing(stream):
                async for text in stream:
                    if reply.cancelled.is_set():
                        return
                    pending = reply.feed(pending + text)
            if pending.strip() and not reply.cancelled.is_set():
                reply.queue_phrase(pending)

        def cancelled():
            if self._model_loading is not None:
                state = self._model_loading.state
                if state.phase != "ready" or state.model != model_name:
                    reply.cancelled.set()
            return reply.cancelled.is_set() or reply.playback_error is not None

        if not cancelled():
            await self._run_until_cancelled(generate(), cancelled)

    @staticmethod
    def _voice_messages(history):
        return [
            {"role": message["role"], "content": message["content"]}
            for message in history
            if message.get("role") in ("user", "assistant")
            and isinstance(message.get("content"), str) and message["content"].strip()
        ]

    @staticmethod
    async def _run_until_cancelled(operation: Coroutine, cancelled: Callable[[], bool]) -> bool:
        task = asyncio.create_task(operation)
        while not task.done():
            if cancelled():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return False
            await asyncio.wait((task,), timeout=0.04)
        if cancelled():
            await asyncio.gather(task, return_exceptions=True)
            return False
        await task
        return True
