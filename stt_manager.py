try:
    import sounddevice as sd
    import numpy as np
    from faster_whisper import WhisperModel
    HAS_STT_DEPS = True
except ImportError:
    HAS_STT_DEPS = False

import wave
import logging
import threading
import os
import queue
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional


_PREFERRED_LANGUAGE_WEIGHT = 1.5
_MIN_PREFERRED_LANGUAGE_PROBABILITY = 0.15


class SpeechConfirmation:
    """Confirme une détection acoustique avec Silero sur l'audio micro récent."""

    def __init__(self, sample_rate: int):
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        self._frames = deque(maxlen=40)  # 400 ms de blocs de 10 ms.
        self._tail_samples = int(sample_rate * 0.06)
        self._blocks_since_check = 0
        self._timestamps = get_speech_timestamps
        self._options = VadOptions(
            threshold=0.53, min_speech_duration_ms=48,
            min_silence_duration_ms=80, speech_pad_ms=0,
        )
        # Charger le modèle avant d'ouvrir le flux audio.
        self._timestamps(np.zeros(1024, dtype=np.float32), self._options)

    def observe(self, samples, candidate: bool) -> Optional[bool]:
        """Renvoie la décision après une vérification, ou None entre deux vérifications."""
        self._frames.append(samples)
        self._blocks_since_check += 1
        if not candidate or self._blocks_since_check < 3:
            return None
        self._blocks_since_check = 0
        recent_audio = np.concatenate(self._frames)
        ranges = self._timestamps(recent_audio, self._options)
        return bool(ranges and ranges[-1]["end"] >= len(recent_audio) - self._tail_samples)


@dataclass(frozen=True)
class LiveTranscription:
    text: str
    segments: int
    rejected: int
    max_no_speech: Optional[float] = None
    min_log_probability: Optional[float] = None
    detected_language: Optional[str] = None
    language_probability: Optional[float] = None
    language: Optional[str] = None


class _PhraseBuffer:
    """Détecte les pauses et garde un court tampon avant la parole."""

    def __init__(self, sample_rate: int, silence_threshold: float, silence_duration: float,
                 pre_roll_duration: float, min_phrase_duration: float, live: bool = False):
        self.threshold = silence_threshold
        self.silence_limit = int(sample_rate * silence_duration)
        self.min_phrase = int(sample_rate * min_phrase_duration)
        self.min_voiced = int(sample_rate * 0.15) if live else 0
        self.end_padding = int(sample_rate * 0.14) if live else 0
        self.max_phrase = sample_rate * 25 if live else None
        self.pre_roll = deque(maxlen=int(sample_rate * pre_roll_duration))
        self.audio = []
        self.voiced = 0
        self.silence = 0

    def push(self, block, *, voiced: Optional[bool] = None) -> Optional[list]:
        samples = block.flatten()
        if not len(samples):
            return None

        # Calcul de l'énergie efficace (RMS).
        if voiced is None:
            voiced = np.sqrt(np.mean(samples ** 2)) > self.threshold
        if voiced:
            if not self.audio:
                # Préfixer le début de parole avec le pre-roll.
                self.audio.extend(self.pre_roll)
                self.pre_roll.clear()
            self.audio.extend(samples)
            self.voiced += len(samples)
            self.silence = 0
        elif self.audio:
            self.audio.extend(samples)
            self.silence += len(samples)
        else:
            # Accumulation du pre-roll circulaire.
            self.pre_roll.extend(samples)

        if self.silence >= self.silence_limit or (
            self.max_phrase is not None and len(self.audio) >= self.max_phrase
        ):
            # Finaliser le segment à la prochaine pause ou à la durée maximale du direct.
            return self.finish()
        return None

    def finish(self) -> Optional[list]:
        # Retirer le silence de la fin de l'audio avant la transcription.
        trim = max(0, self.silence - self.end_padding)
        audio = self.audio[:-trim] if trim else self.audio
        voiced = self.voiced
        self.audio = []
        self.voiced = 0
        self.silence = 0
        if len(audio) >= self.min_phrase and voiced >= self.min_voiced and audio:
            return audio
        return None


