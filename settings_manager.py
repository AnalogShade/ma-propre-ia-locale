import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app_data import storage


@dataclass(frozen=True)
class ConversationPreferences:
    style: str = ""
    adaptive_pacing: bool = False
    web_access: bool = True


class SettingsManager:
    def __init__(self, file_path=None):
        """
        Initialise le gestionnaire de réglages avec le chemin du fichier JSON.
        Le fichier n'est PAS créé au démarrage. Il est lu s'il existe.
        """
        self._file_path = Path(file_path) if file_path is not None else None
        self.settings = {}
        with storage.lock:
            self.load_settings()

    @property
    def file_path(self):
        return self._file_path if self._file_path is not None else storage.settings_path()

    def load_settings(self):
        """
        Charge les réglages depuis le fichier JSON s'il existe.
        Gère gracieusement les fichiers absents ou corrompus.
        """
        try:
            with open(self.file_path, 'r', encoding='utf-8') as f:
                content = f.read().strip()
                if not content:
                    # Fichier vide
                    self.settings = {}
                    return
                
                self.settings = json.loads(content)
                if not isinstance(self.settings, dict):
                    print(f"[SETTINGS WARNING] Le fichier {self.file_path} ne contient pas un dictionnaire JSON valide. Réinitialisation.")
                    self.settings = {}
        except FileNotFoundError:
            self.settings = {}
        except json.JSONDecodeError as e:
            print(f"[SETTINGS WARNING] Le fichier {self.file_path} est corrompu (JSON invalide) : {e}. Réinitialisation en mémoire.")
            self.settings = {}
        except Exception as e:
            print(f"[SETTINGS WARNING] Erreur lors de la lecture de {self.file_path} : {e}. Utilisation des réglages en mémoire.")
            self.settings = {}

    def get_setting(self, key, default=None):
        """
        Récupère la valeur d'une préférence.
        Retourne la valeur par défaut si la clé n'existe pas.
        """
        return self.settings.get(key, default)

    def get_preferred_speech_language(self) -> str | None:
        """Donne la langue à privilégier quand la détection vocale hésite."""
        legacy = "fr" if self.get_setting("stt_prefer_quebec_french") is True else None
        saved = self.get_setting("stt_preferred_language", legacy)
        return (saved.strip().lower() or None) if isinstance(saved, str) else None

    def set_preferred_speech_language(self, language: str | None) -> None:
        """Enregistre un code de langue ou le mode automatique."""
        with storage.lock:
            self.settings["stt_preferred_language"] = language
            self.settings.pop("stt_prefer_quebec_french", None)
            self.save_settings()

    def get_conversation_preferences(self) -> ConversationPreferences:
        """Lit les préférences facultatives de dialogue et de lecture vocale."""
        saved = self.get_setting("conversation_preferences", {})
        if not isinstance(saved, dict):
            return ConversationPreferences()
        style = saved.get("style")
        return ConversationPreferences(
            style=style.strip() if isinstance(style, str) else "",
            adaptive_pacing=saved.get("adaptive_pacing") is True,
            web_access=saved.get("web_access", True) is True,
        )

    def set_conversation_preferences(self, preferences: ConversationPreferences) -> None:
        """Enregistre les préférences de dialogue, de rythme et d'accès au Web."""
        self.set_setting("conversation_preferences", {
            "style": preferences.style.strip(),
            "adaptive_pacing": preferences.adaptive_pacing,
            "web_access": preferences.web_access,
        })

    def set_setting(self, key, value):
        """
        Définit ou met à jour une préférence, et persiste immédiatement le fichier.
        Le fichier est créé à la première écriture.
        """
        with storage.lock:
            self.settings[key] = value
            self.save_settings()

    def save_settings(self):
        """
        Persiste les réglages en mémoire dans le dossier de données.
        Crée les répertoires parents s'ils n'existent pas.
        """
        with storage.lock:
            temporary = None
            try:
                path = self._file_path if self._file_path is not None else storage.settings_path(write=True)
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    json.dump(self.settings, stream, ensure_ascii=False, indent=4)
                    stream.flush()
                    os.fsync(stream.fileno())
                temporary.replace(path)
            except Exception as e:
                print(f"[SETTINGS ERROR] Échec de la sauvegarde des réglages : {e}")
            finally:
                if temporary is not None:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError as e:
                        print(f"[SETTINGS ERROR] Impossible de retirer le fichier temporaire : {e}")
