import asyncio
import json
import queue
import threading
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

duplex_audio = pytest.importorskip("duplex_audio")
import live_voice
from ai_engine import AIEngine
from config import CONVERSATION_PROMPT
from conversation_memory import ConversationMemory
from live_voice import LiveVoiceSession
from memory_manager import MemoryManager
from model_loading import ModelLoading
from settings_manager import ConversationPreferences, SettingsManager
from stt_manager import LiveTranscription, STTManager, SpeechConfirmation
from tts_manager import TTSManager


class _InMemoryHistory:
    assistant_profile = {"nom": "Anna"}

    def __init__(self):
        self.history = []

    def add_message(self, role, content):
        self.history.append({"role": role, "content": content})

    def get_context(self, size):
        return self.history[-size:]


class _ScriptedOllama:
    model = "llama3"

    def __init__(self, reply):
        self.reply = reply
        self.contexts = []

    async def warm_voice_model(self, model_name):
        pass

    def stream_voice_response(self, context, assistant_name, model_name):
        self.contexts.append(context)
        return self.reply(len(self.contexts))


@pytest.fixture
def duplex(monkeypatch, tmp_path):
    frame_size = duplex_audio.FRAME_SAMPLES
    quiet = bytes(frame_size * 2)
    voiced = np.full(frame_size, 3000, dtype=np.int16).tobytes()
    frames = queue.SimpleQueue()
    transcripts = queue.SimpleQueue()
    heard = queue.SimpleQueue()
    streams = []
    allow_confirmation = threading.Event()
    allow_confirmation.set()
    candidate_rejected = threading.Event()
    diagnostics = []

    class PassThrough:
        speech_probability = 1.0

        def __init__(self, **kwargs):
            pass

        def process(self, near, far):
            return near

    class Stream:
        latency = (0.01, 0.02)

        def __init__(self, callback, **kwargs):
            self.callback = callback
            self.closed = threading.Event()
            streams.append(self)

        @property
        def active(self):
            return not self.closed.is_set()

        def start(self):
            self.worker = threading.Thread(target=self._transfer, daemon=True)
            self.worker.start()

        def _transfer(self):
            while self.active:
                try:
                    captured = frames.get_nowait()
                except queue.Empty:
                    captured = quiet
                played = bytearray(quiet)
                self.callback(captured, played, frame_size, None, None)
                if played != quiet:
                    heard.put(int.from_bytes(played[:2], "little", signed=True))
                self.closed.wait(0.002)

        def close(self):
            self.closed.set()
            self.worker.join()

    class Voice:
        config = SimpleNamespace(sample_rate=duplex_audio.SAMPLE_RATE)

        def synthesize(self, text):
            first_reply = text.startswith("Première")
            samples = np.full(
                frame_size * (300 if first_reply else 12), 1000 if first_reply else 2000, dtype=np.int16,
            )
            yield SimpleNamespace(audio_int16_array=samples)

    def make_noise():
        for _ in range(20):
            frames.put(voiced)

    def record(text):
        transcripts.put(text)
        make_noise()

    def transcribe(phrase):
        assert streams[0].active
        assert np.count_nonzero(phrase) >= frame_size * 15
        return LiveTranscription(transcripts.get_nowait(), segments=1, rejected=0)

    class Confirmation:
        def __init__(self, sample_rate):
            pass

        def observe(self, samples, candidate):
            return allow_confirmation.is_set() if candidate else None

    def diagnose(message):
        diagnostics.append(message)
        if "event=candidate_rejected" in message:
            candidate_rejected.set()

    monkeypatch.setattr(duplex_audio, "AudioProcessor", PassThrough)
    monkeypatch.setattr(duplex_audio.DuplexAudio, "_device_options", staticmethod(lambda: iter(({},))))
    monkeypatch.setattr(duplex_audio.sd, "RawStream", Stream)
    monkeypatch.setattr(STTManager, "_load_model_in_background", lambda self: None)
    monkeypatch.setattr(live_voice, "SpeechConfirmation", Confirmation)
    monkeypatch.setattr(live_voice, "log_diagnostic", diagnose)
    stt = STTManager()
    stt.is_model_ready = True
    stt.transcribe_live = transcribe
    monkeypatch.setattr("tts_manager.VOICES_DIR", str(tmp_path))
    tts = TTSManager()
    tts.voice = Voice()
    tts.volume = 1.0
    return SimpleNamespace(
        stt=stt, tts=tts, record=record, heard=heard, streams=streams,
        make_noise=make_noise, allow_confirmation=allow_confirmation,
        candidate_rejected=candidate_rejected, diagnostics=diagnostics,
    )


