import sys

from app_data import storage


def _show_data_dialog(action, title, text):
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    try:
        return getattr(messagebox, action)(title, text, parent=root)
    finally:
        root.destroy()


def _confirm_memory_import(source, is_console):
    text = (
        f"Anna a trouvé ses données dans ce dossier.\n{source}\n\n"
        "Migrer leur mémoire vers le nouveau format maintenant ? "
        "Une copie des fichiers d’origine sera conservée."
    )
    if is_console:
        print(text)
        try:
            return input("Migrer les données [o/N] ").strip().casefold() in {"o", "oui"}
        except (EOFError, KeyboardInterrupt):
            return False

    return _show_data_dialog("askyesno", "Migrer les données d’Anna", text)


def _show_memory_import_success(is_console):
    text = (
        "La migration est terminée. Anna utilise maintenant la base mémoire SQLite locale.\n\n"
        "Les données d’origine sont conservées."
    )
    if is_console:
        print(f"[ANNA] {text}")
    else:
        _show_data_dialog("showinfo", "Migration terminée", text)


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
            from memory_migration import prepare_memory

            migration_confirmed = False

            def confirm_import(source):
                nonlocal migration_confirmed
                migration_confirmed = _confirm_memory_import(source, is_console)
                return migration_confirmed

            if not prepare_memory(storage, confirm_import):
                return 0
            if migration_confirmed:
                _show_memory_import_success(is_console)
            try:
                return _run(is_console)
            finally:
                storage.save_memory_snapshot()
    except OSError as exc:
        if is_console:
            print(f"[ANNA] {exc}")
        else:
            _show_data_dialog("showerror", "Données d’Anna", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
