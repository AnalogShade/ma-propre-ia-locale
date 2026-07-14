import sys
import os

# 1. Démarrage automatique d'Ollama si configuré
import ollama_manager
ollama_manager.initialize_auto_start()

# 2. Vérification précoce des dépendances
try:
    import dependency_checker
    is_console = "--console" in sys.argv
    checker_results = dependency_checker.run_checker(is_console=is_console)
    if checker_results is None:
        print("[ANNA] Démarrage annulé en raison de dépendances manquantes.")
        sys.exit(1)
except Exception as e:
    print(f"[ANNA] Erreur lors de la vérification des dépendances : {e}")
    sys.exit(1)

# 2. Imports sécurisés après la vérification
from ai_engine import AIEngine
from memory_manager import MemoryManager
from config import SETTINGS_FILE, DEFAULT_MODEL_NAME
from settings_manager import SettingsManager
from gui import AnnaGUI


def main():
    if "--console" in sys.argv:
        from agent_controller import AgentController
        from console_interface import ConsoleInterface
        
        ctrl = AgentController()
        console = ConsoleInterface(ctrl, checker_results)
        console.run()
    else:
        # Initialisation standalone pour la GUI (comportement d'origine préservé à 100%)
        settings = SettingsManager(SETTINGS_FILE)
        saved_model = settings.get_setting("selected_model", DEFAULT_MODEL_NAME)
        
        engine = AIEngine()
        engine.model = saved_model
        
        memory = MemoryManager()
        AnnaGUI(engine, memory, checker_results).run()

if __name__ == "__main__":
    main()