def _expect(session, kind, text=None):
    while True:
        event_kind, event_text = session.events.get(timeout=5)
        assert event_kind != "error", event_text
        if event_kind == kind and (text is None or event_text == text):
            return


def test_same_microphone_stream_during_generation_and_playback(duplex):
    memory = _InMemoryHistory()
    finish_generation = threading.Event()
    duplex.tts.volume = 0.5

    async def reply(turn):
        if turn == 2:
            yield "Oh, je suis désolée que ta journée ait été difficile."
            return
        yield "Ça me fait plaisir de te voir aussi. "
        while not finish_generation.is_set():
            await asyncio.sleep(0.01)
        yield "Comment ça va?"

    engine = _ScriptedOllama(reply)
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, memory)
    session.start()
    try:
        _expect(session, "state", "listening")
        greeting = "Bonjour, je suis content de te voir."
        duplex.record(greeting)
        _expect(session, "state", "speaking")
        _expect(session, "emotion", "happy")
        assert duplex.heard.get(timeout=5) == 1000
        assert duplex.streams[0].active
        finish_generation.set()
        assert session.events.get(timeout=5) == ("assistant", "Ça me fait plaisir de te voir aussi. Comment ça va?")
        _expect(session, "state", "listening")

        duplex.record("J’ai eu une journée difficile.")
        _expect(session, "emotion", "sad")
        _expect(session, "assistant", "Oh, je suis désolée que ta journée ait été difficile.")
        _expect(session, "state", "listening")
        assert len(duplex.streams) == 1
        assert duplex.streams[0].active
        assert engine.contexts[0][-1] == {"role": "user", "content": greeting}
    finally:
        session.stop()
        _expect(session, "finished")
    assert duplex.streams[0].closed.is_set()


def test_adaptive_pacing_applies_per_phrase_without_speaking_markers(duplex, monkeypatch):
    pytest.importorskip("piper.config")
    style = "Je préfère les répliques courtes."
    SettingsManager().set_conversation_preferences(ConversationPreferences(style, True))
    memory = _InMemoryHistory()
    spoken = []
    pauses = []
    write_pause = duplex_audio.DuplexAudio.write_pause

    def synthesize(text, syn_config=None):
        spoken.append((text, syn_config.length_scale if syn_config else None))
        yield SimpleNamespace(audio_int16_array=np.full(duplex_audio.FRAME_SAMPLES, 2000, dtype=np.int16))

    def record_pause(audio, milliseconds, cancelled):
        pauses.append(milliseconds)
        return write_pause(audio, milliseconds, cancelled)

    duplex.tts.voice.config.length_scale = 1.05
    duplex.tts.voice.synthesize = synthesize
    monkeypatch.setattr(duplex_audio.DuplexAudio, "write_pause", record_pause)

    def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        if request.url.path == "/api/generate":
            return httpx.Response(200, json={"done": True, "done_reason": "load"})
        assert request.url.path == "/api/chat"
        prompt = json.loads(request.content)["messages"][0]["content"]
        assert CONVERSATION_PROMPT.format(name="Anna") in prompt
        assert "Date et heure locales" in prompt
        assert style in prompt
        assert "[[voix 100 120]]" in prompt
        chunks = (
            "[[vo", "ix 90 125]]\nUne première phrase. ",
            "[[voix lent 20]] Puis une deuxième. ",
            "[[voix 130 500]] Et une troisième. ", "Un dernier mot.",
        )
        lines = [json.dumps({"message": {"content": chunk}, "done": False}) for chunk in chunks]
        lines.append(json.dumps({"done": True}))
        return httpx.Response(200, text="\n".join(lines))

    engine = AIEngine()
    monkeypatch.setattr(engine, "_local_voice_client", lambda: httpx.AsyncClient(
        base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(handle),
    ))
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, memory)
    session.start()
    try:
        _expect(session, "state", "listening")
        duplex.record("Comment ça va aujourd’hui ?")
        expected = "Une première phrase. Puis une deuxième. Et une troisième. Un dernier mot."
        _expect(session, "assistant", expected)
        assert memory.history[-1] == {"role": "assistant", "content": expected}
        assert spoken == [
            ("Une première phrase.", pytest.approx(1.05 * 100 / 90)),
            ("Puis une deuxième.", None),
            ("Et une troisième.", pytest.approx(1.05 * 100 / 115)),
            ("Un dernier mot.", None),
        ]
        assert pauses == [125, 300]
    finally:
        session.stop()
        _expect(session, "finished")


