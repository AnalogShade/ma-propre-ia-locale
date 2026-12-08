import tkinter as tk
from tkinter import messagebox
import threading
import sys
import os

class AudioPanelUI:
    def __init__(self, app):
        self.app = app

        # Alias pour accéder rapidement aux variables sans tout réécrire
    @property
    def ctrl(self): return getattr(self.app, 'ctrl', None)
    @property
    def root(self): return self.app.root
    @property
    def settings(self): return self.app.settings
    @property
    def chat_area(self): return self.app.chat_area
    @property
    def memory(self): return self.app.memory
    @property
    def engine(self): return self.app.engine
    @property
    def files(self): return self.app.files
    @property
    def stt_manager(self): return self.app.stt_manager
    @stt_manager.setter
    def stt_manager(self, v): self.app.stt_manager = v

    @property
    def tts_manager(self): return self.app.tts_manager
    @tts_manager.setter
    def tts_manager(self, v): self.app.tts_manager = v

    @property
    def mic_button(self): return self.app.mic_button

    @property
    def tts_button(self): return self.app.tts_button

    @property
    def volume_label(self): return self.app.volume_label

    @property
    def current_tts_tag(self): return self.app.current_tts_tag
    @current_tts_tag.setter
    def current_tts_tag(self, v): self.app.current_tts_tag = v

    @property
    def user_input(self): return self.app.user_input

    def append_chat(self, sender, text): self.app.append_chat(sender, text)
    def update_status(self, text, active=True): self.app.update_status(text, active)
    def handle_return(self, event=None): return self.app.handle_return(event)

    def _on_stt_ready(self):
        self.root.after(0, lambda: self.mic_button.config(text="🎙️", state="normal", fg="white"))

    def _on_stt_error(self, err_msg):
        self.root.after(0, lambda: self.mic_button.config(text="\u274c", state="disabled"))

    def toggle_recording(self):
        if not self.stt_manager:
            return
        if not self.stt_manager.is_recording:
            success, msg = self.stt_manager.start_recording(
                on_phrase_transcribed=self._on_phrase_transcribed,
                on_all_done=self._on_all_done
            )
            if success:
                self.mic_button.config(text="🔴", fg="red")
                self.update_status("🎙️ Enregistrement vocal... Cliquez à nouveau pour valider.", True)
            else:
                print(f"[GUI] Erreur STT: {msg}")
        else:
            self.mic_button.config(text="🔄", fg="yellow", state="disabled")
            self.update_status("🔄 Transcription en cours...", True)
            self.stt_manager.stop_recording()

    def _on_phrase_transcribed(self, text):
        def update_gui():
            if text:
                current_idx = self.user_input.index(tk.INSERT)
                if current_idx != "1.0":
                    char_before = self.user_input.get(f"{current_idx}-1c", current_idx)
                    if char_before not in (" ", "\n", "\t"):
                        self.user_input.insert(tk.INSERT, " ")
                self.user_input.insert(tk.INSERT, text)
                self.user_input.insert(tk.INSERT, " ")
                self.user_input.see(tk.INSERT)
        self.root.after(0, update_gui)

    def _on_all_done(self):
        def reset_gui():
            self.mic_button.config(text="🎙️", fg="white", state="normal")
            self.update_status("Prêt", False)
        self.root.after(0, reset_gui)

    def show_voice_menu(self):
        if not self.tts_manager or not self.tts_manager.has_deps:
            ans = messagebox.askyesno(
                "Dépendances manquantes",
                "Les dépendances nécessaires pour la synthèse vocale (sounddevice, numpy, piper-tts) ne sont pas installées.\n"
                "Voulez-vous les installer automatiquement maintenant ?",
                parent=self.root
            )
            if ans:
                self.install_tts_dependencies()
            return

        menu = tk.Menu(self.root, tearoff=0, bg="#333333", fg="white", activebackground="#03dac6", activeforeground="black")

        # Parcourir toutes les voix configurées dans PIPER_VOICES
        for voice_id, info in self.tts_manager.PIPER_VOICES.items():
            installed = voice_id in self.tts_manager.get_voices()

            # Formater le libellé de l'option de menu
            status = ""
            if not installed:
                status = f" [Non installé - {info['size']}]"

            # Coche de sélection
            mark = "✓ " if voice_id == self.tts_manager.current_voice_name else "  "
            label_text = f"{mark}{info['name']}{status}"

            # Clic sur l'élément du menu
            menu.add_command(label=label_text, command=lambda vid=voice_id: self.select_voice_from_menu(vid))

        menu.add_separator()
        menu.add_command(label="Arrêter la lecture", command=self.tts_manager.stop)

        x = self.root.winfo_pointerx()
        y = self.root.winfo_pointery()
        menu.tk_popup(x, y)

    def select_voice_from_menu(self, voice_id):
        """Gère la sélection d'une voix depuis le menu de l'avatar."""
        if not self.tts_manager:
            return
        installed = voice_id in self.tts_manager.get_voices()
        info = self.tts_manager.PIPER_VOICES.get(voice_id)
        if not info:
            return

        if not installed:
            msg = (
                f"📥 Téléchargement de modèle de voix requis\n\n"
                f"La voix \"{info['name']}\" n'est pas encore installée localement.\n\n"
                f"Caractéristiques de la voix :\n"
                f"  • Sexe : {info['gender']}\n"
                f"  • Réalisme : {info['realism']}\n"
                f"  • Taille : {info['size']}\n"
                f"  • Description : {info['description']}\n\n"
                f"Voulez-vous la télécharger et l'installer automatiquement ?"
            )
            ans = messagebox.askyesno("Télécharger la voix ?", msg, parent=self.root)
            if ans:
                progress_win = tk.Toplevel(self.root)
                progress_win.title("Téléchargement de voix")
                progress_win.geometry("320x130")
                progress_win.configure(bg="#1e1e1e")
                progress_win.transient(self.root)
                progress_win.grab_set()
                progress_win.geometry(f"+{self.root.winfo_x() + 150}+{self.root.winfo_y() + 150}")
                progress_win.protocol("WM_DELETE_WINDOW", lambda: None)

                title_lbl = tk.Label(progress_win, text="📥 Téléchargement de la voix...", bg="#1e1e1e", fg="white", font=("Arial", 10, "bold"))
                title_lbl.pack(pady=(25, 10))

                sub_lbl = tk.Label(progress_win, text="Veuillez patienter...", bg="#1e1e1e", fg="#888888", font=("Arial", 8, "italic"))
                sub_lbl.pack(pady=(0, 10))

                def on_progress(text):
                    progress_win.after(0, lambda: sub_lbl.config(text=text))

                def complete():
                    def success():
                        progress_win.destroy()
                        self.ctrl.settings.set_setting("selected_tts_voice", voice_id)
                        messagebox.showinfo("Succès", f"La voix '{info['name']}' a été installée et activée !", parent=self.root)
                    progress_win.after(0, success)

                def error(err_msg):
                    def fail():
                        progress_win.destroy()
                        messagebox.showerror("Erreur", f"Échec du téléchargement :\n{err_msg}", parent=self.root)
                    progress_win.after(0, fail)

                self.tts_manager.download_voice(
                    voice_id,
                    on_progress=on_progress,
                    on_complete=complete,
                    on_error=error
                )
        else:
            loaded = self.tts_manager.load_voice(voice_id)
            if loaded:
                self.ctrl.settings.set_setting("selected_tts_voice", voice_id)
                messagebox.showinfo("Voix activée", f"La voix '{info['name']}' est maintenant active.", parent=self.root)
            else:
                messagebox.showerror("Erreur", f"Impossible de charger la voix '{info['name']}'.", parent=self.root)

    def select_voice_from_settings(self, voice_id, parent_dialog, var):
        """Gère la sélection d'une voix depuis le panneau de configuration."""
        if not self.tts_manager:
            return
        installed = voice_id in self.tts_manager.get_voices()
        info = self.tts_manager.PIPER_VOICES.get(voice_id)
        if not info:
            return

        if not installed:
            msg = (
                f"📥 Téléchargement de modèle de voix requis\n\n"
                f"La voix \"{info['name']}\" n'est pas encore installée localement.\n\n"
                f"Caractéristiques de la voix :\n"
                f"  • Sexe : {info['gender']}\n"
                f"  • Réalisme : {info['realism']}\n"
                f"  • Taille : {info['size']}\n"
                f"  • Description : {info['description']}\n\n"
                f"Voulez-vous la télécharger et l'installer automatiquement ?"
            )
            ans = messagebox.askyesno("Télécharger la voix ?", msg, parent=parent_dialog)
            if ans:
                progress_win = tk.Toplevel(parent_dialog)
                progress_win.title("Téléchargement de voix")
                progress_win.geometry("320x130")
                progress_win.configure(bg="#1e1e1e")
                progress_win.transient(parent_dialog)
                progress_win.grab_set()
                progress_win.geometry(f"+{parent_dialog.winfo_x() + 65}+{parent_dialog.winfo_y() + 120}")
                progress_win.protocol("WM_DELETE_WINDOW", lambda: None)

                title_lbl = tk.Label(progress_win, text="📥 Téléchargement de la voix...", bg="#1e1e1e", fg="white", font=("Arial", 10, "bold"))
                title_lbl.pack(pady=(25, 10))

                sub_lbl = tk.Label(progress_win, text="Veuillez patienter...", bg="#1e1e1e", fg="#888888", font=("Arial", 8, "italic"))
                sub_lbl.pack(pady=(0, 10))

                def on_progress(text):
                    progress_win.after(0, lambda: sub_lbl.config(text=text))

                def complete():
                    def success():
                        progress_win.destroy()
                        messagebox.showinfo("Succès", f"La voix '{info['name']}' a été installée avec succès !", parent=parent_dialog)
                    progress_win.after(0, success)

                def error(err_msg):
                    def fail():
                        progress_win.destroy()
                        messagebox.showerror("Erreur", f"Échec du téléchargement :\n{err_msg}", parent=parent_dialog)
                        prev_voice = self.ctrl.settings.get_setting("selected_tts_voice", "fr_FR-upmc-medium")
                        var.set(prev_voice)
                    progress_win.after(0, fail)

                self.tts_manager.download_voice(
                    voice_id,
                    on_progress=on_progress,
                    on_complete=complete,
                    on_error=error
                )
            else:
                prev_voice = self.ctrl.settings.get_setting("selected_tts_voice", "fr_FR-upmc-medium")
                var.set(prev_voice)

    def install_tts_dependencies(self):
        """Affiche une boîte de dialogue modale et lance l'installation des dépendances TTS."""
        import subprocess
        import sys
        progress_win = tk.Toplevel(self.root)
        progress_win.title("Installation des dépendances TTS")
        progress_win.geometry("450x300")
        progress_win.configure(bg="#1e1e1e")
        progress_win.transient(self.root)
        progress_win.grab_set()
        progress_win.geometry(f"+{self.root.winfo_x() + 100}+{self.root.winfo_y() + 100}")

        tk.Label(
            progress_win,
            text="📥 Installation des dépendances de synthèse vocale...",
            bg="#1e1e1e",
            fg="#bb86fc",
            font=("Arial", 11, "bold")
        ).pack(pady=(15, 5))

        tk.Label(
            progress_win,
            text="Installation de sounddevice, numpy et piper-tts via pip.\nCela peut prendre une minute...",
            bg="#1e1e1e",
            fg="#e0e0e0",
            justify="center"
        ).pack(pady=(0, 10))

        log_text = tk.Text(
            progress_win,
            font=("Consolas", 8),
            bg="#121212",
            fg="#88ff88",
            height=10,
            relief="flat"
        )
        log_text.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        log_text.config(state="disabled")

        def write_log(msg):
            log_text.config(state="normal")
            log_text.insert(tk.END, msg)
            log_text.see(tk.END)
            log_text.config(state="disabled")

        def run_install():
            try:
                progress_win.after(0, lambda: write_log("Exécution de : pip install sounddevice numpy piper-tts\n"))
                process = subprocess.Popen(
                    [sys.executable, "-m", "pip", "install", "sounddevice", "numpy", "piper-tts"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                )

                for line in process.stdout:
                    progress_win.after(0, lambda l=line: write_log(l))

                process.wait()

                if process.returncode == 0:
                    def success():
                        progress_win.destroy()
                        try:
                            from tts_manager import TTSManager
                            self.tts_manager = TTSManager()
                            if self.tts_manager.has_deps:
                                self.tts_button.config(text="🔊 Voix", fg="white", state="normal")
                                messagebox.showinfo("Succès", "Dépendances de synthèse vocale installées avec succès !", parent=self.root)
                                self.show_voice_menu()
                            else:
                                messagebox.showerror("Erreur", "L'installation a réussi, mais les modules ne peuvent toujours pas être chargés.", parent=self.root)
                        except Exception as e:
                            messagebox.showerror("Erreur", f"Erreur lors de l'initialisation de TTSManager : {e}", parent=self.root)
                    progress_win.after(0, success)
                else:
                    def fail():
                        messagebox.showerror("Erreur", f"L'installation a échoué avec le code de retour {process.returncode}.", parent=progress_win)
                    progress_win.after(0, fail)
            except Exception as e:
                progress_win.after(0, lambda err=str(e): messagebox.showerror("Erreur", f"Une exception s'est produite :\n{err}", parent=progress_win))

        threading.Thread(target=run_install, daemon=True).start()

    def _on_tts_download_progress(self, msg):
        self.root.after(0, lambda: self.tts_button.config(text=msg))
        if msg == "Voix pr\u00eate.":
            self.root.after(2000, lambda: self.tts_button.config(text="🔊 Voix"))

    def update_volume(self, val):
        """Met à jour le volume dans le TTSManager et actualise le label."""
        volume_pct = int(val)
        volume_float = volume_pct / 100.0
        if self.tts_manager:
            self.tts_manager.volume = volume_float

        # Mettre à jour dynamiquement l'icône et le texte
        if volume_pct == 0:
            self.volume_label.config(text="🔇 Volume : Muet")
        elif volume_pct < 30:
            self.volume_label.config(text=f"🔈 Volume : {volume_pct}%")
        elif volume_pct < 70:
            self.volume_label.config(text=f"🔉 Volume : {volume_pct}%")
        else:
            self.volume_label.config(text=f"🔊 Volume : {volume_pct}%")

    def play_tts(self, message, tag_id):
        if not self.tts_manager or not self.tts_manager.has_deps or not self.tts_manager.voice:
            return
        # Si on clique sur le même message qui est déjà en cours de lecture : on arrête tout
        if self.tts_manager.is_playing and self.current_tts_tag == tag_id:
            self.tts_manager.stop()
            self.current_tts_tag = None
            return

        # On définit le tag immédiatement pour éviter les conditions de course lors de clics rapides
        self.current_tts_tag = tag_id

        def on_start():
            self.root.after(0, lambda: self.tts_button.config(text="🔊 Lecture...", fg="#03dac6"))

        def on_finish():
            self.current_tts_tag = None
            self.root.after(0, lambda: self.tts_button.config(text="🔊 Voix", fg="white"))

        self.tts_manager.speak(message, on_start=on_start, on_finish=on_finish)
