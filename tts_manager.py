import os
import threading
import urllib.request
import re
from contextlib import ExitStack
from typing import Callable, Iterable, Iterator, Optional

try:
    import sounddevice as sd
    import numpy as np
    HAS_TTS_DEPS = True
except ImportError:
    HAS_TTS_DEPS = False

# piper sera importé dynamiquement pour éviter les erreurs si installé à chaud

VOICES_DIR = "voices"

# Dictionnaire de configuration des voix Piper disponibles en français
PIPER_VOICES = {
    "fr_FR-siwis-medium": {
        "name": "Féminine (Siwis - Fluide)",
        "gender": "Féminin",
        "realism": "Élevé (Recommandé)",
        "size": "~16 Mo",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx.json?download=true",
        "description": "Voix féminine très naturelle et expressive, idéale pour une assistance fluide."
    },
    "fr_FR-upmc-medium": {
        "name": "Féminine (UPMC - Standard)",
        "gender": "Féminin",
        "realism": "Standard",
        "size": "~15 Mo",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx.json?download=true",
        "description": "Voix féminine claire et douce. La voix par défaut historique de l'application."
    },
    "fr_FR-siwis-low": {
        "name": "Féminine Légère (Siwis - Low)",
        "gender": "Féminin",
        "realism": "Moyen",
        "size": "~8 Mo",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/low/fr_FR-siwis-low.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/low/fr_FR-siwis-low.onnx.json?download=true",
        "description": "Version plus légère de la voix féminine Siwis, consomme moins de ressources."
    },
    "fr_FR-tom-medium": {
        "name": "Masculine Grave (Tom)",
        "gender": "Masculin",
        "realism": "Bon",
        "size": "~15 Mo",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/tom/medium/fr_FR-tom-medium.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/tom/medium/fr_FR-tom-medium.onnx.json?download=true",
        "description": "Voix masculine plus grave, posée et posée sur un ton calme."
    },
    "fr_FR-gilles-low": {
        "name": "Masculine Rapide (Gilles)",
        "gender": "Masculin",
        "realism": "Standard",
        "size": "~8 Mo",
        "onnx_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/gilles/low/fr_FR-gilles-low.onnx?download=true",
        "json_url": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/gilles/low/fr_FR-gilles-low.onnx.json?download=true",
        "description": "Voix masculine légère de qualité standard, diction rapide."
    }
}