@pytest.mark.parametrize("during_playback", [False, True])
def test_voiced_interruption_cancels_reply_and_transcribes_next_turn(duplex, during_playback):
    memory = _InMemoryHistory()
    waiting_for_ollama = threading.Event()
    closed_generation = threading.Event()

    async def reply(turn):
        if turn == 2:
            yield "Je t’écoute."
            return
        try:
            if during_playback:
                yield "Première phrase, je suis contente. "
            waiting_for_ollama.set()
            await asyncio.Event().wait()
        finally:
            closed_generation.set()

    engine = _ScriptedOllama(reply)
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, memory)
    session.start()
    try:
        _expect(session, "state", "listening")
        duplex.record("Premier tour")
        assert waiting_for_ollama.wait(timeout=5)
        _expect(session, "state", "speaking" if during_playback else "responding")
        if during_playback:
            _expect(session, "emotion", "happy")
            assert duplex.heard.get(timeout=5) == 1000
        duplex.record("Attends, autre question")
        _expect(session, "state", "barge_in")
        assert closed_generation.wait(timeout=5)
        _expect(session, "emotion", "neutral")
        _expect(session, "assistant", "Je t’écoute.")
        assert len(duplex.streams) == 1
        assert duplex.streams[0].active
        assert [message["content"] for message in memory.history] == [
            "Premier tour", "Attends, autre question", "Je t’écoute.",
        ]
        phase = "speaking" if during_playback else "responding"
        assert any("event=interruption" in line and f"phase={phase}" in line
                   for line in duplex.diagnostics)
    finally:
        session.stop()
        _expect(session, "finished")


def test_unconfirmed_noise_does_not_interrupt_or_reach_whisper(duplex):
    memory = _InMemoryHistory()
    closed_generation = threading.Event()

    async def reply(turn):
        try:
            await asyncio.Event().wait()
            yield ""
        finally:
            closed_generation.set()

    engine = _ScriptedOllama(reply)
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, memory)
    session.start()
    try:
        _expect(session, "state", "listening")
        duplex.record("La demande de test")
        _expect(session, "state", "responding")
        duplex.allow_confirmation.clear()
        duplex.make_noise()
        assert duplex.candidate_rejected.wait(timeout=5)
        assert not closed_generation.is_set()
        assert [m["content"] for m in memory.history] == ["La demande de test"]
        assert all("La demande de test" not in line for line in duplex.diagnostics)
    finally:
        session.stop()
        _expect(session, "finished")


def test_ending_session_during_model_load_never_opens_mic(duplex):
    model_loading = threading.Event()
    cancelled_load = threading.Event()

    class Engine:
        model = "llama3"

        async def warm_voice_model(self, model_name):
            try:
                model_loading.set()
                await asyncio.Event().wait()
            finally:
                cancelled_load.set()

    session = LiveVoiceSession(duplex.stt, duplex.tts, Engine(), _InMemoryHistory())
    session.start()
    try:
        assert model_loading.wait(timeout=5)
        assert not duplex.streams
    finally:
        session.stop()
        _expect(session, "finished")
    assert cancelled_load.is_set()
    assert not duplex.streams


