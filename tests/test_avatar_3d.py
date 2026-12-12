"""Tests sans périphérique ni contexte OpenGL."""
from importlib import import_module
from threading import Event
from types import SimpleNamespace

import pytest

import avatar_audio
import avatar_3d
import tts_manager

np = pytest.importorskip("numpy")
motion = import_module("Anna 3D.Animation_V2.mouvement")


def test_first_synthesis_reuses_original_pcm_and_falls_back_on_bad_spans(monkeypatch):
    tts = tts_manager.TTSManager()
    pcm = np.arange(800, dtype=np.int16)
    calls = []

    def synthesize(text, include_alignments=False):
        calls.append((text, include_alignments))
        for n in (800, 799):
            yield SimpleNamespace(audio_int16_array=pcm, phoneme_alignments=[
                SimpleNamespace(phoneme="a", num_samples=n)])

    tts.voice = SimpleNamespace(config=SimpleNamespace(sample_rate=16000), synthesize=synthesize)
    tts.animate = True
    monkeypatch.setattr(tts_manager, "aligned_session", lambda path: object())
    first, second = tts.speech_blocks("**Anna**")
    assert calls == [("Anna", True)]
    assert first[0] is pcm and first[2].total == len(pcm)
    assert second[0] is pcm and second[2] is None


def test_output_delay_two_blocks_silence_and_cancel(monkeypatch):
    clock = avatar_audio.MouthClock()
    now = 0
    monkeypatch.setattr(avatar_audio, "monotonic", lambda: now)
    cancel = Event()
    output = avatar_audio.Output(clock, cancel, lambda: .5)
    a, b = [motion.Track(1000, [(ph, 10)]) for ph in "ab"]
    for track in (a, b):
        output.put(None, np.full(10, 128, dtype=np.int16), 1000, track)
    data = np.zeros((24, 1), dtype=np.int16)
    output.callback(data, 24, SimpleNamespace(outputBufferDacTime=.03, currentTime=0), None)
    assert np.all(data[:20] == 64) and not data[20:].any()
    assert clock.position() == (None, None)
    now = .0355
    assert clock.position() == (a, 5)
    now = .0435
    assert clock.position() == (b, 3)
    cancel.set()
    assert clock.position() == (None, None)


def test_live_resampling_and_interruption(monkeypatch):
    duplex = pytest.importorskip("duplex_audio")
    audio = duplex.DuplexAudio()
    now = 0
    monkeypatch.setattr(avatar_audio, "monotonic", lambda: now)
    clock = avatar_audio.MouthClock()
    cancel = Event()
    track = motion.Track(22050, [("o", 1103)])
    audio.write(np.ones(1103, dtype=np.int16), track.rate, cancel, mouth=clock, track=track)
    assert clock.position() == (None, None)
    buf = bytearray(320)
    for j in range(3):
        now = j / 100
        audio._callback(bytes(320), buf, 160, None, None)
    now = .025
    assert clock.position() == (track, 551)
    cancel.set()
    audio._callback(bytes(320), buf, 160, None, None)
    assert not any(buf) and clock.position() == (None, None)


def test_worker_cleanup_on_error(monkeypatch):
    closed = Event()

    class Renderer:
        def draw(self, *args, **kwargs):
            raise RuntimeError("contexte perdu")

        def close(self):
            closed.set()

    monkeypatch.setattr(avatar_3d, "import_module", lambda name:
                        motion if name.endswith("mouvement") else SimpleNamespace(Portrait=Renderer))
    player = avatar_3d.Avatar3D()
    player.request = (232, "happy", None)
    player.worker.join(2)
    assert closed.is_set() and "contexte perdu" in player.error


def test_live_phrase_uses_aligned_track_until_interrupt(monkeypatch):
    import live_voice
    from threading import Thread

    duplex = pytest.importorskip("duplex_audio")
    track = motion.Track(22050, [("f", 22050)])
    pcm = np.ones(track.total, dtype=np.int16)
    tts = SimpleNamespace(animate=True, mouth=avatar_audio.MouthClock(),
                          speech_blocks=lambda text: [(pcm, track.rate, track)])
    session = live_voice.LiveVoiceSession(None, tts, None, None)
    monkeypatch.setattr(session, "_diagnose", lambda *a, **kw: None)
    monkeypatch.setattr(avatar_audio, "monotonic", lambda: 0)
    reply = session._reply = live_voice._VoiceReply()
    reply.queue_phrase("Je suis contente.")
    audio = duplex.DuplexAudio()
    ready = Event()
    enqueue = audio._enqueue

    def notify(frame):
        accepted = enqueue(frame)
        ready.set()
        return accepted

    monkeypatch.setattr(audio, "_enqueue", notify)
    worker = Thread(target=session._play_reply, args=(reply, audio), daemon=True)
    worker.start()
    try:
        assert session.events.get(timeout=2) == ("state", "speaking")
        assert session.events.get(timeout=2) == ("emotion", "happy")
        assert ready.wait(2)
        buf = bytearray(320)
        audio._callback(bytes(320), buf, 160, None, None)
        assert tts.mouth.position()[0] is track
        assert session.interrupt()
        assert tts.mouth.position() == (None, None)
        audio._callback(bytes(320), buf, 160, None, None)
        assert not any(buf)
    finally:
        session.stop()
        worker.join(2)
    assert not worker.is_alive() and reply.playback_error is None