class STTManager:
    def __init__(
        self, model_name="tiny", on_model_ready=None, on_model_error=None,
        silence_threshold=0.015, silence_duration_limit=0.8,
        pre_roll_duration=0.3, min_phrase_duration=0.3, *,
        get_preferred_language: Callable[[], Optional[str]] = lambda: None,
    ):
        if not HAS_STT_DEPS:
            raise ImportError("Dépendances manquantes pour STT (sounddevice, numpy, faster-whisper).")
        # États du modèle
        self.model_name = model_name
        self.is_model_loading = False
        self.is_model_ready = False
        self.model_load_error = None
        self.model = None
        self._get_preferred_language = get_preferred_language
        
        # États d'enregistrement
        self.is_recording = False
        self.audio_data = []
        self.sample_rate = 16000
        self.stream = None
        
        # Configurations VAD
        self.silence_threshold = silence_threshold
        self.silence_duration_limit = silence_duration_limit
        self.pre_roll_duration = pre_roll_duration
        self.min_phrase_duration = min_phrase_duration
        
        # États de concurrence et de contrôle
        self.lock = threading.Lock()
        self.active_transcriptions = 0
        self.all_done_called = False
        self.flushing = False
        
        # Callbacks pour la GUI
        self.on_model_ready = on_model_ready
        self.on_model_error = on_model_error
        self.on_phrase_transcribed = None
        self.on_all_done = None
        
        # Lancer le chargement du modèle immédiatement
        self._load_model_in_background()

    def _load_model_in_background(self):
        """Lance le chargement du modèle Whisper dans un thread séparé."""
        self.model_load_error = None
        self.is_model_loading = True
        threading.Thread(target=self._load_model_thread, daemon=True).start()

    def _load_model_thread(self):
        """Thread de chargement du modèle."""
        try:
            # Libérer l'ancien modèle s'il existe pour éviter la surconsommation de RAM
            self.model = None
            
            # compute_type="int8" permet de réduire l'utilisation de la RAM
            self.model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            
            self.is_model_ready = True
            self.is_model_loading = False
            
            if self.on_model_ready:
                self.on_model_ready()
                
        except Exception as e:
            self.model_load_error = str(e)
            self.is_model_loading = False
            print(f"[STT_MANAGER] Erreur chargement modèle : {e}")
            if self.on_model_error:
                self.on_model_error(str(e))

    def is_model_installed(self, model_name):
        """Vérifie si le modèle est déjà présent dans le cache Hugging Face local."""
        import os
        # Essayer d'abord HF_HUB_CACHE puis HF_HOME
        cache_dir = os.environ.get("HF_HUB_CACHE")
        if not cache_dir:
            hf_home = os.environ.get("HF_HOME")
            if hf_home:
                cache_dir = os.path.join(hf_home, "hub")
            else:
                cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
        
        model_dir = os.path.join(cache_dir, f"models--Systran--faster-whisper-{model_name}")
        return os.path.isdir(model_dir)

    def download_model(self, model_name, on_complete=None, on_error=None):
        """Télécharge le modèle spécifié depuis Hugging Face dans un thread séparé."""
        def worker():
            try:
                from huggingface_hub import snapshot_download
                repo_id = f"Systran/faster-whisper-{model_name}"
                snapshot_download(repo_id=repo_id, local_files_only=False)
                if on_complete:
                    on_complete()
            except Exception as e:
                print(f"[STT_MANAGER] Erreur téléchargement modèle {model_name} : {e}")
                if on_error:
                    on_error(str(e))
        
        import threading
        threading.Thread(target=worker, daemon=True).start()

    def change_model(self, new_model_name):
        """Change le modèle de transcription et le recharge en arrière-plan."""
        with self.lock:
            if self.is_model_loading:
                return False, "Un modèle est déjà en cours de chargement."
            self.model_name = new_model_name
            self.is_model_ready = False
        self._load_model_in_background()
        return True, "Rechargement lancé."

    def start_recording(self, on_phrase_transcribed=None, on_all_done=None):
        """Démarre la capture audio depuis le micro en mode streaming."""
        if not self.is_model_ready:
            return False, "Le modèle n'est pas encore prêt."
        if self.is_recording:
            return False, "Enregistrement déjà en cours."
            
        self.on_phrase_transcribed = on_phrase_transcribed
        self.on_all_done = on_all_done
        self.is_recording = True
        self.all_done_called = False
        self.active_transcriptions = 0
        
        self.audio_queue = queue.Queue()
        self.phrase_buffer = self.create_phrase_buffer()
        
        def callback(indata, frames, time, status):
            if status:
                print(f"[STT_MANAGER] Attention audio: {status}")
            if self.is_recording:
                self.audio_queue.put(indata.copy())

        try:
            # Enregistrement en mono (channels=1)
            self.stream = sd.InputStream(samplerate=self.sample_rate, channels=1, callback=callback)
            self.stream.start()
            
            # Lancer le thread worker de traitement
            self.worker_thread = threading.Thread(target=self._recording_worker, daemon=True)
            self.worker_thread.start()
            
            return True, "Enregistrement démarré."
        except Exception as e:
            self.is_recording = False
            if self.stream:
                self.stream.close()
                self.stream = None
            return False, f"Erreur lors de l'accès au micro : {str(e)}"

    def create_phrase_buffer(self, live: bool = False) -> _PhraseBuffer:
        # Le direct garde les syllabes proches du seuil, notamment après une interruption.
        pre_roll = max(self.pre_roll_duration, 0.60) if live else self.pre_roll_duration
        min_phrase = min(self.min_phrase_duration, 0.15) if live else self.min_phrase_duration
        return _PhraseBuffer(
            self.sample_rate, self.silence_threshold, self.silence_duration_limit,
            pre_roll, min_phrase, live=live,
        )

    def transcribe_live(self, phrase: list) -> LiveTranscription:
        """Transcrit une phrase et filtre les segments incertains du direct."""
        if not self.is_model_ready:
            raise RuntimeError("Le modèle de transcription n'est pas prêt.")
        segments, detection, language = self._transcribe_segments(
            np.asarray(phrase, dtype=np.float32),
            vad_filter=True, initial_prompt=None, condition_on_previous_text=False,
        )
        segments = list(segments)
        accepted = []
        rejected = 0
        for segment in segments:
            if self._uncertain_segment(segment):
                rejected += 1
                continue
            if segment.text.strip():
                accepted.append(segment.text.strip())

        return LiveTranscription(
            text=" ".join(accepted),
            segments=len(segments),
            rejected=rejected,
            max_no_speech=max((segment.no_speech_prob for segment in segments), default=None),
            min_log_probability=min((segment.avg_logprob for segment in segments), default=None),
            detected_language=detection.language if detection is not None else None,
            language_probability=detection.language_probability if detection is not None else None,
            language=language,
        )

    @staticmethod
    def _uncertain_segment(segment) -> bool:
        return segment.no_speech_prob >= 0.50 and segment.avg_logprob <= -0.80

    def _recording_worker(self):
        """Thread worker traitant le flux audio et détectant les pauses (VAD)."""
        while self.is_recording or not self.audio_queue.empty():
            try:
                block = self.audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue
                
            phrase = self.phrase_buffer.push(block)
            if phrase is not None:
                self._trigger_phrase_transcription(phrase)

    def _trigger_phrase_transcription(self, audio_samples):
        """Lance un thread pour transcrire le segment audio donné."""
        audio_np = np.array(audio_samples, dtype=np.float32)
        with self.lock:
            self.active_transcriptions += 1
            
        threading.Thread(
            target=self._transcribe_phrase_thread,
            args=(audio_np,),
            daemon=True
        ).start()

    def _transcribe_phrase_thread(self, audio_np):
        """Effectue la transcription asynchrone en mémoire et notifie la GUI."""
        try:
            text = self._transcribe_audio(audio_np)
            if text and self.on_phrase_transcribed:
                self.on_phrase_transcribed(text)
                
        except Exception as e:
            print(f"[STT_MANAGER] Erreur de transcription en tâche de fond : {e}")
        finally:
            with self.lock:
                self.active_transcriptions -= 1
            self._maybe_call_all_done()

    def _transcribe_audio(self, audio_np, vad_filter: bool = False) -> str:
        segments, _, _ = self._transcribe_segments(audio_np, vad_filter=vad_filter)
        return " ".join(segment.text for segment in segments).strip()

    def _transcribe_segments(self, audio_np, **options):
        audio = np.clip(audio_np, -1.0, 1.0)
        model = self.model
        preferred_language = self._get_preferred_language()
        segments, detection = model.transcribe(audio, beam_size=5, **options)
        language = detection.language if detection is not None else None
        if (
            not preferred_language or detection is None or language == preferred_language
            or not detection.duration_after_vad
        ):
            return segments, detection, language

        # La préférence départage deux langues plausibles après la détection automatique.
        preferred_probability = dict(detection.all_language_probs or ()).get(preferred_language, 0.0)
        if (
            preferred_probability < _MIN_PREFERRED_LANGUAGE_PROBABILITY
            or preferred_probability * _PREFERRED_LANGUAGE_WEIGHT < detection.language_probability
        ):
            return segments, detection, language

        # Whisper ne décode le texte qu'à l'itération. On peut garder le résultat automatique en réserve.
        try:
            preferred_segments, _ = model.transcribe(
                audio, beam_size=5, language=preferred_language, **options,
            )
            preferred_segments = list(preferred_segments)
        except Exception as exc:
            logging.getLogger(__name__).warning("Essai dans la langue préférée ignoré (%s).", type(exc).__name__)
            return segments, detection, language
        if any(segment.text.strip() and not self._uncertain_segment(segment) for segment in preferred_segments):
            return preferred_segments, detection, preferred_language
        return segments, detection, language

    def _maybe_call_all_done(self):
        """Méthode interne thread-safe appelant le callback on_all_done."""
        call_callback = False
        with self.lock:
            if (not self.is_recording and not self.flushing
                    and self.active_transcriptions == 0 and not self.all_done_called):
                self.all_done_called = True
                call_callback = True
                
        if call_callback and self.on_all_done:
            self.on_all_done()

    def stop_recording(self):
        """Arrête l'enregistrement et force le traitement de l'audio résiduel."""
        if not self.is_recording:
            return
            
        with self.lock:
            self.flushing = True
            self.is_recording = False
        try:
            if self.stream:
                self.stream.close()
                self.stream = None

            # Attendre la fin du worker, puis traiter l'audio restant.
            if hasattr(self, 'worker_thread'):
                self.worker_thread.join(timeout=1.0)
            phrase = self.phrase_buffer.finish()
            if phrase is not None:
                self._trigger_phrase_transcription(phrase)
        finally:
            with self.lock:
                self.flushing = False
            self._maybe_call_all_done()