def test_direct_waits_for_the_shared_model_preload(duplex):
    started = threading.Event()
    finished = threading.Event()

    class Engine:
        model = "llama3"

        async def load_model(self, model_name, context_size):
            started.set()
            while not finished.is_set():
                await asyncio.sleep(0.01)
            return True

        async def unload_model(self, model_name):
            pass

    engine = Engine()
    loading = ModelLoading(engine, SimpleNamespace(reserve_model=nullcontext))
    loading.select(engine.model, 8192)
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, _InMemoryHistory(), model_loading=loading)
    session.start()
    try:
        assert started.wait(3)
        assert not duplex.streams
        finished.set()
        _expect(session, "state", "listening")
        assert len(duplex.streams) == 1
    finally:
        session.stop()
        loading.close()
        _expect(session, "finished")


def test_loading_dolphin_pauses_memory_work_until_the_model_is_ready(duplex):
    memory = MemoryManager()
    memory_started = threading.Event()
    memory_cancelled = threading.Event()
    memory_retried = threading.Event()
    finish_loading = threading.Event()

    class Engine:
        model = "gemma4:latest"

        async def plan_memory(self, message, action, recent, known, model_name):
            if model_name == "dolphin-llama3:8b":
                memory_retried.set()
                return []
            memory_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                memory_cancelled.set()

        async def warm_voice_model(self, model_name):
            assert model_name == "dolphin-llama3:8b"
            while not finish_loading.is_set():
                await asyncio.sleep(0.01)

    engine = Engine()
    conversation = ConversationMemory(memory, engine, SettingsManager())
    conversation.quiet_delay = 0
    with conversation.turn("Mon atelier s’appelle Atelier Lune."):
        pass
    assert memory_started.wait(timeout=5)

    engine.model = "dolphin-llama3:8b"
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, memory, conversation=conversation)
    session.start()
    try:
        _expect(session, "state", "warming")
        assert memory_cancelled.wait(timeout=2)
        assert not memory_retried.wait(timeout=0.15)
        assert not duplex.streams
        finish_loading.set()
        _expect(session, "state", "listening")
        assert memory_retried.wait(timeout=5)
    finally:
        session.stop()
        _expect(session, "finished")
        conversation.defer_background()
        if worker := conversation._worker:
            worker.join(timeout=5)
            assert not worker.is_alive()


def test_switching_models_during_startup_cancels_the_previous_load(duplex):
    model_loading = threading.Event()
    cancelled_load = threading.Event()
    loaded_models = []

    class Engine:
        model = "gemma4:latest"

        async def warm_voice_model(self, model_name):
            if model_name == "gemma4:latest":
                model_loading.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled_load.set()
            loaded_models.append(model_name)

    engine = Engine()
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, _InMemoryHistory())
    session.start()
    try:
        assert model_loading.wait(timeout=5)
        engine.model = "dolphin-llama3:8b"
        _expect(session, "state", "listening")
        assert cancelled_load.is_set()
        assert loaded_models == ["dolphin-llama3:8b"]
    finally:
        session.stop()
        _expect(session, "finished")


def test_stalled_ollama_load_ends_the_session_with_an_error(duplex, monkeypatch):
    request_cancelled = threading.Event()

    async def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={})
        assert request.url.path == "/api/generate"
        try:
            await asyncio.Event().wait()
        finally:
            request_cancelled.set()

    engine = AIEngine()
    engine.model = "dolphin-llama3:8b"
    monkeypatch.setattr(engine, "_get_request_timeout", lambda: 0.2)
    monkeypatch.setattr(engine, "_local_voice_client", lambda: httpx.AsyncClient(
        base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(handle),
    ))
    session = LiveVoiceSession(duplex.stt, duplex.tts, engine, _InMemoryHistory())
    session.start()
    try:
        _expect(session, "state", "warming")
        kind, message = session.events.get(timeout=2)
        assert kind == "error"
        assert engine.model in message
        assert "0.2 s" in message
        _expect(session, "finished")
        assert request_cancelled.is_set()
        assert not duplex.streams
    finally:
        session.stop()


