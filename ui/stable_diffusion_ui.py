import tkinter as tk
from tkinter import messagebox, filedialog
import threading
import os
import subprocess
import sys
from PIL import Image, ImageTk

class StableDiffusionPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.app = app

        self.build_ui()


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
    def ctrl(self): return self.app.ctrl
    def build_ui(self):
        # En-tête avec titre et bouton rouage Setup
        self.sd_header = tk.Frame(self, bg="#1e1e1e")
        self.sd_header.pack(fill="x", padx=15, pady=(10, 5))

        self.sd_label = tk.Label(self.sd_header, text="🎨 Stable Diffusion :", bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 10, "bold"))
        self.sd_label.pack(side="left")

        self.sd_setup_button = tk.Button(
            self.sd_header,
            text="⚙️",
            command=self.show_sd_settings_dialog,
            bg="#333333",
            fg="white",
            activebackground="#444444",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=5
        )
        self.sd_setup_button.pack(side="right")

        # Menu déroulant pour le checkpoint
        self.sd_checkpoint_var = tk.StringVar(self.root)
        self.sd_checkpoint_var.set("Chargement...")

        self.sd_checkpoint_dropdown = tk.OptionMenu(self, self.sd_checkpoint_var, "Chargement...")
        self.sd_checkpoint_dropdown.config(
            bg="#333333",
            fg="white",
            activebackground="#444444",
            activeforeground="white",
            relief="flat",
            highlightthickness=0
        )
        self.sd_checkpoint_dropdown["menu"].config(
            bg="#333333",
            fg="white",
            activebackground="#bb86fc",
            activeforeground="black",
            relief="flat"
        )
        self.sd_checkpoint_dropdown.pack(fill="x", padx=15, pady=(0, 10))

        # Bouton principal "Générer une Image"
        self.sd_generate_button = tk.Button(
            self,
            text="🖼️ Générer une Image",
            command=self.toggle_image_generation_mode,
            bg="#333333",
            fg="white",
            activebackground="#444444",
            activeforeground="white",
            relief="flat",
            font=("Arial", 10, "bold")
        )
        self.sd_generate_button.pack(fill="x", padx=15, pady=(0, 15))

    def set_disabled(self):
        self.sd_generate_button.config(text="🖼️ (SD Off)", state="disabled", bg="#222222", fg="#666666")

    # Delegate some GUI tasks to the main app if needed
    def append_chat(self, sender, text):
        self.app.append_chat(sender, text)

    def set_input_state(self, state):
        self.app.set_input_state(state)

    def update_status(self, text, active=True):
        self.app.update_status(text, active)

    def _detect_sd_checkpoints_thread(self):
        """Détecte de manière asynchrone les checkpoints Stable Diffusion (locaux ou en ligne)."""
        checkpoints = []
        try:
            # 1. On tente d'interroger le service en ligne si disponible
            if self.ctrl.image_manager.service.is_api_available():
                checkpoints = self.ctrl.image_manager.service.get_online_checkpoints()
        except Exception as e:
            print(f"[GUI WARNING] Échec de l'accès à l'API SD en arrière-plan : {e}")

        # 2. Si aucun checkpoint trouvé via l'API, on scanne le dossier local via ImageSettingsManager
        if not checkpoints:
            try:
                checkpoints = self.ctrl.image_manager.settings.scan_checkpoints()
            except Exception as e:
                print(f"[GUI WARNING] Échec du scan local de checkpoints : {e}")

        self.root.after(0, lambda: self._update_sd_checkpoint_dropdown(checkpoints))

    def _update_sd_checkpoint_dropdown(self, checkpoints):
        """Met à jour le widget OptionMenu avec la liste des checkpoints trouvés."""
        menu = self.sd_checkpoint_dropdown["menu"]
        menu.delete(0, "end")

        if not checkpoints:
            self.sd_checkpoint_var.set("Aucun checkpoint")
            menu.add_command(label="Aucun checkpoint", state="disabled")
            return

        for cp in checkpoints:
            menu.add_command(label=cp, command=lambda c=cp: self.on_sd_checkpoint_selected(c))

        # Sélection par défaut : dernière sélectionnée ou première disponible
        saved_cp = self.ctrl.image_manager.settings.selected_checkpoint
        if saved_cp and saved_cp in checkpoints:
            self.sd_checkpoint_var.set(saved_cp)
        else:
            first_cp = checkpoints[0]
            self.sd_checkpoint_var.set(first_cp)
            self.ctrl.image_manager.settings.set_selected_checkpoint(first_cp)

    def on_sd_checkpoint_selected(self, checkpoint_name):
        """Callback appelé lors de la sélection d'un checkpoint Stable Diffusion."""
        self.sd_checkpoint_var.set(checkpoint_name)
        self.ctrl.image_manager.settings.set_selected_checkpoint(checkpoint_name)
        print(f"[IMAGE SETTINGS] Checkpoint SD configuré à chaud : {checkpoint_name}")

    def show_sd_settings_dialog(self):
        """Affiche une boîte de dialogue Tkinter (Toplevel) pour configurer les dossiers Stable Diffusion."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Configuration Stable Diffusion")
        dialog.geometry("520x620")
        dialog.configure(bg="#1e1e1e")
        dialog.transient(self.root)
        dialog.grab_set()

        # Rendre le dialogue centré par rapport à la fenêtre parente
        dialog.geometry(f"+{self.root.winfo_x() + 50}+{self.root.winfo_y() + 30}")

        # Fonction locale de navigation de dossier
        def browse_directory(entry_widget, title):
            directory = filedialog.askdirectory(parent=dialog, title=title)
            if directory:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, os.path.normpath(directory))

        # Titre
        tk.Label(dialog, text="⚙️ CONFIGURATION STABLE DIFFUSION", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 11, "bold")).pack(pady=(12, 10))

        # URL API
        tk.Label(dialog, text="URL API de Stable Diffusion (ex: http://127.0.0.1:7860) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        api_entry = tk.Entry(dialog, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        api_entry.pack(fill="x", padx=20, pady=(2, 8))
        api_entry.insert(0, self.ctrl.image_manager.settings.api_url)

        # Dossier Installation
        tk.Label(dialog, text="Dossier d'installation Stable Diffusion (webui.bat) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        install_frame = tk.Frame(dialog, bg="#1e1e1e")
        install_frame.pack(fill="x", padx=20, pady=(2, 8))
        install_entry = tk.Entry(install_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        install_entry.pack(side="left", fill="x", expand=True)
        install_btn = tk.Button(install_frame, text="📁", command=lambda: browse_directory(install_entry, "Sélectionner le dossier d'installation"), bg="#3c3c3c", fg="white", activebackground="#555555", relief="flat", padx=8)
        install_btn.pack(side="right", padx=(5, 0))
        install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)

        # Dossier Checkpoints
        tk.Label(dialog, text="Dossier des checkpoints Stable Diffusion (optionnel) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        checkpoints_frame = tk.Frame(dialog, bg="#1e1e1e")
        checkpoints_frame.pack(fill="x", padx=20, pady=(2, 8))
        checkpoints_entry = tk.Entry(checkpoints_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        checkpoints_entry.pack(side="left", fill="x", expand=True)
        checkpoints_btn = tk.Button(checkpoints_frame, text="📁", command=lambda: browse_directory(checkpoints_entry, "Sélectionner le dossier des checkpoints"), bg="#3c3c3c", fg="white", activebackground="#555555", relief="flat", padx=8)
        checkpoints_btn.pack(side="right", padx=(5, 0))
        checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)

        tk.Label(
            dialog, text=f"Images générées\n{self.ctrl.image_manager.settings.output_dir}",
            bg="#1e1e1e", fg="#e0e0e0", anchor="w", justify="left", wraplength=430,
        ).pack(fill="x", padx=20, pady=(0, 8))

        # Cadre Démarrage Automatique (Headless)
        auto_frame = tk.LabelFrame(dialog, text="⚡ Démarrage Automatique (Headless - Sans GUI)", bg="#1e1e1e", fg="#03dac6", font=("Arial", 9, "bold"), padx=10, pady=8)
        auto_frame.pack(fill="x", padx=20, pady=(5, 10))

        auto_start_var = tk.BooleanVar(value=self.ctrl.image_manager.settings.auto_start)
        chk_auto = tk.Checkbutton(
            auto_frame,
            text="Activer le démarrage automatique silencieux de Stable Diffusion",
            variable=auto_start_var,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#2a2a2a",
            activebackground="#1e1e1e",
            activeforeground="#03dac6"
        )
        chk_auto.pack(anchor="w", pady=(0, 5))

        launch_mode_var = tk.StringVar(value=self.ctrl.image_manager.settings.launch_mode)
        rb_demand = tk.Radiobutton(
            auto_frame,
            text="À la demande (On-Demand) [Recommandé pour préserver la VRAM]",
            variable=launch_mode_var,
            value="on_demand",
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#2a2a2a",
            activebackground="#1e1e1e",
            activeforeground="#03dac6"
        )
        rb_demand.pack(anchor="w")

        rb_startup = tk.Radiobutton(
            auto_frame,
            text="Au démarrage d'Anna (Prêt immédiatement)",
            variable=launch_mode_var,
            value="on_startup",
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#2a2a2a",
            activebackground="#1e1e1e",
            activeforeground="#03dac6"
        )
        rb_startup.pack(anchor="w")

        tk.Label(auto_frame, text="Arguments additionnels (ex: --medvram --xformers) :", bg="#1e1e1e", fg="#a0a0a0", font=("Arial", 8), anchor="w").pack(fill="x", pady=(5, 0))
        extra_args_entry = tk.Entry(auto_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=3)
        extra_args_entry.pack(fill="x", pady=(2, 0))
        extra_args_entry.insert(0, self.ctrl.image_manager.settings.extra_args)

        # Boutons Sauvegarder et Fermer
        btn_frame = tk.Frame(dialog, bg="#1e1e1e")
        btn_frame.pack(fill="x", padx=20, pady=(10, 10))

        def save():
            self.ctrl.image_manager.settings.set_api_url(api_entry.get())
            self.ctrl.image_manager.settings.set_install_dir(install_entry.get())
            self.ctrl.image_manager.settings.set_checkpoints_dir(checkpoints_entry.get())
            self.ctrl.image_manager.settings.set_auto_start(auto_start_var.get())
            self.ctrl.image_manager.settings.set_launch_mode(launch_mode_var.get())
            self.ctrl.image_manager.settings.set_extra_args(extra_args_entry.get())

            # Recalculer l'affichage dans le formulaire
            install_entry.delete(0, tk.END)
            install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)
            checkpoints_entry.delete(0, tk.END)
            checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)

            # Relancer le scan des checkpoints dans un thread
            threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()

            messagebox.showinfo("Succès", "Configuration sauvegardée avec succès !", parent=dialog)
            dialog.destroy()

        save_btn = tk.Button(btn_frame, text="✓ Enregistrer", command=save, bg="#03dac6", fg="black", activebackground="#018786", relief="flat", padx=15, pady=5)
        save_btn.pack(side="left")

        cancel_btn = tk.Button(btn_frame, text="Annuler", command=dialog.destroy, bg="#444444", fg="white", activebackground="#666666", relief="flat", padx=15, pady=5)
        cancel_btn.pack(side="right")

    def toggle_image_generation_mode(self):
        """Bascule le mode de génération d'image de façon conversationnelle (LLM-First)."""
        if self.ctrl.image_manager.is_active():
            # 1. Annuler la session dans le contrôleur principal (MVC)
            self.ctrl.image_manager.cancel_session()

            # 2. Restaurer l'apparence d'origine du bouton et notifier dans le chat
            self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white", state="normal")
            self.append_chat("Système", "[🎨 MODE IMAGE DÉSACTIVÉ] Retour au mode discussion standard.")
        else:
            # 1. Vérifier si Stable Diffusion est déjà en ligne
            if self.ctrl.image_manager.service.is_api_available():
                self.ctrl.start_image_session()
                self.sd_generate_button.config(text="🎨 Mode Image Actif", bg="#bb86fc", fg="black", state="normal")
                self.append_chat("Système", "[🎨 MODE IMAGE ACTIVÉ] Décrivez l'image que vous souhaitez générer ci-dessous. (ex: 'Un petit chat astronaute'). Réappuyez sur ce bouton pour désactiver le mode.")
            else:
                # 2. Stable Diffusion est hors-ligne : vérification de l'auto-démarrage
                settings = self.ctrl.image_manager.settings
                if settings.auto_start:
                    self.sd_generate_button.config(text="⏳ Démarrage SD...", bg="#ffb74d", fg="black", state="disabled")
                    self.append_chat("Système", "[🎨 DÉMARRAGE AUTOMATIQUE] Stable Diffusion démarre en arrière-plan (mode headless)... Veuillez patienter.")

                    def start_sd_background():
                        import sd_manager
                        proc = sd_manager.start_sd_if_needed(
                            install_dir=settings.install_dir,
                            extra_args=settings.extra_args,
                            timeout_seconds=90
                        )
                        if self.ctrl.image_manager.service.is_api_available():
                            def on_ready():
                                threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()
                                self.ctrl.start_image_session()
                                self.sd_generate_button.config(text="🎨 Mode Image Actif", bg="#bb86fc", fg="black", state="normal")
                                self.append_chat("Système", "[🎨 MODE IMAGE ACTIVÉ] Stable Diffusion est prêt ! Décrivez votre image ci-dessous.")
                            self.root.after(0, on_ready)
                        else:
                            def on_fail():
                                self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white", state="normal")
                                self.show_error_block("DÉMARRAGE ÉCHOUÉ", "Impossible de démarrer automatiquement Stable Diffusion. Vérifiez que le dossier d'installation est correctement configuré dans les réglages ⚙️.")
                            self.root.after(0, on_fail)

                    threading.Thread(target=start_sd_background, daemon=True).start()
                else:
                    self.append_chat("Système", "⚠️ Stable Diffusion n'est pas actif et le démarrage automatique est désactivé. Configurez-le via l'icône ⚙️.")
                    self.show_sd_settings_dialog()

    def show_image_proposal_block(self, proposal, system_message):
        """Affiche une carte de pré-génération stylisée avec tous les paramètres SD, directement dans le chat."""
        self.chat_area.config(state='normal')

        # Cadre principal avec bordure violette
        card_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#bb86fc", highlightthickness=1, bd=0, padx=15, pady=12)

        # En-tête
        title = tk.Label(card_frame, text="🎨 PROPOSITION DE PARAMÈTRES IMAGE", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 8))

        # Détails des paramètres
        details = [
            ("Description :", proposal.get("description_originale", "")),
            ("Style détecté :", proposal.get("style", "Non spécifié")),
            ("Prompt positif :", proposal.get("prompt", "")),
            ("Prompt négatif :", proposal.get("negative_prompt", "")),
            ("Dimensions :", f"{proposal.get('width', 512)} x {proposal.get('height', 512)}"),
            ("Steps :", str(proposal.get("steps", 25))),
            ("CFG Scale :", str(proposal.get("cfg_scale", 7.5))),
            ("Sampler :", proposal.get("sampler", "Euler a")),
            ("Checkpoint :", proposal.get("checkpoint", "Par défaut")),
            ("Seed :", str(proposal.get("seed", -1)))
        ]

        for label, val in details:
            row = tk.Frame(card_frame, bg="#1e1e1e")
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg="#1e1e1e", fg="#03dac6", font=("Arial", 9, "bold"), anchor="w", width=16)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)

        # Message d'instruction
        msg_lbl = tk.Label(card_frame, text=f"\n💬 {system_message}", bg="#1e1e1e", fg="#a0a0a0", font=("Arial", 9, "italic"), justify="left", wraplength=450)
        msg_lbl.pack(fill="x", pady=(5, 0))

        # Insertion dans le chat
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.window_create(tk.END, window=card_frame)
        self.chat_area.insert(tk.END, "\n")

        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def show_real_image_block(self, result_content):
        """Affiche une carte graphique de génération réelle contenant l'image PNG et ses métadonnées."""
        self.chat_area.config(state='normal')

        # 1. Chargement et redimensionnement fluide de l'image via PIL
        image_path = result_content.get("image_path")
        photo = None
        if image_path and os.path.exists(image_path):
            try:
                img = Image.open(image_path)
                img.thumbnail((350, 350), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(img)
            except Exception as e:
                print(f"[GUI ERROR] Erreur lors du rendu de l'image physique : {e}")

        # 2. Création de la carte stylisée (bordure violette pour la génération réelle)
        card_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#bb86fc", highlightthickness=1, bd=0, padx=15, pady=12)

        # En-tête de la carte
        title = tk.Label(card_frame, text="✨ GÉNÉRATION D'IMAGE RÉELLE TERMINÉE ✨", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 8))

        # 3. Widget d'affichage de l'image (avec sauvegarde de la référence Tkinter)
        if photo:
            img_label = tk.Label(card_frame, image=photo, bg="#1e1e1e", cursor="hand2")
            img_label.pack(pady=10)
            img_label.bind("<Button-1>", lambda event, path=image_path: self.open_image_directory(path))
            card_frame.photo = photo  # Prévention stricte du garbage collection
        else:
            err_label = tk.Label(card_frame, text="⚠️ Impossible d'afficher l'image physique.", bg="#1e1e1e", fg="#cf6679", font=("Arial", 10, "italic"))
            err_label.pack(pady=10)

        # 4. Panneau des métadonnées de génération (Seed, Checkpoint, Sampler, etc.)
        details_frame = tk.Frame(card_frame, bg="#1e1e1e")
        details_frame.pack(fill="x", pady=(5, 0))

        params = result_content.get("params", {})
        details = [
            ("Prompt Final :", params.get("prompt", "")),
            ("Checkpoint :", params.get("checkpoint", "") or "Par défaut"),
            ("Seed finale :", str(params.get("seed", ""))),
            ("Sampler :", params.get("sampler", "Euler a")),
            ("Steps / CFG :", f"{params.get('steps', 25)} steps / {params.get('cfg_scale', 7.5)} CFG")
        ]

        for label, val in details:
            row = tk.Frame(details_frame, bg="#1e1e1e")
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg="#1e1e1e", fg="#03dac6", font=("Arial", 9, "bold"), anchor="w", width=15)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)

        # 5. Insertion en tant que fenêtre en ligne dans la chat_area
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.window_create(tk.END, window=card_frame)
        self.chat_area.insert(tk.END, "\n")

        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def open_image_directory(self, image_path):
        """Ouvre l'explorateur de fichiers sur le dossier contenant l'image et la sélectionne."""
        import os
        import subprocess
        if not image_path or not os.path.exists(image_path):
            return
        try:
            if os.name == 'nt':
                # Recommandation utilisateur : utilisation de Popen avec liste d'arguments
                subprocess.Popen(["explorer", "/select,", os.path.normpath(image_path)])
            else:
                # Fallback multi-plateforme
                parent_dir = os.path.dirname(image_path)
                import sys
                if sys.platform == 'darwin':
                    subprocess.Popen(['open', parent_dir])
                else:
                    subprocess.Popen(['xdg-open', parent_dir])
        except Exception as e:
            print(f"[GUI ERROR] Impossible d'ouvrir le dossier de l'image : {e}")

    def show_progress_block(self):
        """Crée et insère un bloc de progression temporaire et stylisé dans le fil de discussion."""
        self.chat_area.config(state='normal')

        # Conteneur principal (Cadre avec bordure cyan)
        self.progress_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#03dac6", highlightthickness=1, bd=0, padx=15, pady=10)

        # Label de statut/progression
        self.progress_label = tk.Label(
            self.progress_frame,
            text="🎨 Connexion à Stable Diffusion en cours...",
            bg="#1e1e1e",
            fg="#03dac6",
            font=("Arial", 10, "bold")
        )
        self.progress_label.pack(side="left")

        # Insertion en tant que fenêtre en ligne dans la chat_area
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.window_create(tk.END, window=self.progress_frame)
        self.chat_area.insert(tk.END, "\n")

        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def update_progress_block(self, text):
        """Met à jour le texte du bloc de progression de manière thread-safe."""
        if hasattr(self, 'progress_label') and self.progress_label:
            self.root.after(0, lambda: self.progress_label.config(text=text))

    def remove_progress_block(self):
        """Supprime proprement le bloc de progression de l'interface de manière thread-safe."""
        def safe_destroy():
            if hasattr(self, 'progress_frame') and self.progress_frame:
                try:
                    self.progress_frame.destroy()
                except Exception:
                    pass
                self.progress_frame = None
                self.progress_label = None
        self.root.after(0, safe_destroy)

    def _poll_sd_progress_thread(self):
        """Thread compagnon de polling de progression Stable Diffusion en arrière-plan."""
        import time
        print("[SD POLLING] Thread de progression démarré.")
        dots = ""
        while hasattr(self, 'sd_generating') and self.sd_generating:
            try:
                # Cycle des trois petits points : "." -> ".." -> "..." -> "."
                dots = "." * ((len(dots) % 3) + 1)

                progress_data = self.ctrl.image_manager.service.get_generation_progress()
                progress = progress_data.get("progress", 0.0)
                eta = progress_data.get("eta", 0.0)

                # Mise à jour graphique in-place avec animation des points
                status_text = f"🎨 Génération en cours : {progress}% (Reste env. {eta}s) {dots}"
                self.update_progress_block(status_text)

                # Affichage des logs en console pour la validation
                print(f"[SD POLLING] Progress: {progress}% - ETA: {eta}s {dots}")
            except Exception as e:
                print(f"[SD POLLING WARNING] Échec de la récupération : {e}")
            time.sleep(1.0)
        print("[SD POLLING] Thread de progression arrêté.")

    def show_error_block(self, title, message):
        """Affiche un encadré rouge esthétique pour les erreurs critiques dans le chat d'Anna."""
        self.chat_area.config(state='normal')

        # Cadre d'erreur rouge profond Material
        card_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#cf6679", highlightthickness=1, bd=0, padx=15, pady=12)

        # En-tête de l'erreur
        header = tk.Label(card_frame, text=f"❌ {title}", bg="#1e1e1e", fg="#cf6679", font=("Arial", 10, "bold"), anchor="w")
        header.pack(fill="x", pady=(0, 5))

        # Message explicatif de l'erreur
        msg_lbl = tk.Label(card_frame, text=message, bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 9), anchor="w", justify="left", wraplength=450)
        msg_lbl.pack(fill="x")

        # Insertion en ligne
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.window_create(tk.END, window=card_frame)
        self.chat_area.insert(tk.END, "\n")

        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def show_image_simulation_block(self, result_content):
        """Affiche une carte de simulation finale de génération d'image, avec un placeholder graphique et canvas."""
        self.chat_area.config(state='normal')

        # Cadre principal avec bordure cyan
        card_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#03dac6", highlightthickness=1, bd=0, padx=15, pady=12)

        # En-tête
        title = tk.Label(card_frame, text="✨ SIMULATION DE GÉNÉRATION D'IMAGE TERMINÉE ✨", bg="#1e1e1e", fg="#03dac6", font=("Arial", 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 8))

        # Canvas simulant l'affichage de l'image
        canvas_width = 300
        canvas_height = 180
        canvas = tk.Canvas(card_frame, width=canvas_width, height=canvas_height, bg="#2d2d2d", highlightthickness=1, highlightbackground="#333333")
        canvas.pack(pady=10)

        # On dessine un motif stylisé sur le canvas pour simuler le rendu d'une image
        canvas.create_rectangle(10, 10, canvas_width-10, canvas_height-10, outline="#bb86fc", width=1, dash=(5, 3))
        canvas.create_text(canvas_width/2, canvas_height/2 - 15, text="[ IMAGE SIMULÉE ]", fill="#03dac6", font=("Arial", 10, "bold"))
        prompt_preview = result_content["params"].get("prompt", "")
        if len(prompt_preview) > 35:
            prompt_preview = prompt_preview[:35] + "..."
        canvas.create_text(canvas_width/2, canvas_height/2 + 15, text=prompt_preview, fill="#888888", font=("Arial", 8, "italic"), width=250)

        # Récapitulatif
        details_frame = tk.Frame(card_frame, bg="#1e1e1e")
        details_frame.pack(fill="x", pady=(5, 0))

        details = [
            ("Prompt Final :", result_content["params"].get("prompt", "")),
            ("Checkpoint :", result_content["params"].get("checkpoint", "")),
            ("Seed finale :", str(result_content["params"].get("seed", ""))),
            ("Steps :", str(result_content["params"].get("steps", ""))),
            ("Statut :", "SIMULATION UNIQUEMENT (V0 - Prête pour la V1 API WebUI)")
        ]

        for label, val in details:
            row = tk.Frame(details_frame, bg="#1e1e1e")
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 9, "bold"), anchor="w", width=15)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)

        # Insertion dans le chat
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.window_create(tk.END, window=card_frame)
        self.chat_area.insert(tk.END, "\n")

        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)
