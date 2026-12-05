"""Flux micro et haut-parleurs du direct, avec annulation d'écho locale."""

import math
import queue
import sys
import threading
from collections import deque
from contextlib import suppress
from dataclasses import dataclass
from typing import Iterator, Optional

import numpy as np
import sounddevice as sd
from pywebrtc_audio import AudioProcessor
from scipy.signal import resample_poly


SAMPLE_RATE = 16000
FRAME_SAMPLES = SAMPLE_RATE // 100  # 10 ms, format natif du traitement WebRTC.
_SILENCE = bytes(FRAME_SAMPLES * 2)
_ECHO_WINDOW_FRAMES = 4
_ECHO_HISTORY_FRAMES = 44


@dataclass
class _PlaybackFrame:
    cancelled: threading.Event
    pcm: Optional[bytes] = None
    delivered: Optional[threading.Event] = None


class DuplexAudio:
    """Maintient le même flux d'entrée et de sortie pendant toute une session."""

    def __init__(self):
        self._capture: queue.Queue[tuple[bytes, bytes]] = queue.Queue(maxsize=40)
        self._playback: queue.Queue[_PlaybackFrame] = queue.Queue(maxsize=16)
        self._closed = threading.Event()
        self._processor = AudioProcessor(
            sample_rate=SAMPLE_RATE, echo_cancellation=True, noise_suppression=True,
        )
        self._recent_mic = deque(maxlen=_ECHO_WINDOW_FRAMES)
        self._recent_render = deque([_SILENCE] * _ECHO_HISTORY_FRAMES, maxlen=_ECHO_HISTORY_FRAMES)
        self._stream = None

    @staticmethod
    def _device_options() -> Iterator[dict]:
        if sys.platform == "win32":
            for api in sd.query_hostapis():
                if api["name"] == "Windows WASAPI":
                    devices = (api["default_input_device"], api["default_output_device"])
                    if min(devices) >= 0:
                        try:
                            settings = sd.WasapiSettings(auto_convert=True)
                        except TypeError:
                            settings = sd.WasapiSettings()
                        yield {
                            "device": devices,
                            "extra_settings": (settings, settings),
                        }
                    break
        yield {}

    def __enter__(self) -> "DuplexAudio":
        for options in self._device_options():
            stream = None
            try:
                stream = sd.RawStream(
                    samplerate=SAMPLE_RATE, channels=(1, 1), dtype="int16",
                    blocksize=FRAME_SAMPLES, latency="low", callback=self._callback, **options,
                )
                stream.start()
            except sd.PortAudioError as exc:
                if stream is not None:
                    with suppress(sd.PortAudioError):
                        stream.close()
                last_error = exc
                continue
            self._stream = stream
            self._processor.stream_delay_ms = max(0, min(500, round(sum(stream.latency) * 1000)))
            return self
        raise RuntimeError(f"L’ouverture simultanée du micro et de la sortie audio a échoué ({last_error}).")

    def __exit__(self, exc_type, exc, tb) -> None:
        self._closed.set()
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def _callback(self, indata, outdata, frames, timing, status) -> None:
        if frames != FRAME_SAMPLES:
            outdata[:] = bytes(len(outdata))
            return

        rendered = _SILENCE
        while True:
            try:
                block = self._playback.get_nowait()
            except queue.Empty:
                break
            if block.cancelled.is_set() or self._closed.is_set():
                continue
            if block.delivered is not None:
                block.delivered.set()
            if block.pcm is not None:
                rendered = block.pcm
                break

        outdata[:] = rendered
        # La référence contient le PCM réellement soumis à la sortie, même après une coupure.
        pair = (bytes(indata), rendered)
        try:
            self._capture.put_nowait(pair)
        except queue.Full:
            # Prioriser les échantillons récents si le traitement a pris du retard.
            try:
                self._capture.get_nowait()
            except queue.Empty:
                pass
            self._capture.put_nowait(pair)

    def read(self) -> Optional[tuple[np.ndarray, bool]]:
        """Renvoie le bloc micro nettoyé et l'activité vocale de ce bloc."""
        try:
            captured, rendered = self._capture.get(timeout=0.05)
        except queue.Empty:
            if self._stream is not None and not self._stream.active:
                raise RuntimeError("Le flux audio du direct s’est interrompu.")
            return None
        clean = self._processor.process(
            np.frombuffer(captured, dtype=np.int16), np.frombuffer(rendered, dtype=np.int16),
        ).astype(np.float32) / 32768
        self._recent_mic.append(captured)
        self._recent_render.append(rendered)
        rms = np.sqrt(np.mean(clean ** 2))
        voiced = (
            rms >= 0.006
            and self._processor.speech_probability >= 0.45
            and not self._matches_recent_output()
        )
        return clean, voiced

    def _matches_recent_output(self) -> bool:
        """Vérifie si la parole détectée correspond à un retour retardé des haut-parleurs."""
        if len(self._recent_mic) < _ECHO_WINDOW_FRAMES or not any(
            frame != _SILENCE for frame in self._recent_render
        ):
            return False

        # Comparer 40 ms de micro à 440 ms de lecture, à 4 kHz pour limiter le calcul.
        mic = np.frombuffer(b"".join(self._recent_mic), dtype=np.int16).reshape(-1, 4).mean(axis=1)
        speaker = np.frombuffer(b"".join(self._recent_render), dtype=np.int16).reshape(-1, 4).mean(axis=1)
        mic -= mic.mean()
        size = len(mic)
        offsets = np.correlate(speaker, mic, mode="valid")
        energy = np.concatenate(([0.0], np.cumsum(speaker ** 2)))
        total = np.concatenate(([0.0], np.cumsum(speaker)))
        speaker_energy = energy[size:] - energy[:-size] - (total[size:] - total[:-size]) ** 2 / size
        scale = np.maximum(speaker_energy * np.dot(mic, mic), 1.0)
        return bool(np.any(offsets ** 2 >= 0.88 ** 2 * scale))

    def write(self, samples: np.ndarray, sample_rate: int, volume: float, cancelled: threading.Event) -> bool:
        """Alimente la sortie avec une file courte pour pouvoir interrompre la lecture."""
        if sample_rate != SAMPLE_RATE:
            divisor = math.gcd(sample_rate, SAMPLE_RATE)
            samples = resample_poly(samples.astype(np.float32), SAMPLE_RATE // divisor, sample_rate // divisor)
        pcm = np.clip(samples * volume, -32768, 32767).astype(np.int16).tobytes()
        for i in range(0, len(pcm), len(_SILENCE)):
            frame = pcm[i:i + len(_SILENCE)].ljust(len(_SILENCE), b"\x00")
            if not self._enqueue(_PlaybackFrame(cancelled, pcm=frame)):
                return False
        return True

    def mark_playback(self, cancelled: threading.Event) -> threading.Event:
        """Marque la fin d'une phrase pour conserver les phrases effectivement jouées."""
        delivered = threading.Event()
        self._enqueue(_PlaybackFrame(cancelled, delivered=delivered))
        return delivered

    def _enqueue(self, block: _PlaybackFrame) -> bool:
        while not (self._closed.is_set() or block.cancelled.is_set()):
            try:
                self._playback.put(block, timeout=0.02)
                return True
            except queue.Full:
                continue
        return False