def test_live_volume_changes_apply_to_queued_audio_and_echo_reference(duplex):
    transport = duplex_audio.DuplexAudio(get_volume=lambda: duplex.tts.volume)
    frame_size = duplex_audio.FRAME_SAMPLES
    samples = np.full(frame_size * 4, 3000, dtype=np.int16)
    cancelled = threading.Event()
    assert transport.write(samples, duplex_audio.SAMPLE_RATE, cancelled)

    capture = bytes(frame_size * 2)
    output = bytearray(capture)
    for volume, expected_level in [(1.0, 3000), (0.25, 750), (0.0, 0), (0.5, 1500)]:
        duplex.tts.volume = volume
        transport._callback(capture, output, frame_size, None, None)
        expected = np.full(frame_size, expected_level, dtype=np.int16).tobytes()
        assert output == expected
        assert transport._capture.get_nowait() == (capture, expected)


def test_cancelled_frames_are_not_played_or_used_as_echo_reference():
    transport = duplex_audio.DuplexAudio()
    frame_size = duplex_audio.FRAME_SAMPLES
    cancelled = threading.Event()
    transport.write(np.full(frame_size, 3000, dtype=np.int16), duplex_audio.SAMPLE_RATE, cancelled)
    mark = transport.mark_playback(cancelled)
    cancelled.set()

    capture = bytes(frame_size * 2)
    output = bytearray(capture)
    transport._callback(capture, output, frame_size, None, None)
    assert output == capture
    assert transport._capture.get_nowait() == (capture, capture)
    assert not mark.is_set()


def test_webrtc_filters_delayed_echo_without_detecting_near_speech():
    transport = duplex_audio.DuplexAudio()
    rate = duplex_audio.SAMPLE_RATE
    size = duplex_audio.FRAME_SAMPLES
    delay = int(0.06 * rate)
    transport._processor.stream_delay_ms = 60

    rng = np.random.default_rng(584)
    time = np.arange(rate * 3) / rate
    envelope = 0.45 + 0.40 * np.sin(2 * np.pi * 4.7 * time) ** 2
    far = (rng.normal(0, 5700, len(time)) * envelope).astype(np.int16)
    echo = (np.pad(far, (delay, 0))[:len(far)] * 0.65).astype(np.int16)
    recent = deque(maxlen=14)
    filtered = []
    for start in range(0, len(far), size):
        end = start + size
        transport._capture.put_nowait((echo[start:end].tobytes(), far[start:end].tobytes()))
        clean, voiced = transport.read()
        recent.append(voiced)
        assert sum(recent) < 6
        filtered.append(clean)

    after_convergence = np.concatenate(filtered)[rate:]
    assert np.std(after_convergence) < 0.25 * np.std(echo[rate:]) / 32768


def test_residual_echo_gate_keeps_independent_voice_during_playback():
    transport = duplex_audio.DuplexAudio()
    # Simuler un écho résiduel marqué en fournissant le signal brut au détecteur.
    transport._processor = SimpleNamespace(
        process=lambda near, far: near,
        speech_probability=1.0,
    )
    rate = duplex_audio.SAMPLE_RATE
    size = duplex_audio.FRAME_SAMPLES
    rng = np.random.default_rng(8)
    far = rng.normal(0, 4000, rate * 2).astype(np.int16)
    echo = (
        0.50 * np.pad(far, (size * 6, 0))[:len(far)]
        + 0.45 * np.pad(far, (size * 13, 0))[:len(far)]
        - 0.25 * np.pad(far, (size * 21, 0))[:len(far)]
    )
    start_voice, end_voice = rate, rate + rate // 2
    near = echo.copy()
    near[start_voice:end_voice] += rng.normal(0, 2800, end_voice - start_voice)
    near = near.astype(np.int16)

    heard = []
    for start in range(0, len(far), size):
        end = start + size
        transport._capture.put_nowait((near[start:end].tobytes(), far[start:end].tobytes()))
        _, voiced = transport.read()
        if voiced:
            heard.append(start)
    assert all(start_voice <= start < end_voice + size * 4 for start in heard)
    assert sum(start_voice <= start < start_voice + size * 14 for start in heard) >= 6