class TTSManager:
    PIPER_VOICES = PIPER_VOICES

    def __init__(self):
        self.PIPER_VOICES = PIPER_VOICES
        self.voices_dir = VOICES_DIR
        if not os.path.exists(self.voices_dir):
            os.makedirs(self.voices_dir)
            
        self.available_voices = self._scan_voices()
        self.current_voice_name = None
        self.voice = None
        self.is_playing = False
        self.current_session = 0
        self.stream = None
        self.lock = threading.RLock()
        self.volume = 0.5  # Volume par défaut à 50%
        
        # Vérification dynamique des dépendances
        self.has_deps = self.check_dependencies()
        
        # Charger une voix par défaut au démarrage si des voix sont disponibles
        if self.has_deps and self.available_voices:
            if "fr_FR-upmc-medium" in self.available_voices:
                self.load_voice("fr_FR-upmc-medium")
            else:
                self.load_voice(self.available_voices[0])

    def check_dependencies(self):
        """Vérifie si les dépendances nécessaires à TTS sont importables."""
        try:
            import sounddevice as sd
            import numpy as np
            # Vérifier aussi si piper est installé
            from piper.voice import PiperVoice
            return True
        except ImportError:
            return False

    def _scan_voices(self):
        """Scanne le dossier local à la recherche de modèles Piper."""
        voices = []
        if os.path.exists(self.voices_dir):
            for file in os.listdir(self.voices_dir):
                if file.endswith(".onnx"):
                    name = file[:-5]
                    # Vérifier si le fichier config JSON existe aussi
                    if os.path.exists(os.path.join(self.voices_dir, f"{file}.json")):
                        voices.append(name)
        return voices

    def download_default_voice(self, on_progress=None):
        """Rétrocompatibilité : télécharge la voix masculine UPMC par défaut."""
        self.download_voice("fr_FR-upmc-medium", on_progress)

    def download_voice(self, voice_id, on_progress=None, on_complete=None, on_error=None):
        """Télécharge un modèle de voix spécifié depuis HuggingFace en tâche de fond."""
        def _download():
            try:
                voice_info = PIPER_VOICES.get(voice_id)
                if not voice_info:
                    raise ValueError(f"Voix non reconnue : {voice_id}")
                
                onnx_url = voice_info["onnx_url"]
                json_url = voice_info["json_url"]
                
                onnx_path = os.path.join(self.voices_dir, f"{voice_id}.onnx")
                json_path = os.path.join(self.voices_dir, f"{voice_id}.onnx.json")
                
                if on_progress: on_progress("Modèle : 0% (DL)...")
                urllib.request.urlretrieve(onnx_url, onnx_path)
                
                if on_progress: on_progress("Config (DL)...")
                urllib.request.urlretrieve(json_url, json_path)
                
                self.available_voices = self._scan_voices()
                
                # Chargement automatique de la voix après téléchargement
                if on_progress: on_progress("Chargement...")
                loaded = self.load_voice(voice_id)
                
                if loaded:
                    if on_progress: on_progress("Voix prête.")
                    if on_complete: on_complete()
                else:
                    raise RuntimeError(f"Échec du chargement de la voix {voice_id}")
                    
            except Exception as e:
                print(f"[TTS_MANAGER] Erreur téléchargement voix {voice_id}: {e}")
                if on_progress: on_progress("Erreur DL.")
                if on_error: on_error(str(e))
        
        threading.Thread(target=_download, daemon=True).start()

    def get_voices(self):
        return self.available_voices

    def load_voice(self, voice_name):
        """Charge le modèle Piper en mémoire."""
        try:
            from piper.voice import PiperVoice
        except Exception as e:
            print(f"[TTS_MANAGER] piper-tts n'est pas accessible : {e}")
            self.voice = None
            return False
            
        onnx_path = os.path.join(self.voices_dir, f"{voice_name}.onnx")
        json_path = os.path.join(self.voices_dir, f"{voice_name}.onnx.json")
        
        if not os.path.exists(onnx_path) or not os.path.exists(json_path):
            return False
            
        try:
            self.voice = PiperVoice.load(onnx_path, config_path=json_path)
            self.current_voice_name = voice_name
            print(f"[TTS_MANAGER] Voix {voice_name} chargée.")
            return True
        except Exception as e:
            print(f"[TTS_MANAGER] Erreur chargement voix {voice_name}: {e}")
            return False

    def stop(self):
        """Arrête la lecture en cours en incrémentant la session et en abortant le flux."""
        with self.lock:
            self.is_playing = False
            self.current_session += 1
            if self.stream:
                try:
                    # abort() est plus radical que stop(), il coupe immédiatement
                    self.stream.abort()
                except Exception:
                    pass
                self.stream = None

    def _close_playback(self, stream, session_id: int) -> None:
        with self.lock:
            try:
                if session_id == self.current_session:
                    stream.stop()
            finally:
                if self.stream is stream:
                    self.stream = None
                stream.close()

    @staticmethod
    def _clean_for_speech(text: str) -> str:
        # Nettoyage des émojis du texte pour éviter qu'ils ne soient prononcés par le moteur de synthèse
        emoji_pattern = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27BF]|[\u200d\ufe0f\ufe0e]')
        cleaned_text = emoji_pattern.sub('', text)
        # Retrait des astérisques (utilisés pour le formatage markdown comme le gras ou l'italique)
        return re.sub(r'\s+', ' ', cleaned_text.replace('*', '')).strip()

    def speak(self, text, on_start=None, on_finish=None):
        """Lit un texte à voix haute en arrière-plan."""
        cleaned_text = self._clean_for_speech(text)
        if not self.voice or not cleaned_text:
            print("[TTS_MANAGER] Pas de voix chargée ou texte vide après nettoyage.")
            if on_finish: on_finish()
            return
        self.speak_stream((cleaned_text,), on_start=on_start, on_finish=on_finish)

    def synthesize_pcm(
        self, text: str, *, voice=None, length_scale: Optional[float] = None,
    ) -> Iterator[tuple["np.ndarray", int]]:
        """Produit les blocs PCM de Piper, avec un facteur de durée relatif à la voix."""
        voice = self.voice if voice is None else voice
        if not voice:
            raise RuntimeError("Aucune voix Piper n’est chargée.")
        cleaned_text = self._clean_for_speech(text)
        if cleaned_text:
            options = {}
            if length_scale is not None:
                from piper.config import SynthesisConfig

                options["syn_config"] = SynthesisConfig(length_scale=voice.config.length_scale * length_scale)
            for chunk in voice.synthesize(cleaned_text, **options):
                yield chunk.audio_int16_array, voice.config.sample_rate

    def speak_stream(
        self, texts: Iterable[str], on_start: Optional[Callable[[], None]] = None,
        on_finish: Optional[Callable[[], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
    ) -> threading.Thread:
        """Lit les phrases dans le même flux audio et renvoie le thread de lecture."""
        # Arrêter toute lecture en cours et démarrer une nouvelle session
        # On utilise un lock pour s'assurer que l'incrément de session et le flag sont atomiques
        with self.lock:
            voice = self.voice
            if not voice:
                raise RuntimeError("Aucune voix Piper n’est chargée.")
            self.stop()
            self.is_playing = True
            session_id = self.current_session

        def _speak_thread():
            stream = None
            try:
                # Ouvrir un seul flux, au moment où Piper livre le premier bloc audio.
                with ExitStack() as audio:
                    for text in texts:
                        if session_id != self.current_session:
                            return
                        # Piper génère l'audio par petits morceaux (streaming).
                        for samples, sample_rate in self.synthesize_pcm(text, voice=voice):
                            if stream is None:
                                with self.lock:
                                    if session_id != self.current_session:
                                        return
                                    stream = sd.OutputStream(
                                        samplerate=sample_rate, channels=1, dtype="int16",
                                    )
                                    audio.callback(self._close_playback, stream, session_id)
                                    stream.start()
                                    self.stream = stream
                                if on_start:
                                    on_start()

                            # Limiter les écritures à 100 ms pour faciliter l'interruption.
                            chunk_size = int(sample_rate * 0.1)
                            for i in range(0, len(samples), chunk_size):
                                if session_id != self.current_session:
                                    return
                                segment = samples[i:i + chunk_size]
                                if self.volume != 1.0:
                                    segment = (segment * self.volume).astype(np.int16)
                                stream.write(segment)
            except Exception as exc:
                # Un abort() volontaire peut interrompre une écriture en cours.
                if session_id == self.current_session:
                    print(f"[TTS_MANAGER] Erreur lecture TTS: {exc}")
                    if on_error:
                        on_error(exc)
            finally:
                with self.lock:
                    # Seule la session courante peut réinitialiser is_playing et notifier la fin.
                    is_current = session_id == self.current_session
                    if is_current:
                        self.is_playing = False
                if is_current and on_finish:
                    on_finish()

        playback = threading.Thread(target=_speak_thread, daemon=True)
        playback.start()
        return playback
