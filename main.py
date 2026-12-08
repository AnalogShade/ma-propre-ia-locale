import sys

from app_data import storage


def _run(is_console):
    if is_console and not storage.writable:
        print("[ANNA] Ouvrez Anna en mode graphique, puis choisissez « Déplacer mes données… » dans les réglages.")
        return 1

    import ollama_manager
    ollama_manager.initialize_auto_start()

    try:
        import dependency_checker
        checker_results = dependency_checker.run_checker(is_console=is_console)
        if checker_results is None:
            print("[ANNA] Démarrage annulé en raison de dépendances manquantes.")
            return 1
    except Exception as exc:
        print(f"[ANNA] Erreur lors de la vérification des dépendances : {exc}")
        return 1

    if is_console:
        from agent_controller import AgentController
        from console_interface import ConsoleInterface

        controller = AgentController()
        controller.conversation.resume_learning()
        try:
            ConsoleInterface(controller, checker_results).run()
        finally:
            controller.conversation.close()
    else:
        from gui import AnnaGUI

        AnnaGUI(checker_results=checker_results).run()
    return 0


def main():
    is_console = "--console" in sys.argv
    try:
        with storage.application_lock():
            storage.check_available()
            return _run(is_console)
    except OSError as exc:
        if is_console:
            print(f"[ANNA] {exc}")
        else:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            try:
                messagebox.showerror("Données d’Anna", str(exc), parent=root)
            finally:
                root.destroy()
        return 1


if __name__ == "__main__":
    sys.exit(main())