def test_transcription_detects_language_and_live_voice_filters_uncertain_segments():
    seen = []

    def transcribe(audio, **options):
        seen.append(options)
        return iter([
            SimpleNamespace(text=" Fantôme.", no_speech_prob=0.59, avg_logprob=-0.99),
            SimpleNamespace(text=" Non.", no_speech_prob=0.61, avg_logprob=-0.30),
        ]), None

    manager = STTManager.__new__(STTManager)
    manager.is_model_ready = True
    manager.model_name = "small"
    manager._get_preferred_language = lambda: None
    manager.model = SimpleNamespace(transcribe=transcribe)
    assert manager.transcribe_live([0.0] * 320) == LiveTranscription("Non.", 2, 1, 0.61, -0.99)
    assert seen[-1]["initial_prompt"] is None
    assert seen[-1].get("language") is None
    assert not seen[-1]["condition_on_previous_text"]
    manager._transcribe_audio(np.zeros(320, dtype=np.float32))
    assert seen[-1].get("initial_prompt") is None
    assert seen[-1].get("language") is None


@pytest.mark.parametrize(
    "scores, preferred, speech_duration, retry, calls, language",
    [
        ({"no": 0.45, "fr": 0.40}, "fr", 1.0, "valid", [None, "fr"], "fr"),
        ({"pt": 0.45, "es": 0.40}, "es", 1.0, "valid", [None, "es"], "es"),
        ({"ja": 0.45, "ko": 0.40}, "ko", 1.0, "valid", [None, "ko"], "ko"),
        ({"en": 0.97, "fr": 0.02}, "fr", 1.0, "valid", [None], "en"),
        ({"no": 0.18, "fr": 0.13}, "fr", 1.0, "valid", [None], "no"),
        ({"fr": 0.80}, "fr", 1.0, "valid", [None], "fr"),
        ({"no": 0.45, "fr": 0.40}, None, 1.0, "valid", [None], "no"),
        ({"no": 0.45, "fr": 0.40}, "fr", 0.0, "valid", [None], "no"),
        ({"no": 0.45, "fr": 0.40}, "fr", 1.0, "uncertain", [None, "fr"], "no"),
        ({"pt": 0.45, "es": 0.40}, "es", 1.0, "error", [None, "es"], "pt"),
    ],
    ids=[
        "prefer-french", "prefer-spanish", "prefer-korean", "clear-english", "low-preference-score",
        "already-preferred", "automatic", "silence", "unusable-retry", "failed-retry",
    ],
)
def test_speech_language_preference(scores, preferred, speech_duration, retry, calls, language):
    seen = []
    detected = max(scores, key=scores.get)
    score = scores[detected]
    info = SimpleNamespace(
        language=detected, language_probability=score, duration_after_vad=speech_duration,
        all_language_probs=list(scores.items()),
    )

    def transcribe(audio, **options):
        candidate = options.get("language")
        seen.append(candidate)

        def segments():
            if candidate and retry == "error":
                raise RuntimeError("Décodage impossible")
            uncertain = candidate and retry == "uncertain"
            yield SimpleNamespace(
                text=candidate or detected, no_speech_prob=0.6 if uncertain else 0.1,
                avg_logprob=-0.95 if uncertain else -0.2,
            )

        return segments(), info

    manager = STTManager.__new__(STTManager)
    manager.is_model_ready = True
    manager._get_preferred_language = lambda: preferred
    manager.model = SimpleNamespace(transcribe=transcribe)

    result = manager.transcribe_live([0.0] * 320)
    assert seen == calls
    assert (result.text, result.language) == (language, language)
    assert (result.detected_language, result.language_probability) == (detected, score)
    seen.clear()
    assert manager._transcribe_audio(np.zeros(320, dtype=np.float32)) == language
    assert seen == calls


def test_silero_rejects_brief_broadband_noise():
    confirmation = SpeechConfirmation(duplex_audio.SAMPLE_RATE)
    frame_size = duplex_audio.FRAME_SAMPLES
    rng = np.random.default_rng(12)
    signal = np.zeros(frame_size * 60, dtype=np.float32)
    signal[frame_size * 27:frame_size * 33] = rng.normal(0, 0.1, frame_size * 6)
    decisions = [confirmation.observe(frame, True) for frame in signal.reshape(-1, frame_size)]
    assert False in decisions
    assert True not in decisions
