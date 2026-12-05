import tkinter as tk
from tkinter import scrolledtext, messagebox, filedialog
import threading
import os
from PIL import Image, ImageTk
from stt_manager import STTManager
from tts_manager import TTSManager
from agent_controller import AgentController
from live_voice import LiveVoiceSession
import debug_export_service
from config import DEFAULT_ENABLE_COMPRESSED_CONTEXT, DEFAULT_HISTORY_CONTEXT_SIZE


class ConfirmVisionRiskDialog(tk.Toplevel):
    def __init__(self, parent, model_name, model_size_str, gpu_vram_str):
        super().__init__(parent)
        self.title("⚠️ Avertissement de performance")
        self.geometry("450x250")
        self.resizable(False, False)
        self.configure(bg="#1e1e1e")
        self.result = False
        self.dont_warn_again = False
        
        # Centrer par rapport au parent
        self.transient(parent)
        self.grab_set()
        
        try:
            x = parent.winfo_rootx() + (parent.winfo_width() // 2) - 225
            y = parent.winfo_rooty() + (parent.winfo_height() // 2) - 125
            self.geometry(f"+{x}+{y}")
        except Exception:
            pass

        label_text = (
            "La taille estimée du modèle est supérieure à la VRAM détectée. "
            "L'analyse d'image pourrait être très lente, échouer, ou faire travailler "
            "fortement votre ordinateur.\n\n"
            f"Modèle actif : {model_name}\n"
            f"Taille estimée du modèle : {model_size_str} Go\n"
            f"VRAM détectée : {gpu_vram_str} Go"
        )
        
        lbl = tk.Label(self, text=label_text, justify="left", bg="#1e1e1e", fg="#e0e0e0", wraplength=410, font=("Arial", 10))
        lbl.pack(padx=20, pady=(20, 10), fill="both", expand=True)
        
        self.var_dont_warn = tk.BooleanVar()
        chk = tk.Checkbutton(
            self, 
            text="Ne plus m'avertir pour ce modèle pendant cette session", 
            variable=self.var_dont_warn,
            bg="#1e1e1e", 
            fg="#e0e0e0", 
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="#e0e0e0",
            font=("Arial", 9)
        )
        chk.pack(padx=20, pady=5, anchor="w")
        
        btn_frame = tk.Frame(self, bg="#1e1e1e")
        btn_frame.pack(padx=20, pady=(10, 20), fill="x")
        
        btn_yes = tk.Button(btn_frame, text="Continuer", width=12, command=self.on_yes, bg="#bb86fc", fg="black", activebackground="#9a67db", relief="flat", font=("Arial", 9, "bold"))
        btn_yes.pack(side="right", padx=(10, 0))
        
        btn_no = tk.Button(btn_frame, text="Annuler", width=12, command=self.on_no, bg="#333333", fg="white", activebackground="#444444", relief="flat", font=("Arial", 9))
        btn_no.pack(side="right")
        
        self.protocol("WM_DELETE_WINDOW", self.on_no)
        self.wait_window()

    def on_yes(self):
        self.result = True
        self.dont_warn_again = self.var_dont_warn.get()
        self.destroy()

    def on_no(self):
        self.result = False
        self.destroy()


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip_window = None
        widget.bind("<Enter>", self.show_tip)
        widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tip_window or not self.text:
            return
        x = self.widget.winfo_pointerx() + 10
        y = self.widget.winfo_pointery() + 10
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        
        label = tk.Label(
            tw, 
            text=self.text, 
            justify=tk.LEFT,
            background="#2e2e2e", 
            foreground="#e0e0e0", 
            relief=tk.SOLID, 
            borderwidth=1,
            highlightthickness=0,
            font=("Arial", 9, "normal"),
            padx=5,
            pady=3
        )
        label.pack()

    def hide_tip(self, event=None):
        tw = self.tip_window
        self.tip_window = None
        if tw:
            tw.destroy()


class AnnaGUI:
    def __init__(self, engine, memory, checker_results=None):
        # Démarrage de la capture des flux console (stdout/stderr)
        debug_export_service.setup_terminal_capture()

        self.ctrl = AgentController()
        
        # Liaison dynamique pour conserver la compatibilité des anciens attributs graphiques
        self.engine = self.ctrl.engine
        self.memory = self.ctrl.memory
        self.files = self.ctrl.files
        self.router = self.ctrl.router
        self.editor = self.ctrl.editor
        self.settings = self.ctrl.settings
        self.ignored_models_this_session = set()
        
        # Fenêtre principale
        self.root = tk.Tk()
        self.root.title("ANNA - IA Locale")
        self.root.geometry("800x600")
        self.root.configure(bg="#121212") # Noir profond
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Layout principal (Gauche: Avatar | Droite: Chat)
        self.main_container = tk.Frame(self.root, bg="#121212")
        self.main_container.pack(expand=True, fill="both", padx=10, pady=10)

        # Initialisation STT & TTS
        disabled_features = checker_results.get("disabled_features", []) if checker_results else []
        
        if "stt" not in disabled_features:
            try:
                stt_model = self.ctrl.settings.get_setting("stt_model", "tiny")
                self.stt_manager = STTManager(
                    model_name=stt_model,
                    on_model_ready=self._on_stt_ready,
                    on_model_error=self._on_stt_error
                )
            except Exception as e:
                print(f"[GUI STT ERROR] {e}")
                self.stt_manager = None
        else:
            self.stt_manager = None

        self.tts_manager = None
        try:
            self.tts_manager = TTSManager()
            if self.tts_manager.has_deps:
                saved_voice = self.ctrl.settings.get_setting("selected_tts_voice")
                if saved_voice and saved_voice in self.tts_manager.PIPER_VOICES:
                    if saved_voice in self.tts_manager.get_voices():
                        self.tts_manager.load_voice(saved_voice)
                else:
                    if "fr_FR-upmc-medium" in self.tts_manager.get_voices():
                        self.tts_manager.load_voice("fr_FR-upmc-medium")
                    elif self.tts_manager.get_voices():
                        self.tts_manager.load_voice(self.tts_manager.get_voices()[0])
            else:
                print("[GUI TTS] Synthèse vocale désactivée : dépendances manquantes.")
        except Exception as e:
            print(f"[GUI TTS ERROR] {e}")
            self.tts_manager = None
        self.msg_counter = 0
        self.current_tts_tag = None
        self.generating = False
        self.dictation_busy = False
        self.live_stt_manager = None
        self.live_voice_session = None
        self.live_voice_phase = "idle"
        self.close_after_live_voice = False

        # Zone Gauche : Conteneur invisible pour empiler l'avatar et les contrôles sous-jacents
        self.left_panel = tk.Frame(self.main_container, bg="#121212")
        self.left_panel.pack(side="left", padx=10, pady=10, anchor="n")

        # Zone Gauche : Avatar Placeholder (dans le conteneur gauche)
        self.left_frame = tk.Frame(self.left_panel, bg="#1e1e1e", width=256, height=256, highlightbackground="#333333", highlightthickness=1)
        self.left_frame.pack(side="top", anchor="n")
        self.left_frame.pack_propagate(False) 
        
        self.avatar_label = tk.Label(self.left_frame, text="Avatar Anna\n(256x256)", bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 12))
        self.avatar_label.place(relx=0.5, rely=0.5, anchor="center")

        # Bouton TTS (Speaker) - placé en dehors et sous le cadre de l'avatar
        self.tts_button = tk.Button(self.left_panel, text="🔊 Voix", command=self.show_voice_menu, bg="#333333", fg="white", activebackground="#444444", activeforeground="white", relief="flat")
        self.tts_button.pack(side="top", fill="x", pady=(10, 0))

        # Cadre pour le réglage de volume (placé sous l'avatar dans la zone vide)
        self.volume_frame = tk.Frame(self.left_panel, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.volume_frame.pack(side="top", fill="x", pady=(15, 0))

        # Label dynamique pour afficher le niveau du volume avec son icône
        self.volume_label = tk.Label(self.volume_frame, text="🔉 Volume : 50%", bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 10, "bold"))
        self.volume_label.pack(anchor="w", padx=15, pady=(10, 5))

        # Glissière de contrôle du volume (tk.Scale)
        self.volume_scale = tk.Scale(
            self.volume_frame,
            from_=0,
            to=100,
            orient="horizontal",
            bg="#1e1e1e",
            fg="#e0e0e0",
            troughcolor="#333333",
            activebackground="#03dac6",
            highlightthickness=0,
            bd=0,
            showvalue=False,
            command=self.update_volume
        )
        self.volume_scale.pack(fill="x", padx=15, pady=(0, 10))
        self.volume_scale.set(50)  # Correspond au volume 0.5 par défaut

        # Cadre pour la sélection du modèle (placé sous la glissière de volume)
        self.model_frame = tk.Frame(self.left_panel, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.model_frame.pack(side="top", fill="x", pady=(15, 0))

        self.model_label = tk.Label(self.model_frame, text="🤖 Modèle :", bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 10, "bold"))
        self.model_label.pack(anchor="w", padx=15, pady=(10, 5))

        self.model_var = tk.StringVar(self.root)
        self.model_var.set("Détection...")

        # OptionMenu initialisé avec le placeholder
        self.model_dropdown = tk.OptionMenu(self.model_frame, self.model_var, "Détection...")
        self.model_dropdown.config(
            bg="#333333", 
            fg="white", 
            activebackground="#444444", 
            activeforeground="white", 
            relief="flat", 
            highlightthickness=0
        )
        self.model_dropdown["menu"].config(
            bg="#333333", 
            fg="white", 
            activebackground="#03dac6", 
            activeforeground="black", 
            relief="flat"
        )
        self.model_dropdown.pack(fill="x", padx=15, pady=(0, 10))

        # Cadre pour la génération d'images (Stable Diffusion) - MVC
        self.sd_frame = tk.Frame(self.left_panel, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.sd_frame.pack(side="top", fill="x", pady=(15, 0))

        # En-tête avec titre et bouton rouage Setup
        self.sd_header = tk.Frame(self.sd_frame, bg="#1e1e1e")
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

        self.sd_checkpoint_dropdown = tk.OptionMenu(self.sd_frame, self.sd_checkpoint_var, "Chargement...")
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
            self.sd_frame, 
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

        # Lancement de la détection asynchrone des checkpoints Stable Diffusion
        threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()

        # Cadre pour la sélection de projet/dossier
        self.project_frame = tk.Frame(self.left_panel, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.project_frame.pack(side="top", fill="x", pady=(15, 0))

        self.project_inner = tk.Frame(self.project_frame, bg="#1e1e1e")
        self.project_inner.pack(fill="x", padx=15, pady=10)

        self.project_label = tk.Label(
            self.project_inner, 
            text="📁 Aucun projet", 
            bg="#1e1e1e", 
            fg="#e0e0e0", 
            font=("Arial", 9, "bold"),
            anchor="w"
        )
        self.project_label.pack(side="left", fill="x", expand=True)

        self.open_proj_btn = tk.Button(
            self.project_inner, 
            text="📂", 
            command=self.gui_open_project, 
            bg="#333333", 
            fg="white", 
            activebackground="#444444", 
            activeforeground="white", 
            relief="flat",
            bd=0,
            padx=5,
            pady=3
        )
        self.open_proj_btn.pack(side="right", padx=(5, 0))

        self.close_proj_btn = tk.Button(
            self.project_inner, 
            text="❌", 
            command=self.gui_close_project, 
            bg="#333333", 
            fg="white", 
            activebackground="#444444", 
            activeforeground="white", 
            relief="flat",
            bd=0,
            padx=5,
            pady=3
        )
        self.close_proj_btn.pack(side="right", padx=(5, 0))

        ToolTip(self.open_proj_btn, "📂 Ouvrir un projet ou un dossier")
        ToolTip(self.close_proj_btn, "❌ Fermer le projet")

        # Cadre pour les actions d'utilitaires (Copie des logs)
        self.utils_frame = tk.Frame(self.left_panel, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
        self.utils_frame.pack(side="top", fill="x", pady=(15, 0))

        self.copy_logs_button = tk.Button(
            self.utils_frame, 
            text="📋 Copier logs & traces", 
            command=self.copy_logs_to_clipboard, 
            bg="#333333", 
            fg="white", 
            activebackground="#bb86fc", 
            activeforeground="black", 
            relief="flat",
            font=("Arial", 10, "bold")
        )
        self.copy_logs_button.pack(fill="x", padx=15, pady=15)

        # Chargement de l'image d'avatar
        self.load_avatar()

        # Zone Droite : Conversation
        self.right_frame = tk.Frame(self.main_container, bg="#121212")
        self.right_frame.pack(side="right", expand=True, fill="both")

        # Barre d'état en bas de la zone droite
        self.status_frame = tk.Frame(self.right_frame, bg="#121212")
        self.status_frame.pack(side="bottom", fill="x", padx=5, pady=(2, 2))
        self.status_label = tk.Label(self.status_frame, text="Prêt", bg="#121212", fg="#888888", font=("Arial", 9, "italic"), anchor="w")
        self.status_label.pack(side="left")
        
        # Bouton rouage pour la configuration de la mémoire sémantique et du contexte
        self.context_settings_btn = tk.Button(
            self.status_frame,
            text="⚙️",
            command=self.show_context_settings_dialog,
            bg="#121212",
            fg="#888888",
            activebackground="#222222",
            activeforeground="white",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=5
        )
        self.context_settings_btn.pack(side="right")

        # Bouton de mise à jour manuelle
        btn_text = "🔄"
        try:
            btn_text.encode(sys.stdout.encoding or "utf-8")
        except Exception:
            btn_text = "MAJ"

        self.update_check_btn = tk.Button(
            self.status_frame,
            text=btn_text,
            command=self.manual_update_check,
            bg="#121212",
            fg="#888888",
            activebackground="#222222",
            activeforeground="white",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=5
        )
        self.update_check_btn.pack(side="right", padx=(0, 5))

        # Conteneur pour loger le chat et la trace côte à côte
        self.chat_and_trace_container = tk.Frame(self.right_frame, bg="#121212")
        self.chat_and_trace_container.pack(expand=True, fill="both", padx=5, pady=5)

        self.chat_area = scrolledtext.ScrolledText(self.chat_and_trace_container, wrap=tk.WORD, state='disabled', font=("Arial", 11), bg="#1e1e1e", fg="#e0e0e0", insertbackground="white", bd=0)
        self.chat_area.pack(side="left", expand=True, fill="both")
        
        # Associer les événements d'entrée et de sortie pour changer le curseur sur le tag clickable_name
        self.chat_area.tag_bind("clickable_name", "<Enter>", lambda event: self.chat_area.config(cursor="hand2"))
        self.chat_area.tag_bind("clickable_name", "<Leave>", lambda event: self.chat_area.config(cursor=""))

        # Panneau latéral de trace (masqué par défaut)
        self.trace_panel = tk.Frame(self.chat_and_trace_container, bg="#1e1e1e", width=280, highlightbackground="#333333", highlightthickness=1)
        self.trace_panel.pack_propagate(False)
        
        # Poignée de redimensionnement pour le panneau de trace
        self.trace_resize_handle = tk.Frame(self.trace_panel, bg="#333333", width=4, cursor="size_we")
        self.trace_resize_handle.pack(side="left", fill="y")
        self.trace_resize_handle.bind("<Button-1>", self.start_trace_resize)
        self.trace_resize_handle.bind("<B1-Motion>", self.drag_trace_resize)

        # 1. Section trace système (haut, prend 45% de la hauteur disponible)
        self.sys_trace_frame = tk.Frame(self.trace_panel, bg="#1e1e1e")
        self.sys_trace_frame.pack(side="top", expand=True, fill="both", pady=(0, 2))
        
        self.sys_trace_title_label = tk.Label(self.sys_trace_frame, text="⚙️ Diagnostic & Contexte", bg="#1e1e1e", fg="#03dac6", font=("Arial", 9, "bold"), pady=4)
        self.sys_trace_title_label.pack(fill="x")
        
        self.sys_trace_text_area = scrolledtext.ScrolledText(self.sys_trace_frame, wrap=tk.WORD, state='disabled', font=("Consolas", 9), bg="#121212", fg="#03dac6", insertbackground="white", bd=0)
        self.sys_trace_text_area.pack(expand=True, fill="both", padx=5, pady=2)
        
        self.sys_trace_text_area.config(state='normal')
        self.sys_trace_text_area.insert(tk.END, "Aucun diagnostic disponible.")
        self.sys_trace_text_area.config(state='disabled')
        
        # 2. Section réflexion modèle (bas, prend 55% de la hauteur disponible)
        self.model_trace_frame = tk.Frame(self.trace_panel, bg="#1e1e1e")
        self.model_trace_frame.pack(side="bottom", expand=True, fill="both", pady=(2, 0))
        
        self.trace_title_label = tk.Label(self.model_trace_frame, text="🧠 Réflexion du modèle", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 9, "bold"), pady=4)
        self.trace_title_label.pack(fill="x")
        
        self.trace_text_area = scrolledtext.ScrolledText(self.model_trace_frame, wrap=tk.WORD, state='disabled', font=("Consolas", 9), bg="#121212", fg="#88ff88", insertbackground="white", bd=0)
        self.trace_text_area.pack(expand=True, fill="both", padx=5, pady=2)
        
        self.trace_text_area.config(state='normal')
        self.trace_text_area.insert(tk.END, "Aucun contenu de trace disponible.")
        self.trace_text_area.config(state='disabled')
        
        self.trace_visible = False

        # Conteneur pour afficher les miniatures des pièces jointes (non packé par défaut)
        self.attachments_frame = tk.Frame(self.right_frame, bg="#121212")

        # Separator for vertical resizing of the input area
        self.input_resize_separator = tk.Frame(self.right_frame, bg="#121212", height=6, cursor="size_ns")
        self.input_resize_separator.pack(fill="x", padx=5, pady=2)
        self.input_resize_separator.bind("<Button-1>", self.start_input_resize)
        self.input_resize_separator.bind("<B1-Motion>", self.drag_input_resize)

        # Zone de saisie (tk.Text pour permettre le multi-ligne)
        self.input_frame = tk.Frame(self.right_frame, bg="#121212")
        self.input_frame.pack(fill="x", padx=5, pady=(2, 5))

        self.live_voice_controls = tk.Frame(self.right_frame, bg="#121212")
        self.live_voice_controls.pack(fill="x", padx=5, pady=(0, 4), before=self.input_frame)
        self.live_voice_button = tk.Button(
            self.live_voice_controls, text="Conversation vocale", command=self.toggle_live_voice,
            bg="#333333", fg="white", activebackground="#444444", activeforeground="white",
            relief="flat", padx=10,
        )
        self.live_voice_button.pack(side="left")
        self.live_interrupt_button = tk.Button(
            self.live_voice_controls, text="Interrompre", command=self.interrupt_live_voice,
            bg="#333333", fg="white", activebackground="#444444", activeforeground="white",
            relief="flat", padx=10, state="disabled",
        )

        # Boutons à droite
        self.help_button = tk.Button(self.input_frame, text=" ? ", command=self.show_help, bg="#444444", fg="white", activebackground="#666666", activeforeground="white", relief="flat", padx=10)
        self.help_button.pack(side="right", fill="y", padx=(5, 0))

        self.trace_toggle_btn = tk.Button(
            self.input_frame, 
            text="🔍 Trace", 
            command=self.toggle_trace_panel, 
            bg="#333333", 
            fg="white", 
            activebackground="#444444", 
            activeforeground="white", 
            relief="flat", 
            padx=10
        )
        self.trace_toggle_btn.pack(side="right", fill="y", padx=(5, 0))

        self.send_button = tk.Button(self.input_frame, text="Envoyer", command=self.send_message, bg="#333333", fg="white", activebackground="#444444", activeforeground="white", relief="flat", padx=15)
        self.send_button.pack(side="right", fill="y", padx=(5, 0))

        self.mic_button = tk.Button(
            self.input_frame, 
            text="\u23f3", 
            command=self.toggle_recording,
            font=("Segoe UI", 12), 
            bg="#2d2d2d", 
            fg="white", 
            activebackground="#444444", 
            activeforeground="white",
            relief="flat",
            state="disabled"
        )
        self.mic_button.pack(side="right", fill="y", padx=(5, 0))

        # Conteneur pour la zone de texte afin de permettre un redimensionnement en pixels
        self.user_input_container = tk.Frame(self.input_frame, bg="#121212", height=70)
        self.user_input_container.pack(side="left", expand=True, fill="both")
        self.user_input_container.pack_propagate(False)

        # Puis la zone de texte qui prend tout le reste de la place
        self.user_input = tk.Text(self.user_input_container, font=("Arial", 11), bg="#333333", fg="white", 
                                  insertbackground="white", relief="flat", bd=5, wrap=tk.WORD)
        self.user_input.pack(expand=True, fill="both")
        
        # Bindings
        self.attachments = []
        self.user_input.bind("<Return>", self.handle_return)
        self.user_input.bind("<Shift-Return>", self.handle_shift_return)
        self.user_input.bind("<Control-v>", self.handle_paste)
        self.user_input.bind("<Control-V>", self.handle_paste)

        # Message de bienvenue
        self.append_chat("Système", "Bienvenue ! Anna est prête. Clique sur le bouton '?' ou tape /help pour l'aide.")

        # Lancement de la détection asynchrone des modèles installés
        threading.Thread(target=self._detect_models_thread, daemon=True).start()

        # Configuration finale selon l'état des dépendances
        if not self.stt_manager:
            self.mic_button.config(text="🎙️ (Off)", state="disabled", fg="#555555")
        if not self.tts_manager or not self.tts_manager.has_deps:
            self.tts_button.config(text="🔊 Voix (Off)", state="normal", fg="#ffb74d")
        else:
            self.tts_button.config(text="🔊 Voix", state="normal", fg="white")
        if checker_results and "sd" in checker_results.get("disabled_features", []):
            self.sd_generate_button.config(text="🖼️ (SD Off)", state="disabled", bg="#222222", fg="#666666")

        # Affichage des alertes système
        if checker_results and checker_results.get("user_messages"):
            for msg in checker_results["user_messages"]:
                self.append_chat("Système", msg)

        # Lancement de la vérification automatique des mises à jour en tâche de fond (respecte la limite des 24h)
        threading.Thread(target=self._check_for_updates_bg, args=(False,), daemon=True).start()

        self.update_project_ui()

    def update_project_ui(self):
        """Met à jour l'affichage du projet/dossier courant dans l'interface."""
        working_dir = getattr(self.files, "working_dir", None)
        if working_dir:
            folder_name = os.path.basename(working_dir)
            if not folder_name:  # Pour les répertoires racines comme C:\
                folder_name = str(working_dir)
            self.project_label.config(text=f"📁 {folder_name}", fg="#03dac6")
        else:
            self.project_label.config(text="📁 Aucun projet", fg="#e0e0e0")

    def gui_open_project(self):
        directory = filedialog.askdirectory(parent=self.root, title="Ouvrir un projet ou un dossier")
        if not directory:
            return
        
        directory = os.path.normpath(directory)
        
        self.generating = True
        self.set_input_state(False)
        self.update_status("Définition du répertoire de travail...", active=True)
        
        def run_open():
            try:
                success, msg = self.files.set_working_dir(directory)
                
                # Mettre à jour l'historique de conversation (mémoire)
                self.memory.add_message("user", f"Ouvrir le projet : {directory}")
                system_context = f"[{'SUCCÈS' if success else 'ERREUR'}] {msg}"
                self.memory.add_message("assistant", system_context)
                
                def update_ui():
                    self.append_chat("Vous", f"Ouvrir le projet : {directory}")
                    if success:
                        self.append_chat("Système", msg)
                    else:
                        self.append_chat("Système", f"⚠️ {msg}")
                    
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.update_project_ui()
                    
                self.root.after(0, update_ui)
            except Exception as e:
                def on_err():
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.append_chat("Système", f"Erreur : {str(e)}")
                self.root.after(0, on_err)
                
        threading.Thread(target=run_open, daemon=True).start()

    def gui_close_project(self):
        if not self.files.working_dir:
            self.append_chat("Système", "Aucun projet n'est actuellement ouvert.")
            return
            
        self.generating = True
        self.set_input_state(False)
        self.update_status("Fermeture du répertoire de travail...", active=True)
        
        def run_close():
            try:
                success, msg = self.files.close_working_dir()
                
                # Mettre à jour l'historique de conversation (mémoire)
                self.memory.add_message("user", "Fermer le projet")
                system_context = f"[SUCCÈS] {msg}"
                self.memory.add_message("assistant", system_context)
                
                def update_ui():
                    self.append_chat("Vous", "Fermer le projet")
                    self.append_chat("Système", "Répertoire fermé")
                    
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.update_project_ui()
                    
                self.root.after(0, update_ui)
            except Exception as e:
                def on_err():
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.append_chat("Système", f"Erreur : {str(e)}")
                self.root.after(0, on_err)
                
        threading.Thread(target=run_close, daemon=True).start()


    # =========================================================================
    # SECTION MISE À JOUR : GESTIONNAIRE DE MISES À JOUR
    # =========================================================================

    def manual_update_check(self):
        """Déclenche une vérification manuelle immédiate (force=True)."""
        self.update_check_btn.config(state="disabled")
        self.update_status("Vérification des mises à jour...", active=True)
        threading.Thread(target=self._check_for_updates_bg, args=(True,), daemon=True).start()

    def _check_for_updates_bg(self, is_manual=False):
        import update_manager
        try:
            update_available, remote_version, error_msg, mode = update_manager.check_for_updates(
                self.settings, force=is_manual
            )
            
            # Traitement selon le mode d'installation
            if mode == "GIT_MISSING":
                if is_manual:
                    self.root.after(0, self._handle_git_missing_gui)
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
                return
                
            elif mode == "ZIP_INSTALL":
                if is_manual:
                    self.root.after(0, self._handle_zip_install_gui)
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
                return
                
            # Mode normal : GIT_CLONE
            if update_available:
                if error_msg == "local_changes":
                    if is_manual:
                        self.root.after(0, lambda: messagebox.showwarning(
                            "Mise à jour impossible",
                            f"Une mise à jour ({remote_version}) est disponible, mais vous avez des modifications "
                            "locales non validées dans votre dépôt Git.\n\nVeuillez les commiter ou les remiser (stash) "
                            "avant de faire la mise à jour."
                        ))
                    self.root.after(0, lambda: self.update_status("Prêt", active=False))
                else:
                    self.root.after(0, lambda: self._prompt_update(remote_version, mode))
            else:
                if error_msg:
                    if is_manual:
                        self.root.after(0, lambda: messagebox.showwarning(
                            "Échec de la vérification",
                            f"Impossible de contacter le serveur de mise à jour :\n{error_msg}"
                        ))
                    self.root.after(0, lambda: self.update_status("Prêt", active=False))
                else:
                    if is_manual:
                        self.root.after(0, lambda: self.update_status("Anna est à jour", active=False))
                        self.root.after(3000, lambda: self.update_status("Prêt", active=False))
                    else:
                        self.root.after(0, lambda: self.update_status("Prêt", active=False))
        except Exception as e:
            if is_manual:
                self.root.after(0, lambda: messagebox.showwarning(
                    "Erreur de mise à jour",
                    f"Une erreur est survenue lors de la vérification :\n{str(e)}"
                ))
            self.root.after(0, lambda: self.update_status("Prêt", active=False))
        finally:
            self.root.after(0, lambda: self.update_check_btn.config(state="normal"))

    def _handle_git_missing_gui(self):
        import webbrowser
        import update_manager
        ans = messagebox.askyesno(
            "Git absent",
            "Git est requis pour pouvoir mettre à jour Anna automatiquement.\n\n"
            "Voulez-vous tenter de l'installer automatiquement avec winget ?"
        )
        if ans:
            self.update_status("Installation de Git...", active=True)
            def run_install():
                success, method = update_manager.install_git()
                if success:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "Installation réussie",
                        "Git a été installé avec succès !\n\nVeuillez redémarrer Anna pour prendre en compte l'installation de Git."
                    ))
                else:
                    self.root.after(0, self._prompt_git_website_fallback)
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
            import threading
            threading.Thread(target=run_install, daemon=True).start()
        else:
            ans_web = messagebox.askyesno(
                "Visiter le site officiel",
                "Voulez-vous ouvrir le site officiel de Git dans votre navigateur pour l'installer manuellement ?"
            )
            if ans_web:
                webbrowser.open("https://git-scm.com")

    def _prompt_git_website_fallback(self):
        import webbrowser
        ans = messagebox.askyesno(
            "Échec de l'installation",
            "L'installation automatique de Git via winget a échoué.\n\n"
            "Voulez-vous ouvrir la page officielle de téléchargement de Git pour l'installer manuellement ?"
        )
        if ans:
            webbrowser.open("https://git-scm.com")

    def _handle_zip_install_gui(self):
        import update_manager
        ans = messagebox.askyesno(
            "Conversion ZIP vers Git",
            "Votre installation d'Anna provient actuellement d'un fichier ZIP.\n\n"
            "Pour bénéficier des futures mises à jour automatiques via Git, "
            "voulez-vous convertir cette installation en dépôt Git ?"
        )
        if ans:
            self.update_status("Initialisation Git...", active=True)
            def run_conversion():
                success, matches_official, err_msg = update_manager.convert_zip_to_git_step1()
                if not success:
                    self.root.after(0, lambda: messagebox.showerror(
                        "Échec de la conversion",
                        f"La préparation de la conversion a échoué :\n{err_msg}"
                    ))
                    self.root.after(0, lambda: self.update_status("Prêt", active=False))
                    return
                
                if matches_official:
                    s2_success, s2_err = update_manager.convert_zip_to_git_step2(force_sync=False)
                    if s2_success:
                        self.root.after(0, lambda: messagebox.showinfo(
                            "Conversion réussie",
                            "Conversion réussie ! Anna est désormais reliée au dépôt Git officiel.\n\n"
                            "Nous allons maintenant vérifier s'il y a des mises à jour."
                        ))
                        self.root.after(0, lambda: self.manual_update_check())
                    else:
                        self.root.after(0, lambda: messagebox.showerror(
                            "Échec de la conversion",
                            f"La finalisation de la conversion a échoué :\n{s2_err}"
                        ))
                    self.root.after(0, lambda: self.update_status("Prêt", active=False))
                else:
                    self.root.after(0, self._prompt_conversion_sync_dialog)
            
            import threading
            threading.Thread(target=run_conversion, daemon=True).start()

    def _prompt_conversion_sync_dialog(self):
        import update_manager
        msg = (
            "Une version plus récente d'Anna est disponible ou votre installation a été modifiée localement.\n\n"
            "Pour recevoir les futures mises à jour automatiques, vous pouvez synchroniser votre installation avec la version officielle actuelle.\n\n"
            "Si vous préférez conserver votre installation actuelle telle quelle, vous pouvez ignorer cette étape."
        )
        
        ans = messagebox.askyesno(
            "Choix de synchronisation",
            msg + "\n\n--> Cliquer sur OUI pour SYNCHRONISER\n--> Cliquer sur NON pour CONSERVER votre version actuelle"
        )
        
        def finish_conversion(sync):
            if sync:
                self.update_status("Synchronisation avec la version officielle...", active=True)
                s2_success, s2_err = update_manager.convert_zip_to_git_step2(force_sync=True)
                if s2_success:
                    self.root.after(0, lambda: messagebox.showinfo(
                        "Synchronisation réussie",
                        "Synchronisation et conversion réussies !\n\n"
                        "Nous allons maintenant vérifier les mises à jour."
                    ))
                    self.root.after(0, lambda: self.manual_update_check())
                else:
                    self.root.after(0, lambda: messagebox.showerror(
                        "Échec de la synchronisation",
                        f"La synchronisation a échoué :\n{s2_err}"
                    ))
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
            else:
                self.update_status("Annulation de la conversion...", active=True)
                update_manager.convert_zip_to_git_cleanup()
                self.root.after(0, lambda: messagebox.showinfo(
                    "Conversion annulée",
                    "Conversion annulée. Vos fichiers n'ont pas été modifiés et les mises à jour Git ne sont pas activées."
                ))
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
                
        import threading
        threading.Thread(target=lambda: finish_conversion(ans), daemon=True).start()

    def _prompt_update(self, latest_version, mode):
        self.update_status("Mise à jour disponible", active=True)
        ans = messagebox.askyesno(
            "Mise à jour disponible",
            f"Des mises à jour sont disponibles pour votre application (version/commit : {latest_version}).\n"
            "Voulez-vous fermer Anna et lancer la mise à jour maintenant ?"
        )
        if ans:
            self.update_status("Lancement de l'updater...", active=True)
            import update_manager
            update_manager.start_updater(mode)
            self.root.after(100, self.on_close)
        else:
            self.update_status("Prêt", active=False)

    # =========================================================================
    # SECTION AUDIO : GESTION LOCALE DU MICRO (STT) ET DE LA VOIX (TTS)
    # =========================================================================

    def toggle_live_voice(self):
        """Ouvre ou ferme la conversation vocale depuis la fenêtre principale."""
        if self.live_voice_session is not None:
            self._stop_live_voice()
            return
        if self.generating or self.dictation_busy:
            self.root.bell()
            return
        if not self.stt_manager:
            self.append_chat("Système", "Installe les dépendances du micro pour utiliser la conversation vocale.")
            return
        if not self.tts_manager or not self.tts_manager.has_deps or not self.tts_manager.voice:
            self.append_chat("Système", "Installe ou sélectionne une voix Piper dans « Voix » pour lancer le direct.")
            return

        if self.live_stt_manager is None or self.live_stt_manager.model_load_error:
            self.live_stt_manager = STTManager(model_name="small")
        self.tts_manager.stop()
        self.current_tts_tag = None
        self.live_voice_session = LiveVoiceSession(
            self.live_stt_manager, self.tts_manager, self.engine, self.memory,
            conversation=self.ctrl.conversation,
        )
        self.set_input_state(False)
        self.mic_button.config(state="disabled")
        self.tts_button.config(text="🔊 Voix", fg="white", state="disabled")
        self.open_proj_btn.config(state="disabled")
        self.close_proj_btn.config(state="disabled")
        self.live_voice_button.config(text="Terminer le direct", bg="#03dac6", fg="#121212")
        self.live_interrupt_button.pack(side="left", padx=(6, 0))
        self._set_live_voice_phase("starting")
        self.live_voice_session.start()
        self.root.after(25, self._poll_live_voice)

    def _stop_live_voice(self):
        self.live_voice_session.stop()
        self.live_voice_button.config(state="disabled")
        self._set_live_voice_phase("stopping")

    def interrupt_live_voice(self):
        if self.live_voice_session is not None and self.live_voice_session.interrupt():
            self._set_live_voice_phase("interrupting")

    def _set_live_voice_phase(self, phase):
        messages = {
            "starting": "Préparation de Whisper pour le direct…",
            "warming": "Chargement du modèle Ollama…",
            "listening": "Micro ouvert · Anna t’écoute",
            "user_speaking": "Anna t’écoute · tu as la parole",
            "barge_in": "Anna interrompue · tu as la parole",
            "transcribing": "Transcription · micro ouvert",
            "responding": "Anna prépare sa réponse · micro ouvert",
            "speaking": "Anna parle · micro ouvert",
            "interrupting": "Réponse interrompue · micro ouvert",
            "stopping": "Fermeture du micro…",
        }
        self.live_voice_phase = phase
        can_interrupt = phase in ("responding", "speaking")
        self.live_interrupt_button.config(state="normal" if can_interrupt else "disabled")
        self.update_status(messages[phase])

    def _poll_live_voice(self):
        """Applique les événements audio sur le thread Tkinter."""
        from queue import Empty

        session = self.live_voice_session
        while True:
            try:
                kind, text = session.events.get_nowait()
            except Empty:
                self.root.after(25, self._poll_live_voice)
                return

            if kind == "finished":
                self._finish_live_voice()
                return
            if kind == "error":
                self.append_chat("Système", f"Conversation vocale · {text}")
            elif kind == "user":
                self.append_chat("Vous", text)
            elif kind == "assistant":
                self.append_chat(self.memory.assistant_profile.get("nom", "Anna"), text)
            elif kind == "state" and self.live_voice_phase != "stopping":
                self._set_live_voice_phase(text)

    def _finish_live_voice(self):
        self.live_voice_session = None
        self.live_voice_phase = "idle"
        if self.close_after_live_voice:
            self.on_close()
            return
        self.live_voice_button.config(text="Conversation vocale", state="normal", bg="#333333", fg="white")
        self.live_interrupt_button.pack_forget()
        self.tts_button.config(state="normal")
        self.open_proj_btn.config(state="normal")
        self.close_proj_btn.config(state="normal")
        if self.stt_manager and self.stt_manager.is_model_ready:
            self.mic_button.config(state="normal")
        self.set_input_state(not self.generating)
        self.update_status("Prêt", active=False)

    def _on_stt_ready(self):
        def update():
            self.mic_button.config(
                text="🎙️", state="disabled" if self.live_voice_session else "normal", fg="white",
            )
        self.root.after(0, update)

    def _on_stt_error(self, err_msg):
        self.root.after(0, lambda: self.mic_button.config(text="\u274c", state="disabled"))

    def toggle_recording(self):
        if not self.stt_manager or self.live_voice_session is not None:
            return
        if not self.stt_manager.is_recording:
            success, msg = self.stt_manager.start_recording(
                on_phrase_transcribed=self._on_phrase_transcribed,
                on_all_done=self._on_all_done
            )
            if success:
                self.dictation_busy = True
                self.mic_button.config(text="🔴", fg="red")
            else:
                print(f"[GUI] Erreur STT: {msg}")
        else:
            self.mic_button.config(text="🔄", fg="yellow", state="disabled")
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
            self.dictation_busy = False
            self.mic_button.config(text="🎙️", fg="white", state="normal")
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
        if self.live_voice_session is not None:
            return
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

    def load_avatar(self, emotion="neutral"):
        """Cherche une image dans le dossier avatars selon l'émotion et l'affiche."""
        avatar_dir = "avatars"
        img_path = os.path.join(avatar_dir, f"{emotion}.png")

        # Si l'image d'émotion n'existe pas, on tente neutral.png
        if not os.path.exists(img_path):
            img_path = os.path.join(avatar_dir, "neutral.png")
        
        # Si toujours rien, on regarde l'ancien dossier 'avatar' par compatibilité
        if not os.path.exists(img_path):
            old_avatar_dir = "avatar"
            if os.path.exists(old_avatar_dir):
                valid_extensions = ('.png', '.jpg', '.jpeg', '.gif', '.bmp')
                images = [f for f in os.listdir(old_avatar_dir) if f.lower().endswith(valid_extensions)]
                if images:
                    img_path = os.path.join(old_avatar_dir, images[0])

        if os.path.exists(img_path):
            try:
                # Ouvrir et redimensionner
                img = Image.open(img_path)
                img = img.resize((256, 256), Image.Resampling.LANCZOS)
                
                # Convertir pour Tkinter
                self.tk_avatar = ImageTk.PhotoImage(img)
                self.avatar_label.config(image=self.tk_avatar, text="")
            except Exception as e:
                print(f"Erreur chargement avatar: {e}")

    def update_avatar(self, emotion):
        """Met à jour l'avatar de manière sécurisée (thread-safe si appelé via after)."""
        self.load_avatar(emotion)

    def toggle_trace_panel(self):
        if self.trace_visible:
            self.trace_panel.pack_forget()
            self.trace_visible = False
            self.trace_toggle_btn.config(bg="#333333", fg="white")
        else:
            # Réorganiser le packing pour donner la priorité de dimension au panneau de trace
            self.chat_area.pack_forget()
            self.trace_panel.pack(side="right", fill="both", padx=(5, 0))
            self.chat_area.pack(side="left", expand=True, fill="both")
            self.trace_visible = True
            self.trace_toggle_btn.config(bg="#bb86fc", fg="black")

    def start_trace_resize(self, event):
        self.trace_drag_start_x = event.x_root
        self.trace_drag_start_width = self.trace_panel.winfo_width()

    def drag_trace_resize(self, event):
        dx = event.x_root - self.trace_drag_start_x
        new_width = self.trace_drag_start_width - dx
        if new_width < 150:
            new_width = 150
        max_width = int(self.chat_and_trace_container.winfo_width() * 0.5)
        if max_width < 150:
            max_width = 150
        if new_width > max_width:
            new_width = max_width
        self.trace_panel.config(width=new_width)

    def start_input_resize(self, event):
        self.input_drag_start_y = event.y_root
        self.input_drag_start_height = self.user_input_container.winfo_height()

    def drag_input_resize(self, event):
        dy = event.y_root - self.input_drag_start_y
        new_height = self.input_drag_start_height - dy
        if new_height < 45:
            new_height = 45
        max_height = int(self.right_frame.winfo_height() * 0.4)
        if max_height < 45:
            max_height = 45
        if new_height > max_height:
            new_height = max_height
        self.user_input_container.config(height=new_height)

    def update_trace_content(self, text):
        try:
            self.trace_text_area.config(state='normal')
            self.trace_text_area.delete("1.0", tk.END)
            if not text or not text.strip():
                self.trace_text_area.insert(tk.END, "Aucun contenu de trace disponible.")
            else:
                self.trace_text_area.insert(tk.END, text)
            self.trace_text_area.config(state='disabled')
            self.trace_text_area.yview(tk.END)
        except Exception:
            pass

    def append_sys_trace(self, text):
        try:
            self.sys_trace_text_area.config(state='normal')
            content = self.sys_trace_text_area.get("1.0", tk.END).strip()
            if content == "Aucun diagnostic disponible.":
                self.sys_trace_text_area.delete("1.0", tk.END)
            self.sys_trace_text_area.insert(tk.END, text + "\n")
            self.sys_trace_text_area.config(state='disabled')
            self.sys_trace_text_area.yview(tk.END)
        except Exception:
            pass

    def clear_traces(self):
        try:
            self.trace_text_area.config(state='normal')
            self.trace_text_area.delete("1.0", tk.END)
            self.trace_text_area.insert(tk.END, "Aucun contenu de trace disponible.")
            self.trace_text_area.config(state='disabled')
            
            self.sys_trace_text_area.config(state='normal')
            self.sys_trace_text_area.delete("1.0", tk.END)
            self.sys_trace_text_area.insert(tk.END, "Aucun diagnostic disponible.")
            self.sys_trace_text_area.config(state='disabled')
        except Exception:
            pass

    def update_status(self, text, active=True):
        try:
            if active:
                self.status_label.config(text=text, fg="#03dac6")
            else:
                self.status_label.config(text=text, fg="#888888")
        except Exception:
            pass

    def split_response(self, accumulated_text):
        # Sépare la trace de raisonnement <think>...</think> de la réponse finale propre
        if "<think>" in accumulated_text:
            parts = accumulated_text.split("<think>", 1)
            before_think = parts[0]
            rest = parts[1]
            if "</think>" in rest:
                think_parts = rest.split("</think>", 1)
                thinking_text = think_parts[0]
                final_text = before_think + think_parts[1]
            else:
                thinking_text = rest
                final_text = before_think
            return thinking_text, final_text
        else:
            return "", accumulated_text

    def clean_chat_text_blocks(self, text):
        if not text:
            return ""
        import re
        # Enlever les blocs SEARCH/REPLACE
        text = re.sub(r"<<<<<<< SEARCH.*?>>>>>>> REPLACE", "[Bloc de modification de code]", text, flags=re.DOTALL)
        # Enlever les blocs CREATE
        text = re.sub(r"<<<<<<< CREATE.*?>>>>>>> CREATE", "[Bloc de création de fichier]", text, flags=re.DOTALL)
        # Enlever les blocs EXECUTE_COMMAND
        text = re.sub(r"<<<<<<< EXECUTE_COMMAND.*?>>>>>>> EXECUTE_COMMAND", "[Bloc d'exécution de commande]", text, flags=re.DOTALL)
        
        # Nettoyer les lignes "FILE: ..." isolées si elles restent après la suppression des blocs
        lines = []
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("FILE:") and (stripped.endswith(".html") or stripped.endswith(".css") or stripped.endswith(".js") or stripped.endswith(".py") or stripped.endswith(".txt") or len(stripped) < 50):
                continue
            lines.append(line)
        return "\n".join(lines)

    def start_streaming_response(self, sender):
        try:
            self.chat_area.config(state='normal')
            assistant_name = self.memory.assistant_profile.get("nom", "Anna")
            if sender == assistant_name:
                self.current_streaming_tag = f"tts_tag_{self.msg_counter}"
                self.msg_counter += 1
                self.chat_area.insert(tk.END, f"\n{sender} : ", ("bold", "clickable_name", self.current_streaming_tag))
            else:
                self.current_streaming_tag = None
                self.chat_area.insert(tk.END, f"\n{sender} : ", "bold")
            self.chat_area.config(state='disabled')
            self.chat_area.yview(tk.END)
            self.is_streamed = True
            self.accumulated_response = ""
            self.printed_final_text_len = 0
            
            # Enregistrer l'index de départ du contenu du message
            self.streaming_start_index = self.chat_area.index("end-1c")
        except Exception:
            pass

    def append_streaming_chunk(self, text):
        try:
            self.chat_area.config(state='normal')
            self.chat_area.insert(tk.END, text)
            self.chat_area.config(state='disabled')
            self.chat_area.yview(tk.END)
        except Exception:
            pass

    def finalize_streaming_response(self, full_text):
        try:
            self.chat_area.config(state='normal')
            
            # Supprimer le texte brut streamé pour éviter l'affichage de code brut redondant
            if hasattr(self, "streaming_start_index"):
                self.chat_area.delete(self.streaming_start_index, tk.END)
                cleaned = self.clean_chat_text_blocks(full_text)
                self.chat_area.insert(tk.END, cleaned)
                
            self.chat_area.insert(tk.END, "\n")
            self.chat_area.config(state='disabled')
            self.chat_area.yview(tk.END)
            
            self.chat_area.tag_config("bold", font=("Arial", 11, "bold"), foreground="#bb86fc")
            self.chat_area.tag_config("clickable_name", foreground="#03dac6", underline=True)
            
            if self.current_streaming_tag:
                cleaned_for_tts = self.clean_chat_text_blocks(full_text)
                self.chat_area.tag_bind(
                    self.current_streaming_tag,
                    "<Button-1>",
                    lambda e, msg=cleaned_for_tts, tid=self.current_streaming_tag: self.play_tts(msg, tid)
                )
        except Exception as ex:
            print(f"[GUI ERROR] Erreur dans finalize_streaming_response : {ex}")

    def handle_stream_chunk(self, chunk):
        self.accumulated_response += chunk
        
        # Buffering pour intercepter la balise <think> naissante au tout début du flux
        stripped = self.accumulated_response.lstrip()
        if len(stripped) < 7 and "<think>".startswith(stripped):
            # En cours de détection de la balise <think> au démarrage
            return
            
        thinking_text, final_text = self.split_response(self.accumulated_response)
        
        if thinking_text:
            self.update_trace_content(thinking_text)
            
        new_chars = final_text[self.printed_final_text_len:]
        if new_chars:
            self.append_streaming_chunk(new_chars)
            self.printed_final_text_len += len(new_chars)

    def append_chat(self, sender, message):
        self.chat_area.config(state='normal')
        
        assistant_name = self.memory.assistant_profile.get("nom", "Anna")
        
        if sender == assistant_name:
            tag_name = f"tts_tag_{self.msg_counter}"
            self.msg_counter += 1
            self.chat_area.insert(tk.END, f"\n{sender} : ", ("bold", "clickable_name", tag_name))
            
            # Nettoyer le message pour le chat et pour le TTS
            cleaned_message = self.clean_chat_text_blocks(message)
            self.chat_area.tag_bind(tag_name, "<Button-1>", lambda e, msg=cleaned_message, tid=tag_name: self.play_tts(msg, tid))
            self.chat_area.insert(tk.END, f"{cleaned_message}\n")
        else:
            self.chat_area.insert(tk.END, f"\n{sender} : ", "bold")
            self.chat_area.insert(tk.END, f"{message}\n")
            
        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)
        # Couleurs des tags pour le mode sombre
        self.chat_area.tag_config("bold", font=("Arial", 11, "bold"), foreground="#bb86fc") # Une touche de violet pour les noms
        self.chat_area.tag_config("clickable_name", foreground="#03dac6", underline=True)

    def append_chat_image(self, image_to_show):
        """Affiche une miniature de l'image insérée dans le fil de discussion."""
        self.chat_area.config(state='normal')
        try:
            # Créer une copie et redimensionner pour l'affichage dans le chat
            img = image_to_show.copy()
            img.thumbnail((200, 200), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(img)
            
            # Conserver une référence dans l'objet chat_area pour empêcher le garbage collection
            if not hasattr(self, 'chat_photos'):
                self.chat_photos = []
            self.chat_photos.append(photo)
            
            # Label pour afficher l'image
            img_lbl = tk.Label(self.chat_area, image=photo, bg="#1e1e1e", highlightthickness=1, highlightbackground="#333333")
            
            # Insérer une nouvelle ligne et le label
            self.chat_area.insert(tk.END, "\n")
            self.chat_area.window_create(tk.END, window=img_lbl)
            self.chat_area.insert(tk.END, "\n")
        except Exception as e:
            print(f"[GUI ERROR] Impossible d'afficher l'image dans le chat : {e}")
        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def handle_return(self, event):
        """Envoie le message sur Entrée simple."""
        self.send_message()
        return "break" # Empêche le saut de ligne par défaut

    def handle_shift_return(self, event):
        """Laisse faire le saut de ligne sur Shift+Entrée."""
        pass

    def handle_paste(self, event=None):
        # 1. Grab image from clipboard
        try:
            from PIL import ImageGrab
            data = ImageGrab.grabclipboard()
        except Exception as e:
            print(f"[GUI WARNING] Échec de la récupération du presse-papiers : {e}")
            return None

        # 2. Check if we actually have image data or file paths containing images
        image_to_attach = None
        file_path = None
        
        if data is None:
            return None # Pas d'image, laisser faire le coller de texte par défaut
            
        if isinstance(data, list):
            # C'est une liste de fichiers copiés (Windows Explorer)
            valid_exts = ('.png', '.jpg', '.jpeg', '.bmp', '.webp', '.gif')
            for path in data:
                if isinstance(path, str) and path.lower().endswith(valid_exts):
                    try:
                        from PIL import Image
                        image_to_attach = Image.open(path)
                        file_path = path
                        break
                    except Exception:
                        pass
        elif hasattr(data, 'verify') or hasattr(data, 'save'):
            # C'est une image PIL directe
            image_to_attach = data
            
        if not image_to_attach:
            return None # Pas d'image valide, laisser faire le coller par défaut
            
        # 3. On a bien une image ! Maintenant, vérifions la compatibilité du modèle
        active_model = self.ctrl.engine.model
        if not self.ctrl.engine.does_model_support_vision(active_model):
            # Avertir l'utilisateur de manière non bloquante
            self.update_status("Erreur : Le modèle actif ne supporte pas la vision.", active=True)
            self.append_chat("Système", f"⚠️ Le modèle sélectionné ({active_model}) ne supporte pas les images. Veuillez basculer vers llama3.2-vision ou un autre modèle vision.")
            return "break" # Intercepter pour empêcher Tkinter de coller des débris textuels
            
        # 4. Le modèle est compatible, on ajoute la pièce jointe
        self.add_attachment(image_to_attach, file_path)
        return "break"

    def add_attachment(self, pil_image, file_path=None):
        from attachments import ImageAttachment
        attachment = ImageAttachment(pil_image, file_path)
        self.attachments.append(attachment)
        print(f"[GUI] Pièce jointe ajoutée : {attachment.get_display_name()}")
        self.update_attachments_ui()

    def update_attachments_ui(self):
        # Supprimer tous les widgets existants dans la zone des miniatures
        for widget in self.attachments_frame.winfo_children():
            widget.destroy()
            
        if not self.attachments:
            self.attachments_frame.pack_forget()
            return
            
        # Afficher le cadre au-dessus de la saisie
        self.attachments_frame.pack(before=self.input_resize_separator, fill="x", padx=5, pady=(0, 5))
        
        # Conserver les références d'images Tkinter pour empêcher le garbage collection
        self.attachment_photos = []
        
        for idx, att in enumerate(self.attachments):
            if att.get_type() == "image":
                thumb_frame = tk.Frame(self.attachments_frame, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1)
                thumb_frame.pack(side="left", padx=5, pady=2)
                
                try:
                    img_copy = att.image.copy()
                    img_copy.thumbnail((60, 60), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img_copy)
                    self.attachment_photos.append(photo)
                    
                    img_label = tk.Label(thumb_frame, image=photo, bg="#1e1e1e")
                    img_label.pack(side="left", padx=(5, 2), pady=5)
                except Exception as e:
                    print(f"[GUI ERROR] Miniature échouée : {e}")
                    err_lbl = tk.Label(thumb_frame, text="[IMG]", bg="#1e1e1e", fg="white")
                    err_lbl.pack(side="left", padx=(5, 2), pady=5)
                
                disp_name = att.get_display_name()
                if len(disp_name) > 15:
                    disp_name = disp_name[:12] + "..."
                name_lbl = tk.Label(thumb_frame, text=disp_name, bg="#1e1e1e", fg="#e0e0e0", font=("Arial", 9))
                name_lbl.pack(side="left", padx=2, pady=5)
                
                btn_remove = tk.Button(
                    thumb_frame, 
                    text="❌", 
                    command=lambda a=att: self.remove_attachment(a),
                    bg="#1e1e1e", 
                    fg="#cf6679", 
                    activebackground="#333333", 
                    activeforeground="#cf6679",
                    relief="flat", 
                    bd=0,
                    cursor="hand2"
                )
                btn_remove.pack(side="left", padx=(2, 5), pady=5)

    def remove_attachment(self, attachment):
        if attachment in self.attachments:
            self.attachments.remove(attachment)
            attachment.clean()
            self.update_attachments_ui()

    def show_help(self):
        """Affiche la liste des commandes disponibles."""
        help_text = """COMMANDES DISPONIBLES :

Langage Naturel :
- "Ouvre le fichier <chemin>"
- "Ferme le fichier"
- "Recharge le fichier"

Commandes Slash :
/openfile <chemin> : Charger un fichier texte
/listfiles : Voir les fichiers chargés
/closefile <nom> : Fermer un fichier
/reloadfile <nom> : Recharger un fichier modifié
/clear : Effacer l'historique de discussion
/model <nom> : Changer le modèle Ollama
/quit : Quitter l'application

Note : Shift + Entrée pour un saut de ligne."""
        messagebox.showinfo("Aide - Commandes", help_text)

    def handle_file_intent(self, text):
        """Utilise l'IA pour détecter et traiter l'intention via le routeur unifié."""
        result = self.router.process_intent(text, self.files)
        
        if result.get("handled"):
            self.append_chat("Système", result.get("message"))
            return True
            
        # Tâche 4.1 : Notification système pour load_context sans couper le flux
        if result.get("action") == "load_context" and result.get("message"):
            self.append_chat("Système", result.get("message"))
            
        return False

    def set_input_state(self, enabled=True):
        def do_update():
            try:
                can_type = enabled and self.live_voice_session is None
                state = "normal" if can_type else "disabled"
                self.user_input.config(state=state)
                self.send_button.config(state=state)
                if can_type:
                    self.send_button.config(bg="#333333", fg="white")
                else:
                    self.send_button.config(bg="#222222", fg="#666666")
            except Exception:
                pass
        self.root.after(0, do_update)

    def send_message(self):
        if self.generating or self.live_voice_session is not None:
            return

        msg = self.user_input.get("1.0", tk.END).strip()
        if not msg and not self.attachments:
            return

        # 1. Vérifier la présence d'images
        has_image = any(att.get_type() == "image" for att in self.attachments)

        # 2. Injection texte par défaut si image présente et texte vide
        final_msg = msg
        if has_image and not msg:
            final_msg = "Décris précisément l'image jointe."

        # 3. Vérifier le support vision
        active_model = self.ctrl.engine.model
        if has_image:
            if not self.ctrl.engine.does_model_support_vision(active_model):
                self.update_status("Erreur : Le modèle actif ne supporte pas la vision.", active=True)
                self.append_chat("Système", f"⚠️ Le modèle sélectionné ({active_model}) ne supporte pas les images. Veuillez basculer vers llama3.2-vision ou un autre modèle vision.")
                return

        # 4. Préparer/redimensionner/comprimer l'image
        image_paths = []
        for att in self.attachments:
            if att.get_type() == "image":
                try:
                    path = att.prepare_for_api("data/attachments")
                    image_paths.append(path)
                except Exception as prep_err:
                    self.append_chat("Système", f"⚠️ Erreur de préparation d'image : {prep_err}")
                    return

        # 5. Évaluer le risque avec evaluate_request_risk
        image_infos = []
        for att in self.attachments:
            if att.get_type() == "image":
                image_infos.append({
                    "width": att.final_width,
                    "height": att.final_height,
                    "file_size_kb": att.file_size_kb
                })

        risk_analysis = self.ctrl.engine.evaluate_request_risk(active_model, image_infos=image_infos)
        risk_level = risk_analysis.get("level", "low_risk")

        # 6. Si high_risk, demander confirmation de manière non-destructrice
        if has_image and risk_level == "high_risk":
            if active_model not in self.ignored_models_this_session:
                model_size = risk_analysis.get("model_size_gb")
                gpu_vram = risk_analysis.get("gpu_vram_gb")
                model_size_str = f"{model_size:.1f}" if model_size is not None else "Inconnu"
                gpu_vram_str = f"{gpu_vram:.1f}" if gpu_vram is not None else "Inconnu"
                
                # Utiliser la boîte de dialogue personnalisée
                dialog = ConfirmVisionRiskDialog(self.root, active_model, model_size_str, gpu_vram_str)
                if not dialog.result:
                    # L'utilisateur annule : on ne touche à rien
                    return
                
                if dialog.dont_warn_again:
                    self.ignored_models_this_session.add(active_model)
        
        # 7. Si moderate_risk, mettre à jour le statut
        if has_image and risk_level == "moderate_risk":
            if risk_analysis.get("confidence") == "low":
                self.update_status("⚠️ Performance incertaine : l’analyse peut être lente.", active=True)
            else:
                self.update_status("⚠️ Modèle lourd détecté : l’analyse peut être lente.", active=True)

        # 8. Sauvegarder les pièces jointes à nettoyer
        attachments_to_clean = list(self.attachments)

        # 9. Gestion des commandes spéciales (Fichiers)
        if msg.startswith('/'):
            # Vider la zone de saisie et miniatures pour les commandes slash
            self.user_input.delete("1.0", tk.END)
            self.attachments = []
            self.update_attachments_ui()
            
            slash_result = self.ctrl.process_slash_command(msg)
            if slash_result:
                if slash_result.get("action") == "help":
                    self.show_help()
                elif slash_result.get("action") == "change_model":
                    self.append_chat("Système", slash_result.get("message"))
                    self.model_var.set(self.ctrl.engine.model)
                else:
                    self.append_chat("Système", slash_result.get("message"))
                return

        # Interception de confirmation de génération d'image pour démarrer le polling
        if msg.strip().lower() == "ok" and self.ctrl.image_manager.is_active() and self.ctrl.image_manager.state.get("step") == "waiting_for_confirmation":
            self.sd_generating = True
            self.show_progress_block()
            threading.Thread(target=self._poll_sd_progress_thread, daemon=True).start()

        # 10. Diagnostics dans les logs
        from config import log_diagnostic
        log_diagnostic(
            f"[DIAGNOSTIC ENVOI]\n"
            f"  Modèle actif             : {active_model}\n"
            f"  Présence d'images        : {has_image} ({len(image_paths)} images)\n"
            f"  Texte final envoyé       : {repr(final_msg)}\n"
            f"  Chemins temporaires      : {image_paths}\n"
            f"  Évaluation du risque     : {risk_level} ({risk_analysis.get('reason')})\n"
        )

        # Marquer la génération comme active et désactiver la saisie
        self.generating = True
        self.set_input_state(False)

        # Lancer le traitement dans un thread pour ne pas geler l'interface
        threading.Thread(target=self.process_ai_response, args=(final_msg, image_paths, attachments_to_clean, msg), daemon=True).start()

    def process_ai_response(self, user_input, images=None, attachments_to_clean=None, original_msg=""):
        print(f"\n[DIAGNOSTIC] RAW USER MESSAGE:\n{user_input}\n")
        
        self.is_streamed = False
        self.accumulated_response = ""
        self.printed_final_text_len = 0
        
        # Effacer l'ancien texte de trace et afficher un message d'attente
        self.root.after(0, lambda: self.clear_traces())
        self.root.after(0, lambda: self.update_status("Préparation du contexte...", active=True))
        
        assistant_name = self.memory.assistant_profile.get("nom", "Anna")
        
        # Callback to clear UI inputs and display user message once the Ollama request starts
        has_started_ui = [False]
        def on_start_callback():
            if has_started_ui[0]:
                return
            has_started_ui[0] = True
            
            def do_start():
                # Display in chat
                if original_msg:
                    self.append_chat("Vous", original_msg)
                else:
                    self.append_chat("Vous", "[Image jointe]")

                if attachments_to_clean:
                    for att in attachments_to_clean:
                        if att.get_type() == "image":
                            self.append_chat_image(att.image)

                # Clear input area and thumbnails (temporary switch to 'normal' required if disabled)
                self.user_input.config(state="normal")
                self.user_input.delete("1.0", tk.END)
                if self.generating:
                    self.user_input.config(state="disabled")
                self.attachments = []
                self.update_attachments_ui()
                
            self.root.after(0, do_start)

        # Callbacks thread-safe via lambda/root.after
        def chunk_callback(chunk):
            def handle_chunk():
                if not self.is_streamed:
                    self.start_streaming_response(assistant_name)
                self.handle_stream_chunk(chunk)
            self.root.after(0, handle_chunk)
            
        def status_callback(status_text):
            self.root.after(0, lambda: self.update_status(status_text, active=True))

        def sys_trace_callback(trace_text):
            self.root.after(0, lambda: self.append_sys_trace(trace_text))

        try:
            result = self.ctrl.process_user_message_sync(
                user_input, 
                images=images,
                chunk_callback=chunk_callback,
                status_callback=status_callback,
                on_start_callback=on_start_callback,
                sys_trace_callback=sys_trace_callback
            )
            
            def display_response_and_diffs():
                self.generating = False
                self.set_input_state(True)
                self.update_status("Prêt", active=False)
                
                # Arrêt propre du thread de progression et retrait du bloc temporaire
                self.sd_generating = False
                self.remove_progress_block()
                
                res_type = result.get("type")
                
                # S'assurer que l'UI est mise à jour (vidée) si la requête a réussi (ou s'est terminée normalement)
                # mais que on_start_callback n'a pas été appelé (ex: intent router sans Ollama)
                if res_type != "error":
                    on_start_callback()
                
                assistant_name = self.memory.assistant_profile.get("nom", "Anna")
                
                # --- INTERCEPTION MODE DE GÉNÉRATION D'IMAGES (TÂCHE 8) ---
                if res_type == "image_parameters_proposal":
                    self.show_image_proposal_block(result.get("content"), result.get("message"))
                    return
                elif res_type == "image_simulation_result":
                    self.show_image_simulation_block(result.get("content"))
                    self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white")
                    return
                elif res_type == "image_generation_result":
                    self.show_real_image_block(result.get("content"))
                    self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white")
                    return
                elif res_type == "image_cancelled":
                    self.append_chat("Système", result.get("message"))
                    self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white")
                    return
                elif res_type == "image_normal_chat":
                    self.append_chat("Système", result.get("message"))
                    return
                
                # --- COMPORTEMENT D'ORIGINE ---
                if res_type == "intent_handled":
                    self.append_chat("Système", result.get("message"))
                    
                elif res_type == "error":
                    title = "ERREUR SYSTÈME"
                    if self.ctrl.image_manager.is_active() or self.sd_generate_button.cget("text") == "🎨 Mode Image Actif":
                        title = "ÉCHEC DE LA GÉNÉRATION"
                        self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white")
                        self.ctrl.image_manager.cancel_session()
                    
                    self.show_error_block(title, result.get("message"))
                    return
                    
                elif res_type == "ai_response" or res_type == "text":
                    if result.get("system_notification"):
                        self.append_chat("Système", result.get("system_notification"))
                        
                    response = result.get("content")
                    
                    # Si streaming actif, finaliser la mise en forme du chat, sinon append synchrone classique
                    if self.is_streamed:
                        self.finalize_streaming_response(response)
                    else:
                        self.append_chat(assistant_name, response)
                    
                    emotion = result.get("emotion", "neutral")
                    self.update_avatar(emotion)
                    
                    create_blocks = result.get("create_blocks", [])
                    edit_blocks = result.get("edit_blocks", [])
                    command_blocks = result.get("command_blocks", [])
                    
                    all_blocks = []
                    for block in create_blocks:
                        all_blocks.append(("create", block))
                    for block in edit_blocks:
                        all_blocks.append(("edit", block))
                    for block in command_blocks:
                        all_blocks.append(("command", block))
                        
                    if len(all_blocks) == 1:
                        # Conserver le comportement d'origine pour un seul bloc
                        b_type, block = all_blocks[0]
                        if b_type == "create":
                            self.show_diff_block(block['file_path'], "create", create_content=block['content'], change_id=block.get('id'))
                        elif b_type == "edit":
                            self.show_diff_block(
                                block['file_path'], "edit", 
                                search_content=block['search_content'], 
                                replace_content=block['replace_content'],
                                invalid=block.get('invalid', False),
                                error_message=block.get('error_message', ""),
                                change_id=block.get('id')
                            )
                        elif b_type == "command":
                            self.show_command_block(
                                block['command'],
                                invalid=block.get('invalid', False),
                                error_message=block.get('error_message', "")
                            )
                    elif len(all_blocks) >= 2:
                        # Cadre conteneur pour regrouper tous les changements
                        container_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1, bd=0, padx=10, pady=10)
                        
                        pending_list = []
                        btn_apply_all = None
                        btn_cancel_all = None
                        is_applying_all = False
                        
                        # Désactiver automatiquement les boutons globaux s'il n'y a plus aucun bloc pending ou failed
                        def update_global_buttons():
                            if is_applying_all:
                                if btn_apply_all and btn_apply_all.winfo_exists():
                                    btn_apply_all.config(state="disabled")
                                if btn_cancel_all and btn_cancel_all.winfo_exists():
                                    btn_cancel_all.config(state="disabled")
                                return
                                
                            has_pending_or_failed = any(b["state"]["status"] in ("pending", "failed") for b in pending_list)
                            state = "normal" if has_pending_or_failed else "disabled"
                            if btn_apply_all and btn_apply_all.winfo_exists():
                                btn_apply_all.config(state=state)
                            if btn_cancel_all and btn_cancel_all.winfo_exists():
                                btn_cancel_all.config(state=state)
                                    
                        for idx, (b_type, block) in enumerate(all_blocks):
                            # Séparateur entre les blocs
                            if idx > 0:
                                separator = tk.Frame(container_frame, height=1, bg="#333333", bd=0)
                                separator.pack(fill="x", pady=10)
                                
                            if b_type == "create":
                                self.show_diff_block(
                                    block['file_path'], "create", 
                                    create_content=block['content'],
                                    parent_frame=container_frame,
                                    pending_list=pending_list,
                                    on_state_change=update_global_buttons,
                                    change_id=block.get('id')
                                )
                            elif b_type == "edit":
                                self.show_diff_block(
                                    block['file_path'], "edit", 
                                    search_content=block['search_content'], 
                                    replace_content=block['replace_content'],
                                    invalid=block.get('invalid', False),
                                    error_message=block.get('error_message', ""),
                                    parent_frame=container_frame,
                                    pending_list=pending_list,
                                    on_state_change=update_global_buttons,
                                    change_id=block.get('id')
                                )
                            elif b_type == "command":
                                self.show_command_block(
                                    block['command'],
                                    invalid=block.get('invalid', False),
                                    error_message=block.get('error_message', ""),
                                    parent_frame=container_frame,
                                    pending_list=pending_list,
                                    on_state_change=update_global_buttons
                                )
                                
                        # Séparateur avant les boutons globaux
                        separator = tk.Frame(container_frame, height=1, bg="#333333", bd=0)
                        separator.pack(fill="x", pady=10)
                        
                        global_btn_frame = tk.Frame(container_frame, bg="#1e1e1e")
                        global_btn_frame.pack(fill="x", pady=(5, 0))
                        
                        def apply_all():
                            nonlocal is_applying_all
                            if is_applying_all:
                                return
                            is_applying_all = True
                            update_global_buttons()
                            
                            import threading
                            def run_apply_all_thread():
                                nonlocal is_applying_all
                                try:
                                    for b in pending_list:
                                        if b["state"]["status"] in ("pending", "failed"):
                                            if not b["invalid"]:
                                                is_retry = (b["state"]["status"] == "failed")
                                                try:
                                                    b["apply_sync"](is_retry=is_retry)
                                                except Exception as ex:
                                                    print(f"[GUI ERROR] Échec lors de apply_sync : {ex}")
                                                import time
                                                time.sleep(0.15)
                                            else:
                                                container_frame.after(0, b["cancel"])
                                                import time
                                                time.sleep(0.05)
                                finally:
                                    def finish_apply_all():
                                        nonlocal is_applying_all
                                        is_applying_all = False
                                        update_global_buttons()
                                    container_frame.after(0, finish_apply_all)
                                    
                            threading.Thread(target=run_apply_all_thread, daemon=True).start()
                                            
                        def cancel_all():
                            if btn_apply_all and btn_apply_all.winfo_exists():
                                btn_apply_all.config(state="disabled")
                            if btn_cancel_all and btn_cancel_all.winfo_exists():
                                btn_cancel_all.config(state="disabled")
                                
                            for b in pending_list:
                                if b["state"]["status"] in ("pending", "failed"):
                                    try:
                                        b["cancel"]()
                                    except Exception as ex:
                                        print(f"[GUI ERROR] Échec du rejet global d'un bloc : {ex}")
                                        
                        btn_apply_all = tk.Button(global_btn_frame, text="✓ Tout appliquer", command=apply_all, bg="#03dac6", fg="black", activebackground="#018786", relief="flat", font=("Arial", 9, "bold"), padx=15, pady=5)
                        btn_apply_all.pack(side="left", padx=(0, 10))
                        
                        btn_cancel_all = tk.Button(global_btn_frame, text="✗ Tout rejeter", command=cancel_all, bg="#444444", fg="white", activebackground="#666666", relief="flat", font=("Arial", 9), padx=15, pady=5)
                        btn_cancel_all.pack(side="left")
                        
                        # Insertion du conteneur dans le chat_area
                        self.chat_area.config(state='normal')
                        self.chat_area.insert(tk.END, "\n")
                        self.chat_area.window_create(tk.END, window=container_frame)
                        self.chat_area.insert(tk.END, "\n")
                        self.chat_area.config(state='disabled')
                        self.chat_area.yview(tk.END)
                
                self.update_project_ui()
            self.root.after(0, display_response_and_diffs)
        except Exception as e:
            # Vérifier si c'est un timeout d'Ollama (httpx.TimeoutException ou message contenant "timeout")
            is_timeout = False
            try:
                import httpx
                if isinstance(e, httpx.TimeoutException):
                    is_timeout = True
            except ImportError:
                pass
            
            if not is_timeout and "timeout" in str(e).lower():
                is_timeout = True
                
            if is_timeout:
                # Gestion propre du timeout : libérer l'état GUI et informer l'utilisateur
                def handle_timeout():
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.sd_generating = False
                    self.remove_progress_block()
                    self.append_chat("Système", "⚠️ L'analyse d'image a pris trop de temps ou Ollama ne répond plus. Vous pouvez réessayer avec une image plus petite ou un modèle vision plus léger.")
                self.root.after(0, handle_timeout)
            else:
                print(f"[GUI ERROR] Crash dans le traitement de l'IA : {e}")
                self.root.after(0, lambda: self.show_error_block("ERREUR INTERNE", f"Une erreur s'est produite lors du traitement : {e}"))
                self.root.after(0, lambda: self.set_input_state(True))
                self.root.after(0, lambda: self.update_status("Prêt", active=False))
        finally:
            if attachments_to_clean and has_started_ui[0]:
                for att in attachments_to_clean:
                    try:
                        att.clean()
                    except Exception as clean_err:
                        print(f"[GUI WARNING] Échec nettoyage pièce jointe : {clean_err}")

    def _detect_models_thread(self):
        """Thread d'arrière-plan pour détecter les modèles Ollama installés."""
        models = self.engine.get_installed_models()
        self.root.after(0, lambda: self._update_model_dropdown(models))

    def _update_model_dropdown(self, models):
        """Met à jour le widget OptionMenu avec la liste des modèles trouvés."""
        menu = self.model_dropdown["menu"]
        menu.delete(0, "end")
        
        if not models:
            self.model_var.set("Ollama indisponible")
            menu.add_command(label="Ollama indisponible", state="disabled")
            self.model_dropdown.config(state="disabled")
            self.append_chat("Système", "⚠️ Service Ollama non détecté ou aucun modèle installé localement. Vérifie qu'Ollama est bien démarré.")
            return

        self.model_dropdown.config(state="normal")
        
        for model in models:
            menu.add_command(label=model, command=lambda m=model: self.on_model_selected(m))
            
        current_active = self.engine.model
        
        # Recherche d'une correspondance intelligente (ex: "llama3" correspond à "llama3:latest")
        matched_model = None
        if current_active in models:
            matched_model = current_active
        else:
            # Recherche d'un modèle de base identique (sans le tag après les deux-points)
            for m in models:
                if m.split(':')[0] == current_active.split(':')[0]:
                    matched_model = m
                    break
        
        if matched_model:
            self.model_var.set(matched_model)
            # On synchronise le nom exact du modèle avec tags dans l'application
            self.engine.model = matched_model
            self.router.model = matched_model
        else:
            if models:
                fallback_model = models[0]
                self.model_var.set(fallback_model)
                self.on_model_selected(fallback_model)
                self.append_chat("Système", f"Modèle '{current_active}' non trouvé localement. Repli sur : {fallback_model}")

    def on_model_selected(self, model_name):
        """Callback appelé lors de la sélection d'un modèle."""
        self.model_var.set(model_name)
        self.engine.model = model_name
        self.router.model = model_name
        self.settings.set_setting("selected_model", model_name)
        print(f"[SETTINGS] Modèle configuré à chaud : {model_name}")

    def show_diff_block(self, file_path, block_type, search_content="", replace_content="", create_content="", invalid=False, error_message="", parent_frame=None, pending_list=None, on_state_change=None, change_id=None):
        """
        Crée un cadre Tkinter contenant le diff visuel et les boutons interactifs,
        et l'insère directement dans la zone de chat ou dans un parent_frame.
        """
        # Activer le chat pour insertion
        if not parent_frame:
            self.chat_area.config(state='normal')
            
        # Création du cadre du diff
        diff_frame = tk.Frame(parent_frame if parent_frame else self.chat_area, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1, bd=0, padx=15, pady=15)
        if not parent_frame:
            diff_frame.pack(fill="x", pady=10)
        else:
            diff_frame.pack(fill="x")
            
        # Titre du bloc
        title_text = f"📂 CRÉATION DE FICHIER : {file_path}" if block_type == "create" else f"📂 MODIFICATION DE FICHIER : {file_path}"
        title_label = tk.Label(diff_frame, text=title_text, bg="#1e1e1e", fg="#bb86fc", font=("Arial", 10, "bold"), anchor="w")
        title_label.pack(fill="x", pady=(0, 10))
        
        # Affichage du contenu
        text_frame = tk.Frame(diff_frame, bg="#2a2a2a", bd=0)
        text_frame.pack(fill="both", expand=True, pady=(0, 10))
        
        # Calcul de la hauteur exacte pour éviter un scrollbar inutile
        num_lines = len(create_content.splitlines()) if block_type == "create" else len(search_content.splitlines()) + len(replace_content.splitlines()) + 1
        height_val = min(15, max(3, num_lines))
        
        # Zone de texte
        text_area = tk.Text(text_frame, wrap="none", height=height_val, bg="#2d2d2d", fg="#e0e0e0", insertbackground="white", relief="flat", bd=0, font=("Consolas", 10))
        text_area.pack(fill="both", expand=True)
        
        text_area.tag_config("minus", background="#4a1515", foreground="#ff8080")
        text_area.tag_config("plus", background="#154a15", foreground="#80ff80")
        text_area.tag_config("info", foreground="#888888")
        
        if block_type == "create":
            for line in create_content.splitlines():
                text_area.insert("end", f"+ {line}\n", "plus")
        else:
            for line in search_content.splitlines():
                text_area.insert("end", f"- {line}\n", "minus")
            text_area.insert("end", "=========================================\n", "info")
            for line in replace_content.splitlines():
                text_area.insert("end", f"+ {line}\n", "plus")
                
        text_area.config(state="disabled")
            
        # Cadre des boutons
        btn_frame = tk.Frame(diff_frame, bg="#1e1e1e")
        btn_frame.pack(fill="x")
        
        btn_apply = None
        btn_cancel = None
        
        # État local pour le suivi de ce bloc
        block_state = {"status": "invalid" if invalid else "pending"}
        
        # Label d'erreur dynamique (affiché initialement si invalide, mis à jour si échec d'application)
        error_status_label = tk.Label(btn_frame, text=f"⚠ {error_message}" if invalid else "", bg="#1e1e1e", fg="#ff5555", font=("Arial", 9, "bold"), wraplength=500, justify="left", anchor="w")
        if invalid:
            error_status_label.pack(fill="x", pady=(0, 5))
            
        # Label de statut visuel (ex: Appliqué, Annulé, Échoué)
        status_label = tk.Label(btn_frame, text="", bg="#1e1e1e", font=("Arial", 9, "bold"))
        status_label.pack(side="left", padx=10)
        
        def update_ui_for_status():
            status = block_state["status"]
            if status == "applied":
                status_label.config(text="✓ Appliqué", fg="#80ff80")
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text=f"✓ {action_title}", command=on_apply, state="disabled", bg="#03dac6", fg="black")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "cancelled":
                status_label.config(text="✗ Annulé", fg="#888888")
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text=f"✓ {action_title}", command=on_apply, state="disabled", bg="#03dac6", fg="black")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "failed":
                status_label.config(text="⚠ Échoué", fg="#ff5555")
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text="🔄 Réessayer", command=on_retry, state="normal", bg="#4a90e2", fg="white")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="normal")
            elif status in ("apply_pending", "retry_pending"):
                status_label.config(text="🔄 Analyse en cours...", fg="#4a90e2")
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(state="disabled")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "invalid":
                status_label.config(text="⚠ Invalide", fg="#ff5555")
            else:
                status_label.config(text="", fg="#e0e0e0")
        
        # Actions de modification asynchrones (Phase 3)
        def apply_block_sync(is_retry=False):
            state_str = "retry_pending" if is_retry else "apply_pending"
            block_state["status"] = state_str
            diff_frame.after(0, update_ui_for_status)
            
            success = False
            msg = ""
            try:
                if block_type == "create":
                    success, msg = self.editor.create_file(file_path, create_content, working_dir=self.files.working_dir)
                else:
                    from pathlib import Path
                    if not Path(file_path).is_absolute() and self.files.working_dir:
                        abs_path = (Path(self.files.working_dir) / file_path).resolve()
                    else:
                        abs_path = Path(file_path).resolve()
                    success, msg = self.editor.apply_edit(abs_path, search_content, replace_content)
            except Exception as ex:
                success = False
                msg = f"Erreur interne: {str(ex)}"
                
            def finalize_ui():
                prefix = "[Réessai] " if is_retry else ""
                self.append_chat("Système", f"{prefix}{msg}")
                if success:
                    block_state["status"] = "applied"
                    if change_id:
                        self.editor.update_change_state(self.files.working_dir, change_id, "APPLIED")
                    self.files.load_file(file_path)
                else:
                    block_state["status"] = "failed"
                    if change_id:
                        self.editor.update_change_state(self.files.working_dir, change_id, "FAILED", error_message=msg)
                    error_status_label.config(text=f"⚠ {msg}")
                    error_status_label.pack(fill="x", pady=(0, 5))
                update_ui_for_status()
                if on_state_change:
                    on_state_change()
                    
            diff_frame.after(0, finalize_ui)
            return success, msg
            
        def apply_block_async(is_retry=False):
            import threading
            threading.Thread(target=lambda: apply_block_sync(is_retry=is_retry), daemon=True).start()
            return True
            
        def on_apply():
            if block_state["status"] not in ("pending", "failed"):
                return False
            return apply_block_async(is_retry=False)
            
        def on_retry():
            if block_state["status"] != "failed":
                return False
            return apply_block_async(is_retry=True)
            
        def on_cancel():
            if block_state["status"] != "pending" and block_state["status"] != "failed":
                return
            block_state["status"] = "cancelled"
            if change_id:
                self.editor.update_change_state(self.files.working_dir, change_id, "CANCELLED")
            
            if btn_apply and btn_apply.winfo_exists():
                btn_apply.config(state="disabled")
            if btn_cancel and btn_cancel.winfo_exists():
                btn_cancel.config(state="disabled")
            if invalid:
                self.append_chat("Système", f"Signalement de '{file_path}' ignoré.")
                print(f"  [EDITOR ACTION] Signalement du patch invalide sur '{file_path}' ignoré par l'utilisateur.")
            else:
                self.append_chat("Système", f"Modification de '{file_path}' annulée.")
                print(f"  [EDITOR ACTION] Modification sur '{file_path}' annulée par l'utilisateur.")
            
            update_ui_for_status()
            if on_state_change:
                on_state_change()
            
        action_title = "Créer le fichier" if block_type == "create" else "Appliquer"
        
        if invalid:
            btn_cancel = tk.Button(btn_frame, text="✗ Ignorer", command=on_cancel, bg="#444444", fg="white", activebackground="#666666", relief="flat", font=("Arial", 9), padx=15, pady=5)
            btn_cancel.pack(side="left")
        else:
            btn_apply = tk.Button(btn_frame, text=f"✓ {action_title}", command=on_apply, bg="#03dac6", fg="black", activebackground="#018786", relief="flat", font=("Arial", 9, "bold"), padx=15, pady=5)
            btn_apply.pack(side="left", padx=(0, 10))
            
            btn_cancel = tk.Button(btn_frame, text="✗ Annuler", command=on_cancel, bg="#444444", fg="white", activebackground="#666666", relief="flat", font=("Arial", 9), padx=15, pady=5)
            btn_cancel.pack(side="left")
            
        # Initialiser l'état de l'UI
        update_ui_for_status()
        
        # Enregistrer le bloc dans pending_list s'il est fourni (inclut aussi les invalides avec leur statut actuel)
        if pending_list is not None:
            pending_list.append({
                "state": block_state,
                "apply": on_apply,
                "cancel": on_cancel,
                "apply_sync": apply_block_sync,
                "invalid": invalid
            })
            
        if parent_frame:
            diff_frame.pack(fill="x", pady=5)
        else:
            # Insertion en tant que fenêtre en ligne dans la chat_area
            self.chat_area.insert(tk.END, "\n")
            self.chat_area.window_create(tk.END, window=diff_frame)
            self.chat_area.insert(tk.END, "\n")
            
            self.chat_area.config(state='disabled')
            self.chat_area.yview(tk.END)

    def show_command_block(self, command, invalid=False, error_message="", parent_frame=None, pending_list=None, on_state_change=None):
        """
        Crée un cadre Tkinter contenant la commande proposée, des boutons interactifs,
        et une console de sortie en temps réel après approbation.
        """
        # Activer le chat pour insertion
        if not parent_frame:
            self.chat_area.config(state='normal')
        
        # Création du cadre principal de la Commande
        if parent_frame:
            cmd_frame = tk.Frame(parent_frame, bg="#1e1e1e", bd=0, padx=5, pady=5)
        else:
            cmd_frame = tk.Frame(self.chat_area, bg="#1e1e1e", highlightbackground="#333333", highlightthickness=1, bd=0, padx=10, pady=10)
        
        title_text = "🖥️ COMMANDE SYSTÈME PROPOSÉE"
        title = tk.Label(cmd_frame, text=title_text, bg="#1e1e1e", fg="#bb86fc", font=("Arial", 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 5))
        
        # Zone de texte montrant la commande
        cmd_text = tk.Text(cmd_frame, wrap=tk.WORD, font=("Consolas", 10), bg="#2d2d2d", fg="#e0e0e0", bd=0, height=2, width=70)
        cmd_text.insert(tk.END, command)
        cmd_text.config(state="disabled")
        cmd_text.pack(fill="x", pady=5)
        
        # Cadre pour les boutons d'approbation
        btn_frame = tk.Frame(cmd_frame, bg="#1e1e1e")
        btn_frame.pack(fill="x", pady=(5, 0))
        
        # Variables de boutons
        btn_run = None
        btn_refuse = None
        block_state = {"status": "invalid" if invalid else "pending"}
        
        # Label d'erreur si la commande est interdite ou le dossier de travail absent
        error_status_label = tk.Label(btn_frame, text=f"⚠ {error_message}" if invalid else "", bg="#1e1e1e", fg="#ff5555", font=("Arial", 9, "bold"), wraplength=500, justify="left", anchor="w")
        if invalid:
            error_status_label.pack(fill="x", pady=(0, 5))
            
        # Label de statut visuel (ex: Refusé, En cours..., Terminé (code 0))
        status_label = tk.Label(btn_frame, text="", bg="#1e1e1e", font=("Arial", 9, "bold"))
        status_label.pack(side="left", padx=10)

        # Console de sortie (affichée seulement lors de l'exécution)
        console_frame = tk.Frame(cmd_frame, bg="#1e1e1e")
        console_text = scrolledtext.ScrolledText(console_frame, wrap=tk.WORD, font=("Consolas", 9), bg="#181818", fg="#80ff80", bd=0, height=6, width=70)
        console_text.config(state="disabled")
        
        btn_stop = None
        current_pid = [None]  # mutable list wrapper pour stocker l'id de processus
        
        def update_ui_for_status():
            status = block_state["status"]
            if status == "running":
                status_label.config(text="● En cours...", fg="#03dac6")
                if btn_run and btn_run.winfo_exists():
                    btn_run.pack_forget()
                if btn_refuse and btn_refuse.winfo_exists():
                    btn_refuse.pack_forget()
                console_frame.pack(fill="both", expand=True, pady=5)
                console_text.pack(fill="both", expand=True, side="left")
                # Afficher le bouton Arrêter
                nonlocal btn_stop
                if not btn_stop:
                    btn_stop = tk.Button(btn_frame, text="⏹ Arrêter", command=on_stop, bg="#cf6679", fg="black", activebackground="#b00020", relief="flat", font=("Arial", 9, "bold"), padx=15, pady=5)
                    btn_stop.pack(side="right", padx=5)
            elif status == "finished":
                pass
            elif status == "cancelled":
                status_label.config(text="✗ Refusée", fg="#888888")
                if btn_run and btn_run.winfo_exists():
                    btn_run.config(state="disabled")
                if btn_refuse and btn_refuse.winfo_exists():
                    btn_refuse.config(state="disabled")
            elif status == "invalid":
                status_label.config(text="⚠ Bloquée (Sécurité)", fg="#ff5555")
                if btn_run and btn_run.winfo_exists():
                    btn_run.pack_forget()
                if btn_refuse and btn_refuse.winfo_exists():
                    btn_refuse.config(state="disabled")

        def append_console_output(text):
            # Exécution thread-safe dans le thread Tkinter
            self.root.after(0, lambda: _safe_append_console(text))

        def _safe_append_console(text):
            if console_text.winfo_exists():
                console_text.config(state="normal")
                console_text.insert(tk.END, text)
                console_text.config(state="disabled")
                console_text.yview(tk.END)

        def on_run():
            if block_state["status"] not in ("pending", "failed"):
                return False
                
            block_state["status"] = "running"
            update_ui_for_status()
            if on_state_change:
                on_state_change()
                
            # Log de début d'exécution dans le chat utilisateur
            self.append_chat("Système", f"Début de l'exécution de la commande : {command}")

            def output_callback(chunk):
                append_console_output(chunk)

            def completion_callback(return_code, stdout, stderr, is_cancelled):
                # Enregistrer le résultat dans l'historique du LLM
                self.ctrl.inject_execution_result_to_history(command, return_code, stdout, stderr, is_cancelled)
                
                # Mettre à jour l'UI sur le thread principal
                def finalize_ui():
                    if is_cancelled:
                        block_state["status"] = "finished"
                        status_label.config(text="⏹ Arrêté", fg="#ff8080")
                        self.append_chat("Système", f"Commande arrêtée par l'utilisateur.")
                    elif return_code == 0:
                        block_state["status"] = "finished"
                        status_label.config(text="✓ Succès", fg="#80ff80")
                        self.append_chat("Système", f"Commande exécutée avec succès (code 0).")
                    else:
                        block_state["status"] = "finished"
                        status_label.config(text=f"✗ Échec (code {return_code})", fg="#ff5555")
                        self.append_chat("Système", f"La commande a échoué (code {return_code}).")

                    if btn_stop and btn_stop.winfo_exists():
                        btn_stop.pack_forget()
                    
                self.root.after(0, finalize_ui)

            pid = self.ctrl.command_runner.execute_async(
                command,
                self.files.working_dir,
                output_callback,
                completion_callback
            )
            current_pid[0] = pid
            return pid is not None

        def on_stop():
            if current_pid[0] is not None:
                self.ctrl.command_runner.stop_process(current_pid[0])
                if btn_stop and btn_stop.winfo_exists():
                    btn_stop.config(state="disabled")

        def on_refuse():
            if block_state["status"] != "pending":
                return
            block_state["status"] = "cancelled"
            update_ui_for_status()
            self.append_chat("Système", f"Exécution de la commande refusée.")
            if on_state_change:
                on_state_change()

        # Configurer les boutons
        if invalid:
            btn_refuse = tk.Button(btn_frame, text="✗ Ignorer", command=on_refuse, bg="#444444", fg="white", activebackground="#666666", relief="flat", font=("Arial", 9), padx=15, pady=5)
            btn_refuse.pack(side="left")
        else:
            btn_run = tk.Button(btn_frame, text="✓ Exécuter", command=on_run, bg="#03dac6", fg="black", activebackground="#018786", relief="flat", font=("Arial", 9, "bold"), padx=15, pady=5)
            btn_run.pack(side="left", padx=(0, 10))
            
            btn_refuse = tk.Button(btn_frame, text="✗ Refuser", command=on_refuse, bg="#444444", fg="white", activebackground="#666666", relief="flat", font=("Arial", 9), padx=15, pady=5)
            btn_refuse.pack(side="left")

        update_ui_for_status()

        if pending_list is not None:
            pending_list.append({
                "state": block_state,
                "apply": on_run,
                "cancel": on_refuse,
                "invalid": invalid
            })

        if parent_frame:
            cmd_frame.pack(fill="x", pady=5)
        else:
            self.chat_area.insert(tk.END, "\n")
            self.chat_area.window_create(tk.END, window=cmd_frame)
            self.chat_area.insert(tk.END, "\n")
            
            self.chat_area.config(state='disabled')
            self.chat_area.yview(tk.END)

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
        dialog.geometry("480x450")
        dialog.configure(bg="#1e1e1e")
        dialog.transient(self.root)
        dialog.grab_set()

        # Rendre le dialogue centré par rapport à la fenêtre parente
        dialog.geometry(f"+{self.root.winfo_x() + 50}+{self.root.winfo_y() + 50}")

        # Fonction locale de navigation de dossier
        def browse_directory(entry_widget, title):
            directory = filedialog.askdirectory(parent=dialog, title=title)
            if directory:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, os.path.normpath(directory))

        # Labels et Entrées
        tk.Label(dialog, text="⚙️ CONFIGURATION STABLE DIFFUSION", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 11, "bold")).pack(pady=(15, 15))

        # URL API
        tk.Label(dialog, text="URL API de Stable Diffusion (ex: http://127.0.0.1:7860) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        api_entry = tk.Entry(dialog, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        api_entry.pack(fill="x", padx=20, pady=(5, 10))
        api_entry.insert(0, self.ctrl.image_manager.settings.api_url)

        # Dossier Installation
        tk.Label(dialog, text="Dossier d'installation Stable Diffusion (optionnel) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        install_frame = tk.Frame(dialog, bg="#1e1e1e")
        install_frame.pack(fill="x", padx=20, pady=(5, 10))
        install_entry = tk.Entry(install_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        install_entry.pack(side="left", fill="x", expand=True)
        install_btn = tk.Button(install_frame, text="📁", command=lambda: browse_directory(install_entry, "Sélectionner le dossier d'installation"), bg="#3c3c3c", fg="white", activebackground="#555555", relief="flat", padx=8)
        install_btn.pack(side="right", padx=(5, 0))
        install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)

        # Dossier Checkpoints
        tk.Label(dialog, text="Dossier des checkpoints Stable Diffusion (optionnel) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        checkpoints_frame = tk.Frame(dialog, bg="#1e1e1e")
        checkpoints_frame.pack(fill="x", padx=20, pady=(5, 10))
        checkpoints_entry = tk.Entry(checkpoints_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        checkpoints_entry.pack(side="left", fill="x", expand=True)
        checkpoints_btn = tk.Button(checkpoints_frame, text="📁", command=lambda: browse_directory(checkpoints_entry, "Sélectionner le dossier des checkpoints"), bg="#3c3c3c", fg="white", activebackground="#555555", relief="flat", padx=8)
        checkpoints_btn.pack(side="right", padx=(5, 0))
        checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)

        # Dossier d'enregistrement des images générées
        tk.Label(dialog, text="Dossier d'enregistrement des images générées (optionnel) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        output_frame = tk.Frame(dialog, bg="#1e1e1e")
        output_frame.pack(fill="x", padx=20, pady=(5, 10))
        output_entry = tk.Entry(output_frame, bg="#333333", fg="white", insertbackground="white", relief="flat", bd=5)
        output_entry.pack(side="left", fill="x", expand=True)
        output_btn = tk.Button(output_frame, text="📁", command=lambda: browse_directory(output_entry, "Sélectionner le dossier d'enregistrement des images"), bg="#3c3c3c", fg="white", activebackground="#555555", relief="flat", padx=8)
        output_btn.pack(side="right", padx=(5, 0))
        output_entry.insert(0, self.ctrl.image_manager.settings.output_dir)

        # Boutons Sauvegarder et Fermer
        btn_frame = tk.Frame(dialog, bg="#1e1e1e")
        btn_frame.pack(fill="x", padx=20, pady=(15, 0))

        def save():
            self.ctrl.image_manager.settings.set_api_url(api_entry.get())
            self.ctrl.image_manager.settings.set_install_dir(install_entry.get())
            self.ctrl.image_manager.settings.set_checkpoints_dir(checkpoints_entry.get())
            self.ctrl.image_manager.settings.set_output_dir(output_entry.get())
            
            # Recalculer l'affichage dans le formulaire
            install_entry.delete(0, tk.END)
            install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)
            checkpoints_entry.delete(0, tk.END)
            checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)
            output_entry.delete(0, tk.END)
            output_entry.insert(0, self.ctrl.image_manager.settings.output_dir)
            
            # Relancer le scan des checkpoints dans un thread
            threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()
            
            messagebox.showinfo("Succès", "Configuration sauvegardée avec succès !", parent=dialog)
            dialog.destroy()

        save_btn = tk.Button(btn_frame, text="✓ Enregistrer", command=save, bg="#03dac6", fg="black", activebackground="#018786", relief="flat", padx=15, pady=5)
        save_btn.pack(side="left")

        cancel_btn = tk.Button(btn_frame, text="Annuler", command=dialog.destroy, bg="#444444", fg="white", activebackground="#666666", relief="flat", padx=15, pady=5)
        cancel_btn.pack(side="right")

    def show_context_settings_dialog(self):
        """Affiche une boîte de dialogue pour configurer la mémoire et la taille du contexte."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Réglages de l'application")
        dialog.geometry("450x640")
        dialog.configure(bg="#1e1e1e")
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Centrer par rapport à la fenêtre parente
        dialog.geometry(f"+{self.root.winfo_x() + 100}+{self.root.winfo_y() + 100}")

        # Titre
        tk.Label(dialog, text="⚙️ CONFIGURATION DES PARAMÈTRES", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 11, "bold")).pack(pady=(15, 15))

        # Slider de taille de contexte
        tk.Label(dialog, text="Nombre de messages récents envoyés mot à mot (contexte chronologique) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w").pack(fill="x", padx=20)
        
        current_size = self.ctrl.settings.get_setting("history_context_size", DEFAULT_HISTORY_CONTEXT_SIZE)
        
        scale = tk.Scale(
            dialog,
            from_=2,
            to=40,
            orient="horizontal",
            bg="#1e1e1e",
            fg="#e0e0e0",
            troughcolor="#333333",
            activebackground="#03dac6",
            highlightthickness=0,
            bd=0,
            showvalue=True
        )
        scale.pack(fill="x", padx=20, pady=(5, 15))
        scale.set(current_size)

        # Case à cocher pour le tampon de contexte compressé
        current_enable = self.ctrl.settings.get_setting("enable_compressed_context", DEFAULT_ENABLE_COMPRESSED_CONTEXT)
        enable_var = tk.BooleanVar(value=current_enable)
        
        chk = tk.Checkbutton(
            dialog,
            text="Activer la compression sémantique du contexte (Mémoire Roulante)",
            variable=enable_var,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white",
            relief="flat",
            bd=0
        )
        chk.pack(anchor="w", padx=20, pady=(0, 10))

        # Case à cocher pour le démarrage/arrêt automatique d'Ollama
        current_auto_ollama = self.ctrl.settings.get_setting("enable_auto_ollama", True)
        auto_ollama_var = tk.BooleanVar(value=current_auto_ollama)
        
        chk_ollama = tk.Checkbutton(
            dialog,
            text="Gérer automatiquement le démarrage/arrêt d'Ollama",
            variable=auto_ollama_var,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white",
            relief="flat",
            bd=0
        )
        chk_ollama.pack(anchor="w", padx=20, pady=(0, 10))

        # Choix de la taille du contexte Ollama en tokens
        from config import DEFAULT_MODEL_CONTEXT_SIZE
        current_model_ctx = self.ctrl.settings.get_setting("model_context_size", DEFAULT_MODEL_CONTEXT_SIZE)
        
        ctx_label = tk.Label(dialog, text="Fenêtre de contexte Ollama active (tokens) :", bg="#1e1e1e", fg="#e0e0e0", anchor="w")
        ctx_label.pack(fill="x", padx=20, pady=(5, 0))
        
        ctx_options = [2048, 4096, 8192, 16384, 32768, 65536]
        ctx_var = tk.IntVar(value=current_model_ctx)
        
        if current_model_ctx not in ctx_options:
            ctx_options.append(current_model_ctx)
            ctx_options.sort()
            
        ctx_menu = tk.OptionMenu(dialog, ctx_var, *ctx_options)
        ctx_menu.configure(bg="#333333", fg="white", activebackground="#444444", activeforeground="white", relief="flat", highlightthickness=0, bd=0)
        ctx_menu["menu"].configure(bg="#333333", fg="white", activebackground="#03dac6", activeforeground="black")
        ctx_menu.pack(anchor="w", padx=20, pady=(5, 15))

        # Section STT (Dictée vocale)
        tk.Label(dialog, text="🎙️ DICTÉE VOCALE (STT) :", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 9, "bold")).pack(anchor="w", padx=20, pady=(5, 5))
        
        current_stt_model = self.ctrl.settings.get_setting("stt_model", "tiny")
        stt_var = tk.StringVar(value=current_stt_model)
        
        def on_stt_change():
            selected = stt_var.get()
            if selected in ["small", "medium", "large-v3"]:
                if self.stt_manager and not self.stt_manager.is_model_installed(selected):
                    sizes = {"small": "~460 Mo", "medium": "~1.5 Go", "large-v3": "~3 Go"}
                    size_str = sizes.get(selected, "inconnue")
                    ans = messagebox.askyesno(
                        "Téléchargement requis",
                        f"Le modèle '{selected}' ({size_str}) n'est pas installé localement.\n"
                        "Voulez-vous le télécharger et l'installer automatiquement ?\n"
                        "Cela peut prendre plusieurs minutes selon votre connexion Internet.",
                        parent=dialog
                    )
                    if ans:
                        # Créer une fenêtre modale de chargement
                        progress_win = tk.Toplevel(dialog)
                        progress_win.title("Téléchargement")
                        progress_win.geometry("320x130")
                        progress_win.configure(bg="#1e1e1e")
                        progress_win.transient(dialog)
                        progress_win.grab_set()
                        progress_win.geometry(f"+{dialog.winfo_x() + 65}+{dialog.winfo_y() + 120}")
                        progress_win.protocol("WM_DELETE_WINDOW", lambda: None)  # Désactiver la fermeture manuelle
                        
                        tk.Label(
                            progress_win,
                            text="📥 Téléchargement du modèle de dictée...",
                            bg="#1e1e1e",
                            fg="white",
                            font=("Arial", 10, "bold")
                        ).pack(pady=(25, 10))
                        
                        tk.Label(
                            progress_win,
                            text="Veuillez patienter, cela peut prendre un moment...",
                            bg="#1e1e1e",
                            fg="#888888",
                            font=("Arial", 8, "italic")
                        ).pack(pady=(0, 10))
                        
                        def complete():
                            dialog.after(0, lambda: [
                                progress_win.destroy(),
                                messagebox.showinfo("Succès", f"Modèle de dictée '{selected}' installé avec succès !", parent=dialog)
                            ])
                            
                        def error(err):
                            dialog.after(0, lambda: [
                                progress_win.destroy(),
                                messagebox.showerror("Erreur", f"Échec du téléchargement :\n{err}", parent=dialog),
                                stt_var.set("tiny")  # Revenir à tiny
                            ])
                            
                        self.stt_manager.download_model(selected, on_complete=complete, on_error=error)
                    else:
                        stt_var.set("tiny")
        
        r_tiny = tk.Radiobutton(
            dialog,
            text="Standard (tiny - rapide et léger)",
            variable=stt_var,
            value="tiny",
            command=on_stt_change,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white"
        )
        r_tiny.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_small = tk.Radiobutton(
            dialog,
            text="Amélioré (small - plus précis, recommandé pour le Québec)",
            variable=stt_var,
            value="small",
            command=on_stt_change,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white"
        )
        r_small.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_medium = tk.Radiobutton(
            dialog,
            text="Très précis (medium - ~1.5 Go, excellent pour le français/Québec)",
            variable=stt_var,
            value="medium",
            command=on_stt_change,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white"
        )
        r_medium.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_large = tk.Radiobutton(
            dialog,
            text="Précision maximale (large-v3 - ~3 Go, très lent sur processeur standard)",
            variable=stt_var,
            value="large-v3",
            command=on_stt_change,
            bg="#1e1e1e",
            fg="#e0e0e0",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="white"
        )
        r_large.pack(anchor="w", padx=20, pady=(2, 15))

        # Section TTS (Synthèse vocale)
        tk.Label(dialog, text="🔊 SYNTHÈSE VOCALE (TTS) :", bg="#1e1e1e", fg="#bb86fc", font=("Arial", 9, "bold")).pack(anchor="w", padx=20, pady=(5, 5))
        
        # Obtenir la voix sélectionnée ou par défaut
        current_voice = self.ctrl.settings.get_setting("selected_tts_voice", "fr_FR-upmc-medium")
        tts_var = tk.StringVar(value=current_voice)
        
        has_tts_deps = self.tts_manager.has_deps if self.tts_manager else False
        
        tts_frame = tk.Frame(dialog, bg="#1e1e1e")
        tts_frame.pack(fill="x", padx=20, pady=(0, 10))
        
        if not has_tts_deps:
            warn_lbl = tk.Label(tts_frame, text="⚠️ Dépendances de synthèse vocale manquantes.\n(sounddevice, numpy, piper-tts)", bg="#1e1e1e", fg="#ffb74d", justify="left", anchor="w")
            warn_lbl.pack(anchor="w", pady=(0, 5))
            
            def install_from_dialog():
                dialog.destroy()
                self.install_tts_dependencies()
                
            inst_btn = tk.Button(tts_frame, text="📥 Installer les dépendances", command=install_from_dialog, bg="#bb86fc", fg="black", activebackground="#c79cfd", relief="flat", padx=10, pady=3)
            inst_btn.pack(anchor="w")
        else:
            voice_options = {voice_id: info["name"] for voice_id, info in self.tts_manager.PIPER_VOICES.items()}
            
            desc_lbl = tk.Label(tts_frame, text="", bg="#1e1e1e", fg="#888888", font=("Arial", 8, "italic"), justify="left", anchor="w", wraplength=400)
            
            def update_tts_desc(*args):
                vid = tts_var.get()
                info = self.tts_manager.PIPER_VOICES.get(vid)
                if info:
                    installed = vid in self.tts_manager.get_voices()
                    inst_str = " (Installée)" if installed else " (Non installée)"
                    desc_lbl.config(text=f"Sexe : {info['gender']} | Qualité : {info['realism']} | Taille : {info['size']}{inst_str}\n{info['description']}")
            
            tts_var.trace_add("write", update_tts_desc)
            
            voice_menu = tk.OptionMenu(tts_frame, tts_var, *voice_options.keys(), command=lambda vid: self.select_voice_from_settings(vid, dialog, tts_var))
            voice_menu.configure(bg="#333333", fg="white", activebackground="#444444", activeforeground="white", relief="flat", highlightthickness=0, bd=0)
            voice_menu["menu"].configure(bg="#333333", fg="white", activebackground="#03dac6", activeforeground="black")
            
            # Remplacer les identifiants techniques par les libellés conviviaux
            menu_widget = voice_menu.nametowidget(voice_menu.cget("menu"))
            menu_widget.delete(0, "end")
            for voice_id, name in voice_options.items():
                installed = voice_id in self.tts_manager.get_voices()
                inst_suffix = "" if installed else " [Non installé]"
                menu_widget.add_command(label=f"{name}{inst_suffix}", command=tk._setit(tts_var, voice_id, lambda vid=voice_id: self.select_voice_from_settings(vid, dialog, tts_var)))
                
            voice_menu.pack(anchor="w", pady=(0, 5))
            desc_lbl.pack(fill="x", anchor="w", pady=(2, 0))
            
            update_tts_desc()

        # Boutons Sauvegarder et Fermer
        btn_frame = tk.Frame(dialog, bg="#1e1e1e")
        btn_frame.pack(fill="x", padx=20, pady=(10, 0))

        def save():
            self.ctrl.settings.set_setting("history_context_size", int(scale.get()))
            self.ctrl.settings.set_setting("enable_compressed_context", enable_var.get())
            self.ctrl.settings.set_setting("enable_auto_ollama", auto_ollama_var.get())
            self.ctrl.settings.set_setting("model_context_size", int(ctx_var.get()))
            
            # Gérer le changement de modèle STT
            old_stt_model = self.ctrl.settings.get_setting("stt_model", "tiny")
            new_stt_model = stt_var.get()
            if old_stt_model != new_stt_model:
                self.ctrl.settings.set_setting("stt_model", new_stt_model)
                if self.stt_manager:
                    # Mettre à jour visuellement le bouton micro de la GUI
                    self.mic_button.config(text="🔄", state="disabled")
                    self.stt_manager.change_model(new_stt_model)
            
            # Gérer le changement de voix TTS
            if has_tts_deps:
                new_voice = tts_var.get()
                old_voice = self.ctrl.settings.get_setting("selected_tts_voice", "fr_FR-upmc-medium")
                if new_voice != old_voice:
                    if new_voice in self.tts_manager.get_voices():
                        self.tts_manager.load_voice(new_voice)
                        self.ctrl.settings.set_setting("selected_tts_voice", new_voice)
                    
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
            self.sd_generate_button.config(text="🖼️ Générer une Image", bg="#333333", fg="white")
            self.append_chat("Système", "[🎨 MODE IMAGE DÉSACTIVÉ] Retour au mode discussion standard.")
        else:
            # 1. Démarrer la session dans le contrôleur principal (MVC)
            self.ctrl.start_image_session()
            
            # 2. Mettre à jour visuellement le bouton et notifier l'utilisateur dans le chat
            self.sd_generate_button.config(text="🎨 Mode Image Actif", bg="#bb86fc", fg="black")
            self.append_chat("Système", "[🎨 MODE IMAGE ACTIVÉ] Décrivez l'image que vous souhaitez générer ci-dessous. (ex: 'Un petit chat astronaute'). Réappuyez sur ce bouton pour désactiver le mode.")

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

    def copy_logs_to_clipboard(self):
        """Récupère et formate les logs & traces, puis les copie dans le presse-papiers."""
        try:
            # 1. Récupération des contenus textuels
            chat_text = self.chat_area.get("1.0", tk.END)
            sys_trace_text = self.sys_trace_text_area.get("1.0", tk.END)
            model_trace_text = self.trace_text_area.get("1.0", tk.END)
            
            # Combinaison des deux traces
            combined_trace = f"=== TRACE SYSTEME & CONTEXTE ===\n{sys_trace_text}\n=== TRACE REFLEXION MODELE ===\n{model_trace_text}"
            
            # 2. Récupération des informations de diagnostic
            active_model = getattr(self.engine, "model", None)
            working_dir = getattr(self.files, "working_dir", None)
            current_file = getattr(self.files, "current_file_path", None)
            
            # 3. Formatage de l'export via le service
            export_content = debug_export_service.generate_export_content(
                chat_text=chat_text,
                trace_text=combined_trace,
                active_model=active_model,
                working_dir=working_dir,
                current_file=current_file
            )
            
            # 4. Copie dans le presse-papiers Tkinter
            self.root.clipboard_clear()
            self.root.clipboard_append(export_content)
            
            # 5. Indication visuelle temporaire dans la barre de statut
            self.update_status("Logs & traces copiés dans le presse-papiers !", active=True)
            self.root.after(3000, lambda: self.update_status("Prêt", active=False))
        except Exception as e:
            print(f"[ERREUR] Échec de la copie des logs : {e}")
            self.update_status("Erreur lors de la copie des logs !", active=True)
            self.root.after(3000, lambda: self.update_status("Prêt", active=False))

    def on_close(self):
        """Restaure proprement les flux d'origine à la fermeture de la fenêtre."""
        if self.live_voice_session is not None:
            self.close_after_live_voice = True
            self._stop_live_voice()
            return
        try:
            debug_export_service.restore_terminal_capture()
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()
