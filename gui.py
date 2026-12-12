import tkinter as tk
from tkinter import scrolledtext, messagebox, filedialog
from queue import Empty, Queue
import threading
import os
from PIL import Image, ImageTk
from stt_manager import STTManager
from tts_manager import TTSManager
from avatar_3d import Avatar3D
from avatar_gestures import reaction_for
from time import monotonic
from agent_controller import AgentController
from app_data import OUTPUT_IMAGES, storage
from live_voice import LiveVoiceSession
from model_loading import ModelLoading
from settings_manager import ConversationPreferences
import debug_export_service
from config import (
    DEFAULT_ENABLE_COMPRESSED_CONTEXT, DEFAULT_HISTORY_CONTEXT_SIZE,
    DEFAULT_MODEL_CONTEXT_SIZE, DEFAULT_MODEL_NAME, log_diagnostic,
)
from ui import neon_theme as neon
from ui.scroll_panel import ScrollPanel
from ui.speech_language import SpeechLanguagePicker


class ConfirmVisionRiskDialog(tk.Toplevel):
    def __init__(self, parent, model_name, model_size_str, gpu_vram_str):
        super().__init__(parent)
        self.title("⚠️ Avertissement de performance")
        self.resizable(False, False)
        self.configure(bg=neon.PANEL)
        self.result = False
        self.dont_warn_again = False
        
        self.transient(parent)

        label_text = (
            "La taille estimée du modèle est supérieure à la VRAM détectée. "
            "L'analyse d'image pourrait être très lente, échouer, ou faire travailler "
            "fortement votre ordinateur.\n\n"
            f"Modèle actif : {model_name}\n"
            f"Taille estimée du modèle : {model_size_str} Go\n"
            f"VRAM détectée : {gpu_vram_str} Go"
        )
        
        lbl = tk.Label(self, text=label_text, justify="left", bg=neon.PANEL, fg=neon.TEXT, wraplength=410, font=(neon.FONT, 10))
        lbl.pack(padx=20, pady=(20, 10), fill="both", expand=True)
        
        self.var_dont_warn = tk.BooleanVar()
        chk = tk.Checkbutton(
            self, 
            text="Ne plus m'avertir pour ce modèle pendant cette session", 
            variable=self.var_dont_warn,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT,
            font=(neon.FONT, 9),
            wraplength=410,
            justify="left",
        )
        chk.pack(padx=20, pady=5, anchor="w")
        
        btn_frame = tk.Frame(self, bg=neon.PANEL)
        btn_frame.pack(padx=20, pady=(10, 20), fill="x")
        
        btn_yes = neon.Button(btn_frame, text="Continuer", width=12, command=self.on_yes, tone="violet")
        btn_yes.pack(side="right", padx=(10, 0))
        
        btn_no = neon.Button(btn_frame, text="Annuler", width=12, command=self.on_no, tone="red")
        btn_no.pack(side="right")
        
        neon.place_dialog(self, parent, width=450)
        self.grab_set()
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
        self.pending = None
        widget.bind("<Enter>", self.schedule_tip, add="+")
        widget.bind("<Leave>", self.hide_tip, add="+")
        widget.bind("<Destroy>", self.hide_tip, add="+")

    def schedule_tip(self, event=None):
        if self.pending is None:
            self.pending = self.widget.after(420, self.show_tip)

    def show_tip(self, event=None):
        self.pending = None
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
            background=neon.PANEL,
            foreground=neon.TEXT,
            bd=0,
            highlightbackground=neon.BORDER,
            highlightthickness=1,
            font=(neon.FONT, 9, "normal"),
            padx=8,
            pady=4,
        )
        label.pack()

    def hide_tip(self, event=None):
        if self.pending is not None:
            self.widget.after_cancel(self.pending)
            self.pending = None
        tw = self.tip_window
        self.tip_window = None
        if tw:
            tw.destroy()


class AnnaGUI:
    def __init__(self, engine=None, memory=None, checker_results=None):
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
        model_name = self.engine.model
        model_name = model_name.strip() if isinstance(model_name, str) else ""
        model_name = model_name or DEFAULT_MODEL_NAME
        if ":" not in model_name.rsplit("/", 1)[-1]:
            model_name += ":latest"
        self.engine.model = self.router.model = model_name
        self.engine.keep_alive_options["keep_alive"] = -1
        self.router.keep_alive_options = self.engine.keep_alive_options
        self.model_loading = ModelLoading(self.engine, self.ctrl.conversation)
        self._installed_models = []
        self._model_list_results = Queue()
        self._model_list_pending = False
        self._allow_model_fallback = True
        self._status = ("Prêt", False)
        self._last_model_state = self.model_loading.state
        self._model_poll_job = None
        self._send_when_model_ready = False
        self.ignored_models_this_session = set()
        self.moving_data = False
        
        # Fenêtre principale
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("ANNA - IA Locale")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        neon.install(self.root)

        # Initialisation STT & TTS
        disabled_features = checker_results.get("disabled_features", []) if checker_results else []
        
        if "stt" not in disabled_features:
            try:
                stt_model = self.ctrl.settings.get_setting("stt_model", "tiny")
                self.stt_manager = STTManager(
                    model_name=stt_model,
                    on_model_ready=self._on_stt_ready,
                    on_model_error=self._on_stt_error,
                    get_preferred_language=self.ctrl.settings.get_preferred_speech_language,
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
                # TTSManager a déjà chargé la voix par défaut.
                if (saved_voice and saved_voice != self.tts_manager.current_voice_name
                        and saved_voice in self.tts_manager.PIPER_VOICES
                        and saved_voice in self.tts_manager.get_voices()):
                    self.tts_manager.load_voice(saved_voice)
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

        self._build_header()
        self.main_container = tk.Frame(self.root, bg=neon.BACKGROUND)
        self.main_container.pack(expand=True, fill="both", padx=16, pady=(0, 14))
        self.main_container.grid_columnconfigure(1, weight=1)
        self.main_container.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_workspace()
        self._request_model_load(self.engine.model)
        self._start_model_discovery()
        self._size_main_window()

        # Message de bienvenue
        self.append_chat("Système", "Bienvenue ! Clique sur le bouton '?' ou tape /help pour l'aide.")
        if not storage.writable:
            self.append_chat("Système", "Ouvre les réglages ⚙ pour déplacer tes données hors du dossier du code et retrouver tes souvenirs.")
        elif storage.cleanup_pending:
            self.append_chat("Système", "Le nouveau dossier de données est actif. Termine le nettoyage des anciens fichiers dans les réglages ⚙.")

        # Lancement de la détection asynchrone des checkpoints Stable Diffusion
        threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()

        # Configuration finale selon l'état des dépendances
        if not self.stt_manager:
            self.mic_button.set_icon("mic")
            self.mic_tip.text = "Dictée vocale indisponible"
        if not self.tts_manager or not self.tts_manager.has_deps:
            self.tts_button.config(text="Voix (Off)")
            self.tts_button.set_tone("amber")
        if checker_results and "sd" in checker_results.get("disabled_features", []):
            self.sd_generate_button.config(text="Génération indisponible", state="disabled")

        # Affichage des alertes système
        if checker_results and checker_results.get("user_messages"):
            for msg in checker_results["user_messages"]:
                self.append_chat("Système", msg)

        # Lancement de la vérification automatique des mises à jour en tâche de fond (respecte la limite des 24h)
        threading.Thread(target=self._check_for_updates_bg, args=(False,), daemon=True).start()

        self.update_project_ui()

    def _build_header(self):
        self.header = tk.Frame(self.root, bg=neon.BACKGROUND)
        self.header.pack(fill="x", padx=16, pady=(12, 12))
        brand = tk.Frame(self.header, bg=neon.BACKGROUND)
        brand.pack(fill="x", pady=(0, 9))

        mark = tk.Canvas(brand, width=34, height=34, bg=neon.BACKGROUND, highlightthickness=0)
        mark.create_polygon(10, 3, 30, 3, 30, 24, 23, 31, 3, 31, 3, 10,
                            fill="#14233c", outline=neon.BORDER)
        mark.create_line(3, 12, 3, 10, 10, 3, 17, 3, fill=neon.BLUE, width=2)
        mark.create_line(30, 21, 30, 24, 23, 31, 17, 31, fill=neon.RED, width=2)
        mark.create_line(10, 23, 16, 10, 22, 23, fill=neon.TEXT, width=2)
        mark.create_line(12, 19, 20, 19, fill=neon.BLUE, width=2)
        mark.pack(side="left", padx=(0, 10))

        tk.Label(brand, text="ANNA", font=("Bahnschrift", 23, "bold"),
                 bg=neon.BACKGROUND, fg=neon.TEXT).pack(side="left")
        tk.Label(brand, text="IA LOCALE", font=(neon.MONO, 9, "bold"),
                 bg=neon.BACKGROUND, fg=neon.BLUE).pack(side="left", padx=(12, 0), pady=(4, 0))

        # Filet bicolore inspiré des bordures des bornes d'arcade.
        rule = tk.Frame(self.header, bg=neon.BORDER, height=2)
        rule.pack(fill="x")
        tk.Frame(rule, bg=neon.BLUE, width=202, height=2).pack(side="left")
        tk.Frame(rule, bg=neon.RED, width=84, height=2).pack(side="right")

    def _build_sidebar(self):
        # Zone gauche : avatar, voix, volume, modèle, génération d'images et projet.
        scaling = float(self.root.tk.call("tk", "scaling"))
        self.sidebar_width = max(236, round(187 * scaling))
        self.left_panel = tk.Frame(self.main_container, bg=neon.BACKGROUND, width=self.sidebar_width)
        self.left_panel.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        self.left_panel.pack_propagate(False)

        self.avatar_size = self.sidebar_width
        self.avatar_source = None
        self.left_frame = tk.Frame(
            self.left_panel, bg=neon.PANEL, width=self.avatar_size, height=self.avatar_size,
            highlightbackground="#3b6e9e", highlightthickness=1,
        )
        self.left_frame.pack(side="top", anchor="center", pady=(0, 7))
        self.left_frame.pack_propagate(False)

        self.avatar_label = tk.Label(self.left_frame, text="Avatar Anna", bg=neon.PANEL,
                                     fg=neon.MUTED, font=(neon.FONT, 10), bd=0)
        self.avatar_label.place(relx=0.5, rely=0.5, anchor="center")
        self.avatar_player = None
        self.avatar_job = None
        self.avatar_emotion = "neutral"
        self.load_avatar()

        self.sidebar_controls = tk.Frame(self.left_panel, bg=neon.BACKGROUND)
        self.sidebar_controls.pack(fill="x")

        # Bouton TTS (Speaker) sous le cadre de l'avatar.
        voice_row = tk.Frame(self.sidebar_controls, bg=neon.BACKGROUND)
        voice_row.pack(fill="x", pady=(0, 7))
        self.tts_button = neon.Button(voice_row, text="Voix", icon="speaker",
                                      command=self.show_voice_menu, compact=True)
        self.tts_button.pack(side="left", fill="x", expand=True)
        self.avatar_button = neon.Button(voice_row, text="2D", width=5, compact=True,
                                         command=self._choose_avatar)
        self.avatar_button.pack(side="right", padx=(6, 0))
        self.avatar_tip = ToolTip(self.avatar_button, "Choisir l’avatar 2D ou 3D")
        if self.settings.get_setting("avatar_mode", "3D") == "3D":
            self._set_avatar_mode("3D")

        self.volume_frame = self._sidebar_card()
        self.volume_label = tk.Label(self.volume_frame, text="Volume : 50%", bg=neon.PANEL,
                                     fg=neon.TEXT, font=(neon.FONT, 9, "bold"))
        self.volume_label.pack(anchor="w")

        # Glissière de contrôle du volume (tk.Scale).
        self.volume_scale = tk.Scale(
            self.volume_frame, from_=0, to=100, orient="horizontal", length=1, width=10,
            sliderlength=20, sliderrelief="flat", bg=neon.BLUE, troughcolor=neon.BORDER,
            activebackground="#a7ebff", highlightthickness=0, bd=0, showvalue=False,
            command=self.update_volume,
        )
        self.volume_scale.pack(fill="x", pady=(3, 0))
        self.volume_scale.set(50)  # Correspond au volume 0.5 par défaut

        self.model_frame = self._sidebar_card()
        self.model_label = tk.Label(self.model_frame, text="Modèle", bg=neon.PANEL,
                                    fg=neon.TEXT, font=(neon.FONT, 9, "bold"))
        self.model_label.pack(anchor="w")
        self.model_var = tk.StringVar(self.root, value=self.engine.model)
        self.model_dropdown = neon.OptionMenu(self.model_frame, self.model_var, self.engine.model)
        self.model_dropdown.pack(fill="x", pady=(3, 0))

        self.sd_frame = self._sidebar_card()
        self.sd_header = tk.Frame(self.sd_frame, bg=neon.PANEL)
        self.sd_header.pack(fill="x")
        self.sd_label = tk.Label(self.sd_header, text="Stable Diffusion", bg=neon.PANEL,
                                 fg=neon.TEXT, font=(neon.FONT, 9, "bold"))
        self.sd_label.pack(side="left")

        self.sd_setup_button = neon.Button(self.sd_header, icon="settings", compact=True,
                                           command=self.show_sd_settings_dialog)
        self.sd_setup_button.pack(side="right")
        ToolTip(self.sd_setup_button, "Configurer Stable Diffusion")

        self.sd_checkpoint_var = tk.StringVar(self.root, value="Chargement…")
        self.sd_checkpoint_dropdown = neon.OptionMenu(self.sd_frame, self.sd_checkpoint_var, "Chargement…")
        self.sd_checkpoint_dropdown.pack(fill="x", pady=(2, 4))

        self.sd_generate_button = neon.Button(
            self.sd_frame, text="Générer une image", icon="image", tone="violet",
            compact=True, command=self.toggle_image_generation_mode,
        )
        self.sd_generate_button.pack(fill="x")

        self.project_frame = self._sidebar_card()
        self.project_inner = tk.Frame(self.project_frame, bg=neon.PANEL)
        self.project_inner.pack(fill="x")
        self.open_proj_btn = neon.Button(self.project_inner, icon="folder", compact=True,
                                         command=self.gui_open_project)
        self.open_proj_btn.pack(side="right", padx=(4, 0))
        self.close_proj_btn = neon.Button(self.project_inner, icon="close", tone="red", compact=True,
                                          command=self.gui_close_project)
        self.close_proj_btn.pack(side="right", padx=(4, 0))
        self.project_label = tk.Label(self.project_inner, text="Aucun projet", bg=neon.PANEL,
                                      fg=neon.TEXT, font=(neon.FONT, 9, "bold"), anchor="w")
        self.project_label.pack(side="left", fill="x", expand=True)
        ToolTip(self.open_proj_btn, "Ouvrir un projet ou un dossier")
        ToolTip(self.close_proj_btn, "Fermer le projet")

        self.utils_frame = tk.Frame(self.sidebar_controls, bg=neon.BACKGROUND)
        self.utils_frame.pack(fill="x")
        self.copy_logs_button = neon.Button(self.utils_frame, text="Copier logs & traces", icon="copy",
                                            compact=True, command=self.copy_logs_to_clipboard)
        self.copy_logs_button.pack(fill="x")

        self.left_panel.bind("<Configure>", self._fit_sidebar)
        self.sidebar_controls.bind("<Configure>", self._fit_sidebar)

    def _sidebar_card(self):
        card = tk.Frame(self.sidebar_controls, bg=neon.PANEL, highlightbackground=neon.BORDER,
                        highlightthickness=1, padx=9, pady=5)
        card.pack(fill="x", pady=(0, 7))
        return card

    def _fit_sidebar(self, _event=None):
        """Shrink the portrait to give the controls below it their full height."""
        size = min(self.sidebar_width, self.left_panel.winfo_height() - self.sidebar_controls.winfo_reqheight() - 7)
        size = max(32, size)
        if size != self.avatar_size:
            self.avatar_size = size
            self.left_frame.configure(width=size, height=size)
            self._render_avatar()

    def _build_workspace(self):
        self.right_frame = tk.Frame(self.main_container, bg=neon.BACKGROUND)
        self.right_frame.grid(row=0, column=1, sticky="nsew")
        self.right_frame.grid_rowconfigure(0, weight=1, minsize=68)
        self.right_frame.grid_columnconfigure(0, weight=1)

        # Chat et trace côte à côte, avec une place réservée au chat.
        self.chat_and_trace_container = tk.Frame(self.right_frame, bg=neon.BACKGROUND)
        self.chat_and_trace_container.grid(row=0, column=0, sticky="nsew")
        self.chat_and_trace_container.grid_columnconfigure(0, weight=1)
        self.chat_and_trace_container.grid_rowconfigure(0, weight=1)

        chat_card = tk.Frame(self.chat_and_trace_container, bg=neon.PANEL,
                             highlightbackground=neon.BORDER, highlightthickness=1)
        chat_card.grid(row=0, column=0, sticky="nsew")
        chat_header = tk.Frame(chat_card, bg=neon.PANEL, padx=13, pady=8)
        chat_header.pack(fill="x")
        tk.Frame(chat_header, bg=neon.BLUE, width=3, height=14).pack(side="left", padx=(0, 8))
        tk.Label(chat_header, text="Conversation", bg=neon.PANEL, fg=neon.TEXT,
                 font=(neon.FONT, 11, "bold")).pack(side="left")

        chat_frame, self.chat_area = neon.text_with_scrollbar(
            chat_card, horizontal=True, wrap=tk.WORD, state="disabled",
            width=1, height=1, font=(neon.FONT, 11),
            bg=neon.FIELD, fg=neon.TEXT, bd=0, highlightthickness=0, padx=15, pady=8,
            spacing1=3, spacing3=3,
        )
        chat_frame.pack(expand=True, fill="both")
        self.chat_area.tag_config("bold", font=(neon.FONT, 11, "bold"), foreground=neon.VIOLET)
        self.chat_area.tag_config("clickable_name", foreground=neon.BLUE, underline=True)
        self.chat_area.tag_config("embedded_card", wrap="none")

        # Changer le curseur sur les noms cliquables (lecture à voix haute).
        self.chat_area.tag_bind("clickable_name", "<Enter>", lambda event: self.chat_area.config(cursor="hand2"))
        self.chat_area.tag_bind("clickable_name", "<Leave>", lambda event: self.chat_area.config(cursor=""))

        # Panneau de trace masqué par défaut, avec poignée de redimensionnement.
        self.trace_visible = False
        self.trace_width = 280
        self.trace_panel = tk.Frame(self.chat_and_trace_container, bg=neon.PANEL,
                                    width=self.trace_width, highlightbackground=neon.BORDER, highlightthickness=1)
        self.trace_panel.pack_propagate(False)
        self.trace_resize_handle = tk.Frame(self.trace_panel, bg="#41638e", width=5, cursor="size_we")
        self.trace_resize_handle.pack(side="left", fill="y")
        self.trace_resize_handle.bind("<Button-1>", self.start_trace_resize)
        self.trace_resize_handle.bind("<B1-Motion>", self.drag_trace_resize)
        self.chat_and_trace_container.bind("<Configure>", self._fit_trace)

        self.sys_trace_frame, self.sys_trace_title_label, self.sys_trace_text_area = self._build_trace_section(
            "Diagnostic & contexte", neon.BLUE, "Aucun diagnostic disponible.",
        )
        self.model_trace_frame, self.trace_title_label, self.trace_text_area = self._build_trace_section(
            "Réflexion du modèle", neon.VIOLET, "Aucun contenu de trace disponible.",
        )

        # Miniatures des pièces jointes, masquées quand la liste est vide.
        self.attachments_frame = ScrollPanel(self.right_frame, background=neon.BACKGROUND, horizontal=True)
        self.attachments_frame.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        self.attachments_frame.grid_remove()

        self._build_composer()
        self._build_status()
        self.right_frame.bind("<Configure>", self._fit_input)
        self.attachments_frame.bind("<Configure>", self._fit_input)

    def _build_trace_section(self, title, colour, placeholder):
        section = tk.Frame(self.trace_panel, bg=neon.PANEL)
        section.pack(side="top", expand=True, fill="both")
        label = tk.Label(section, text=title, bg=neon.PANEL, fg=colour, font=(neon.FONT, 9, "bold"), pady=5)
        label.pack(fill="x")
        frame, text = neon.text_with_scrollbar(
            section, wrap=tk.WORD, width=1, height=1, font=(neon.MONO, 9),
            bg=neon.FIELD, fg=neon.TEXT, bd=0, highlightthickness=0, padx=7, pady=5,
        )
        frame.pack(expand=True, fill="both")
        text.insert(tk.END, placeholder)
        text.configure(state="disabled")
        return section, label, text

    def _build_composer(self):
        # Poignée de redimensionnement vertical de la saisie.
        self.input_resize_separator = tk.Frame(self.right_frame, bg=neon.BACKGROUND, height=11, cursor="size_ns")
        self.input_resize_separator.grid(row=2, column=0, sticky="ew")
        grip = tk.Frame(self.input_resize_separator, bg="#4b678e", width=32, height=3, cursor="size_ns")
        grip.place(relx=0.5, rely=0.5, anchor="center")
        self.input_resize_separator.bind("<Button-1>", self.start_input_resize)
        self.input_resize_separator.bind("<B1-Motion>", self.drag_input_resize)
        grip.bind("<Button-1>", self.start_input_resize)
        grip.bind("<B1-Motion>", self.drag_input_resize)

        self.live_voice_controls = tk.Frame(self.right_frame, bg=neon.BACKGROUND)
        self.live_voice_controls.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        self.live_voice_button = neon.Button(
            self.live_voice_controls, text="Conversation vocale", icon="voice", tone="red", compact=True,
            command=self.toggle_live_voice,
        )
        self.live_voice_button.pack(side="left")
        self.live_interrupt_button = neon.Button(
            self.live_voice_controls, text="Interrompre", icon="close", tone="red",
            compact=True, command=self.interrupt_live_voice, state="disabled",
        )

        self.input_frame = tk.Frame(self.right_frame, bg=neon.PANEL, padx=8, pady=7,
                                    highlightbackground=neon.BORDER, highlightthickness=1)
        self.input_frame.grid(row=4, column=0, sticky="ew")
        self.input_frame.grid_columnconfigure(0, weight=1, minsize=118)

        # Boutons à droite de la saisie, dans leur ordre d'origine.
        self.mic_button = neon.Button(
            self.input_frame, icon="wait", compact=True, command=self.toggle_recording, state="disabled",
        )
        self.send_button = neon.Button(self.input_frame, text="Envoyer", icon="send", tone="primary",
                                       command=self.send_message)
        self.trace_toggle_btn = neon.Button(self.input_frame, text="Trace", icon="search", tone="violet",
                                            compact=True, command=self.toggle_trace_panel)
        self.help_button = neon.Button(self.input_frame, text="?", tone="red", compact=True, command=self.show_help)
        for column, button in enumerate((self.mic_button, self.send_button, self.trace_toggle_btn, self.help_button), 1):
            button.grid(row=0, column=column, sticky="ew", padx=(5, 0))
        self.mic_tip = ToolTip(self.mic_button, "Dictée vocale")
        ToolTip(self.help_button, "Aide et commandes")

        # Zone de texte multiligne, redimensionnable en pixels.
        self.input_height = 68
        self.user_input_container = tk.Frame(self.input_frame, bg=neon.FIELD, height=self.input_height)
        self.user_input_container.grid(row=0, column=0, sticky="nsew")
        self.user_input_container.pack_propagate(False)
        self.user_input = tk.Text(
            self.user_input_container, width=1, height=1, wrap=tk.WORD, font=(neon.FONT, 11),
            bg=neon.FIELD, fg=neon.TEXT, bd=0, padx=10, pady=8,
            highlightbackground=neon.BORDER, highlightcolor=neon.BLUE, highlightthickness=1,
        )
        self.user_input.pack(expand=True, fill="both")

        self.attachments = []
        self.user_input.bind("<Return>", self.handle_return)
        self.user_input.bind("<Shift-Return>", self.handle_shift_return)
        self.user_input.bind("<Control-v>", self.handle_paste)
        self.user_input.bind("<Control-V>", self.handle_paste)

    def _build_status(self):
        self.status_frame = tk.Frame(self.right_frame, bg=neon.BACKGROUND)
        self.status_frame.grid(row=5, column=0, sticky="ew", pady=(5, 0))

        self.context_settings_btn = neon.Button(self.status_frame, icon="settings", compact=True,
                                                command=self.show_context_settings_dialog)
        self.context_settings_btn.pack(side="right")
        self.update_check_btn = neon.Button(self.status_frame, icon="refresh", compact=True,
                                            command=self.manual_update_check)
        self.update_check_btn.pack(side="right", padx=(0, 4))
        ToolTip(self.context_settings_btn, "Réglages de l’application")
        ToolTip(self.update_check_btn, "Vérifier les mises à jour")

        self.status_dot = tk.Label(self.status_frame, text="●", bg=neon.BACKGROUND, fg=neon.BLUE,
                                   font=(neon.FONT, 8))
        self.status_dot.pack(side="left", padx=(5, 3))
        self.status_label = tk.Label(self.status_frame, bg=neon.BACKGROUND,
                                     font=(neon.FONT, 9), anchor="w")
        self.status_label.pack(side="left", fill="x", expand=True)
        self._render_status()

    def _size_main_window(self):
        """Derive the minimum size from both control columns, including the live controls."""
        self.root.update_idletasks()
        right_width = max(
            self.input_frame.winfo_reqwidth(),
            self.live_voice_button.winfo_reqwidth() + self.live_interrupt_button.winfo_reqwidth() + 6,
        )
        min_width = max(660, self.sidebar_width + 46 + right_width)
        min_height = max(450, self.header.winfo_reqheight() + self.sidebar_controls.winfo_reqheight() + 103)
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        self.root.minsize(min_width, min_height)
        width = max(min_width, min(1136, screen_width - 48))
        height = max(min_height, min(800, screen_height - 90))
        x = max(0, (screen_width - width) // 2)
        y = max(0, (screen_height - height - 64) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.deiconify()

    def update_project_ui(self):
        """Met à jour l'affichage du projet/dossier courant dans l'interface."""
        working_dir = getattr(self.files, "working_dir", None)
        if working_dir:
            folder_name = os.path.basename(working_dir)
            if not folder_name:  # Pour les répertoires racines comme C:\
                folder_name = str(working_dir)
            self.project_label.config(text=folder_name, fg=neon.BLUE)
        else:
            self.project_label.config(text="Aucun projet", fg=neon.MUTED)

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
        if not self._personal_data_ready():
            return
        if self.generating or self.dictation_busy or self._send_when_model_ready:
            self.root.bell()
            return
        if not self.stt_manager:
            self.append_chat("Système", "Installe les dépendances du micro pour utiliser la conversation vocale.")
            return
        if not self.tts_manager or not self.tts_manager.has_deps or not self.tts_manager.voice:
            self.append_chat("Système", "Installe ou sélectionne une voix Piper dans « Voix » pour lancer le direct.")
            return

        if self.live_stt_manager is None or self.live_stt_manager.model_load_error:
            self.live_stt_manager = STTManager(
                model_name="small", get_preferred_language=self.ctrl.settings.get_preferred_speech_language,
            )
        self.tts_manager.stop()
        self.current_tts_tag = None
        self._retry_model_loading()
        self.live_voice_session = LiveVoiceSession(
            self.live_stt_manager, self.tts_manager, self.engine, self.memory,
            conversation=self.ctrl.conversation, model_loading=self.model_loading,
        )
        self.set_input_state(False)
        self.mic_button.config(state="disabled")
        self.tts_button.config(text="Voix", state="disabled")
        self.open_proj_btn.config(state="disabled")
        self.close_proj_btn.config(state="disabled")
        self.live_voice_button.config(text="Terminer le direct")
        self.live_voice_button.set_tone("primary")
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
            "opening_audio": "Ouverture du micro…",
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
        if phase in ("interrupting", "barge_in", "stopping") and self.avatar_player:
            self.avatar_player.react(None)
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
            elif kind == "emotion" and self.live_voice_phase != "stopping":
                self.update_avatar(text)
            elif kind == "gesture" and self.live_voice_phase == "speaking" and self.avatar_player:
                self.avatar_player.react(text)
            elif kind == "trace":
                self.append_sys_trace(text)
            elif kind == "state" and self.live_voice_phase != "stopping":
                self._set_live_voice_phase(text)

    def _finish_live_voice(self):
        self.live_voice_session = None
        self.live_voice_phase = "idle"
        if self.close_after_live_voice:
            self.on_close()
            return
        self.live_voice_button.config(text="Conversation vocale", state="normal")
        self.live_voice_button.set_tone("red")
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
            self.mic_button.set_icon("mic")
            self.mic_tip.text = "Dictée vocale"
            self.mic_button.config(state="disabled" if self.live_voice_session else "normal")
        self.root.after(0, update)

    def _on_stt_error(self, err_msg):
        def update():
            self.mic_button.set_icon("close")
            self.mic_button.config(state="disabled")
            self.mic_tip.text = "Dictée vocale indisponible"
        self.root.after(0, update)

    def toggle_recording(self):
        if not self.stt_manager or self.live_voice_session is not None:
            return
        if not self._personal_data_ready():
            return
        if not self.stt_manager.is_recording:
            success, msg = self.stt_manager.start_recording(
                on_phrase_transcribed=self._on_phrase_transcribed,
                on_all_done=self._on_all_done
            )
            if success:
                self.dictation_busy = True
                self.mic_button.set_icon("recording")
                self.mic_button.set_tone("red")
                self.mic_tip.text = "Arrêter la dictée"
            else:
                print(f"[GUI] Erreur STT: {msg}")
        else:
            self.mic_button.set_icon("wait")
            self.mic_button.config(state="disabled")
            self.mic_tip.text = "Transcription en cours"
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
            self.mic_button.set_icon("mic")
            self.mic_button.set_tone("blue")
            self.mic_button.config(state="normal")
            self.mic_tip.text = "Dictée vocale"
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
            
        menu = tk.Menu(self.root, tearoff=0)
        neon.style_menu(menu)
        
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
        menu.add_command(label="Arrêter la lecture", command=self._stop_reading)
            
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
                progress_win.configure(bg=neon.PANEL)
                progress_win.transient(self.root)
                progress_win.grab_set()
                progress_win.geometry(f"+{self.root.winfo_x() + 150}+{self.root.winfo_y() + 150}")
                progress_win.protocol("WM_DELETE_WINDOW", lambda: None)
                
                title_lbl = tk.Label(progress_win, text="📥 Téléchargement de la voix...", bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 10, "bold"))
                title_lbl.pack(pady=(25, 10))
                
                sub_lbl = tk.Label(progress_win, text="Veuillez patienter...", bg=neon.PANEL, fg=neon.MUTED, font=(neon.FONT, 8, "italic"))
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
                progress_win.configure(bg=neon.PANEL)
                progress_win.transient(parent_dialog)
                progress_win.grab_set()
                progress_win.geometry(f"+{parent_dialog.winfo_x() + 65}+{parent_dialog.winfo_y() + 120}")
                progress_win.protocol("WM_DELETE_WINDOW", lambda: None)
                
                title_lbl = tk.Label(progress_win, text="📥 Téléchargement de la voix...", bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 10, "bold"))
                title_lbl.pack(pady=(25, 10))
                
                sub_lbl = tk.Label(progress_win, text="Veuillez patienter...", bg=neon.PANEL, fg=neon.MUTED, font=(neon.FONT, 8, "italic"))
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
        progress_win.configure(bg=neon.PANEL)
        progress_win.transient(self.root)
        progress_win.grab_set()
        progress_win.geometry(f"+{self.root.winfo_x() + 100}+{self.root.winfo_y() + 100}")
        
        tk.Label(
            progress_win,
            text="📥 Installation des dépendances de synthèse vocale...",
            bg=neon.PANEL,
            fg=neon.VIOLET,
            font=(neon.FONT, 11, "bold")
        ).pack(pady=(15, 5))
        
        tk.Label(
            progress_win,
            text="Installation de sounddevice, numpy et piper-tts via pip.\nCela peut prendre une minute...",
            bg=neon.PANEL,
            fg=neon.TEXT,
            justify="center"
        ).pack(pady=(0, 10))
        
        log_text = tk.Text(
            progress_win,
            font=(neon.MONO, 8),
            bg=neon.BACKGROUND,
            fg=neon.GREEN,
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
                            self._sync_avatar_voice()
                            self.update_volume(self.volume_scale.get())
                            if self.tts_manager.has_deps:
                                self.tts_button.config(text="Voix", state="normal")
                                self.tts_button.set_tone("blue")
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
            self.root.after(2000, lambda: self.tts_button.config(text="Voix"))

    def update_volume(self, val):
        """Règle le volume de la lecture vocale et de la conversation en direct."""
        volume_pct = int(val)
        volume_float = volume_pct / 100.0
        if self.tts_manager:
            self.tts_manager.volume = volume_float
        
        # Mettre à jour le niveau affiché.
        if volume_pct == 0:
            self.volume_label.config(text="Volume : Muet")
        else:
            self.volume_label.config(text=f"Volume : {volume_pct}%")

    def _stop_reading(self):
        self.tts_manager.stop()
        self.current_tts_tag = None
        self.tts_button.config(text="Voix")

    def play_tts(self, message, tag_id):
        if self.live_voice_session is not None:
            return
        if not self.tts_manager or not self.tts_manager.has_deps or not self.tts_manager.voice:
            return
        # Si on clique sur le même message qui est déjà en cours de lecture : on arrête tout
        if self.tts_manager.is_playing and self.current_tts_tag == tag_id:
            self._stop_reading()
            return

        # On définit le tag immédiatement pour éviter les conditions de course lors de clics rapides
        self.current_tts_tag = tag_id

        def show_playback(playing):
            if self.current_tts_tag == tag_id:
                self.tts_button.config(text="Lecture…" if playing else "Voix")
                if not playing:
                    self.current_tts_tag = None

        self.tts_manager.speak(
            message, on_start=lambda: self.root.after(0, show_playback, True),
            on_finish=lambda: self.root.after(0, show_playback, False),
        )

    def _choose_avatar(self):
        button = self.avatar_button
        if not hasattr(self, "avatar_menu"):
            self.avatar_menu = tk.Menu(button, tearoff=False)
            neon.style_menu(self.avatar_menu)
            for mode, title in (("3D", "3D animée"), ("2D", "2D · portraits PNG")):
                self.avatar_menu.add_command(
                    label=title, command=lambda mode=mode: self._set_avatar_mode(mode, save=True))
            self.gesture_toggle = tk.BooleanVar(value=self.settings.get_setting("avatar_gestures", True))
            self.avatar_menu.add_separator()
            self.avatar_menu.add_checkbutton(label="Gestes et rires 3D", variable=self.gesture_toggle,
                                             command=self._toggle_gestures)
            for label, name in (("Sourire", "smile"), ("Petit rire", "chuckle"), ("Rire franc", "laugh")):
                self.avatar_menu.add_command(label="Essayer · " + label,
                    command=lambda name=name: self.avatar_player and self.avatar_player.react(name))
        state = "normal" if self.avatar_player and self.avatar_player.gestures else "disabled"
        for i in range(4, 7):
            self.avatar_menu.entryconfigure(i, state=state)
        self.avatar_menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _toggle_gestures(self):
        enabled = self.gesture_toggle.get()
        self.settings.set_setting("avatar_gestures", enabled)
        if self.avatar_player:
            self.avatar_player.gestures = enabled
            self.avatar_player.react(None)

    def _sync_avatar_voice(self):
        if self.tts_manager and self.tts_manager.has_deps:
            self.tts_manager.animate = self.avatar_player is not None
            if self.tts_manager.animate:
                self.tts_manager.prepare_animation()

    def _set_avatar_mode(self, mode, save=False):
        if mode == "3D" and self.avatar_player:
            if save:
                self.settings.set_setting("avatar_mode", mode)
            return
        if self.avatar_job is not None:
            self.root.after_cancel(self.avatar_job)
            self.avatar_job = None
        if self.avatar_player is not None:
            self.avatar_player.stop.set()
            self.avatar_player = None
        self.avatar_button.configure(text=mode)
        self.avatar_tip.text = "Choisir l’avatar 2D ou 3D"
        if mode == "3D":
            self.avatar_player = Avatar3D()
            self.avatar_player.gestures = self.settings.get_setting("avatar_gestures", True)
            self.avatar_job = self.root.after(30, self._poll_avatar)
        else:
            self.load_avatar(self.avatar_emotion)
        self._sync_avatar_voice()
        if save:
            self.settings.set_setting("avatar_mode", mode)

    def _poll_avatar(self):
        self.avatar_job = None
        player = self.avatar_player
        visible = self.avatar_label.winfo_viewable()
        size = self.avatar_size - 4
        mouth = getattr(self.tts_manager, "mouth", None)
        if not player.request:
            player.last_frame = monotonic()
        player.request = (size, self.avatar_emotion, mouth) if visible else None
        try:
            if player.error:
                raise RuntimeError(player.error)
            if visible and monotonic() - player.last_frame > 10:
                raise TimeoutError("Le lecteur 3D ne répond plus")
            if visible and player.images:
                frame = player.images.pop()
                if frame.width == size:
                    self.tk_avatar = ImageTk.PhotoImage(frame, master=self.root)
                    self.avatar_label.configure(image=self.tk_avatar, text="")
        except Exception as exc:
            print(f"[Avatar] Retour aux PNG : {exc}")
            self._set_avatar_mode("2D")
            self.avatar_tip.text = f"3D indisponible · {exc}"
            return
        self.avatar_job = self.root.after(22 if visible else 200, self._poll_avatar)

    def load_avatar(self, emotion="neutral"):
        """Cherche une image dans le dossier avatars selon l'émotion et l'affiche."""
        self.avatar_emotion = emotion
        if self.avatar_player:
            return
        avatar_dir = storage.project / "avatars"
        img_path = os.path.join(avatar_dir, f"{emotion}.png")

        # Si l'image d'émotion n'existe pas, on tente neutral.png
        if not os.path.exists(img_path):
            img_path = os.path.join(avatar_dir, "neutral.png")
        
        # Si toujours rien, on regarde l'ancien dossier 'avatar' par compatibilité
        if not os.path.exists(img_path):
            old_avatar_dir = storage.project / "avatar" if storage.legacy_pending else storage.path("avatar")
            if os.path.exists(old_avatar_dir):
                valid_extensions = ('.png', '.jpg', '.jpeg', '.gif', '.bmp')
                images = [f for f in os.listdir(old_avatar_dir) if f.lower().endswith(valid_extensions)]
                if images:
                    img_path = os.path.join(old_avatar_dir, images[0])

        if os.path.exists(img_path):
            try:
                with Image.open(img_path) as image:
                    width = self.sidebar_width
                    self.avatar_source = image.resize((width, width), Image.Resampling.LANCZOS)
                self._render_avatar()
            except Exception as e:
                print(f"Erreur chargement avatar: {e}")

    def _render_avatar(self):
        if self.avatar_player or self.avatar_source is None:
            return
        size = self.avatar_size - 4
        portrait = self.avatar_source.resize((size, size), Image.Resampling.LANCZOS)
        self.tk_avatar = ImageTk.PhotoImage(portrait, master=self.root)
        self.avatar_label.config(image=self.tk_avatar, text="")

    def update_avatar(self, emotion):
        """Met à jour l'avatar de manière sécurisée (thread-safe si appelé via after)."""
        self.load_avatar(emotion)

    def toggle_trace_panel(self):
        if self.trace_visible:
            self.trace_panel.grid_remove()
            self.trace_visible = False
            self.trace_toggle_btn.set_tone("violet")
        else:
            self.trace_visible = True
            self._fit_trace()
            self.trace_panel.grid(row=0, column=1, sticky="ns", padx=(8, 0))
            self.trace_toggle_btn.set_tone("primary")

    def _fit_trace(self, _event=None):
        if self.trace_visible:
            width = min(self.trace_width, max(150, self.chat_and_trace_container.winfo_width() // 2))
            self.trace_panel.configure(width=width)

    def start_trace_resize(self, event):
        self.trace_drag_start_x = event.x_root
        self.trace_drag_start_width = self.trace_panel.winfo_width()

    def drag_trace_resize(self, event):
        dx = event.x_root - self.trace_drag_start_x
        max_width = max(150, self.chat_and_trace_container.winfo_width() // 2)
        self.trace_width = min(max(150, self.trace_drag_start_width - dx), max_width)
        self._fit_trace()

    def start_input_resize(self, event):
        self.input_drag_start_y = event.y_root
        self.input_drag_start_height = self.user_input_container.winfo_height()

    def drag_input_resize(self, event):
        dy = event.y_root - self.input_drag_start_y
        self.input_height = min(max(45, self.input_drag_start_height - dy), self._max_input_height())
        self._fit_input()

    def _max_input_height(self):
        other_rows = (68 + 16 + self.input_resize_separator.winfo_reqheight()
                      + self.live_voice_controls.winfo_reqheight() + 6 + self.status_frame.winfo_reqheight() + 5)
        if self.attachments:
            other_rows += self.attachments_frame.winfo_reqheight() + 5
        height = self.right_frame.winfo_height()
        return max(45, min(int(height * 0.4), height - other_rows))

    def _fit_input(self, _event=None):
        self.user_input_container.configure(height=min(self.input_height, self._max_input_height()))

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
        self._status = (text, active)
        self._render_status()

    def _render_status(self):
        text, active = self._status
        model = self.model_loading.state
        color = neon.BLUE if active else neon.MUTED
        dot = neon.BLUE if active else neon.GREEN
        if model.phase == "idle":
            text, color, dot = "Préparation d’Ollama…", neon.BLUE, neon.BLUE
        elif model.phase == "loading":
            text, color, dot = f"Chargement du modèle {model.model}…", neon.BLUE, neon.BLUE
        elif model.error:
            text, color, dot = model.error, neon.RED, neon.RED
        elif text == "Prêt" and model.phase == "remote":
            text, color, dot = "Modèle distant · géré par Ollama", neon.MUTED, neon.MUTED
        try:
            self.status_label.config(text=text, fg=color)
            self.status_dot.config(fg=dot)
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

    def _append_chat_window(self, widget):
        """Keep embedded cards scrollable without changing paragraph wrapping."""
        self.chat_area.insert(tk.END, "\n")
        start = self.chat_area.index("end-1c")
        self.chat_area.window_create(tk.END, window=widget)
        self.chat_area.tag_add("embedded_card", start, "end-1c")
        self.chat_area.insert(tk.END, "\n")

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
            img_lbl = tk.Label(self.chat_area, image=photo, bg=neon.PANEL, highlightthickness=1, highlightbackground=neon.BORDER)
            
            # Insérer une nouvelle ligne et le label
            self._append_chat_window(img_lbl)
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
        strip = self.attachments_frame
        for widget in strip.body.winfo_children():
            widget.destroy()
            
        if not self.attachments:
            strip.grid_remove()
            self._fit_input()
            return
            
        # Afficher le cadre au-dessus de la saisie
        strip.grid()
        
        # Conserver les références d'images Tkinter pour empêcher le garbage collection
        self.attachment_photos = []
        
        for att in self.attachments:
            if att.get_type() == "image":
                thumb_frame = tk.Frame(strip.body, bg=neon.PANEL, highlightbackground=neon.BORDER, highlightthickness=1)
                thumb_frame.pack(side="left", padx=(0, 6), pady=2)
                
                try:
                    img_copy = att.image.copy()
                    img_copy.thumbnail((44, 44), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img_copy)
                    self.attachment_photos.append(photo)
                    
                    img_label = tk.Label(thumb_frame, image=photo, bg=neon.PANEL)
                    img_label.pack(side="left", padx=(5, 2), pady=5)
                except Exception as e:
                    print(f"[GUI ERROR] Miniature échouée : {e}")
                    err_lbl = tk.Label(thumb_frame, text="[IMG]", bg=neon.PANEL, fg=neon.TEXT)
                    err_lbl.pack(side="left", padx=(5, 2), pady=5)
                
                disp_name = att.get_display_name()
                if len(disp_name) > 15:
                    disp_name = disp_name[:12] + "..."
                name_lbl = tk.Label(thumb_frame, text=disp_name, bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 9))
                name_lbl.pack(side="left", padx=2, pady=5)
                
                btn_remove = neon.Button(
                    thumb_frame, icon="close", tone="red", compact=True,
                    command=lambda a=att: self.remove_attachment(a),
                )
                btn_remove.pack(side="left", padx=(2, 5), pady=5)
                ToolTip(btn_remove, "Retirer la pièce jointe")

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
                can_type = enabled and self.live_voice_session is None and not self._send_when_model_ready
                state = "normal" if can_type else "disabled"
                self.user_input.config(state=state)
                self.send_button.config(state=state)
                self.model_dropdown.config(state="disabled" if self.generating else "normal")
            except Exception:
                pass
        self.root.after(0, do_update)

    def send_message(self):
        if self.generating or self.live_voice_session is not None or self._send_when_model_ready:
            return
        if not self._personal_data_ready():
            return

        msg = self.user_input.get("1.0", tk.END).strip()
        if not msg and not self.attachments:
            return

        if not msg.startswith('/') and not self.ctrl.image_manager.is_active():
            self._retry_model_loading()
            if self.model_loading.state.phase not in ("ready", "remote"):
                self._send_when_model_ready = True
                self.set_input_state(False)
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
                    path = att.prepare_for_api()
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
                    self._allow_model_fallback = False
                    self.append_chat("Système", slash_result.get("message"))
                    self.model_var.set(self.ctrl.engine.model)
                    self._request_model_load(self.ctrl.engine.model)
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
                    self._set_image_button_active(False)
                    return
                elif res_type == "image_generation_result":
                    self.show_real_image_block(result.get("content"))
                    self._set_image_button_active(False)
                    return
                elif res_type == "image_cancelled":
                    self.append_chat("Système", result.get("message"))
                    self._set_image_button_active(False)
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
                        self._set_image_button_active(False)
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
                    if self.avatar_player:
                        self.avatar_player.react(reaction_for(response))
                    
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
                        container_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.BORDER, highlightthickness=1, bd=0, padx=10, pady=10)
                        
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
                                separator = tk.Frame(container_frame, height=1, bg=neon.BORDER, bd=0)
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
                        separator = tk.Frame(container_frame, height=1, bg=neon.BORDER, bd=0)
                        separator.pack(fill="x", pady=10)
                        
                        global_btn_frame = tk.Frame(container_frame, bg=neon.PANEL)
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
                                        
                        btn_apply_all = neon.Button(global_btn_frame, text="✓ Tout appliquer", command=apply_all, tone="primary")
                        btn_apply_all.pack(side="left", padx=(0, 10))
                        
                        btn_cancel_all = neon.Button(global_btn_frame, text="✗ Tout rejeter", command=cancel_all, tone="red")
                        btn_cancel_all.pack(side="left")
                        
                        # Insertion du conteneur dans le chat_area
                        self.chat_area.config(state='normal')
                        self._append_chat_window(container_frame)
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
                def handle_error(detail=str(e)):
                    self.generating = False
                    self.set_input_state(True)
                    self.update_status("Prêt", active=False)
                    self.show_error_block("ERREUR INTERNE", f"Une erreur s'est produite lors du traitement : {detail}")
                self.root.after(0, handle_error)
        finally:
            if attachments_to_clean and has_started_ui[0]:
                for att in attachments_to_clean:
                    try:
                        att.clean()
                    except Exception as clean_err:
                        print(f"[GUI WARNING] Échec nettoyage pièce jointe : {clean_err}")

    def _start_model_discovery(self):
        if not self._model_list_pending:
            self._model_list_pending = True
            threading.Thread(target=self._detect_models_thread, daemon=True).start()
            self._schedule_model_poll()

    def _detect_models_thread(self):
        """Remet la liste au fil Tkinter, même si sa boucle n’a pas encore démarré."""
        try:
            models = self.engine.get_installed_models()
        except Exception as exc:
            log_diagnostic(f"[OLLAMA] Détection des modèles impossible : {exc}")
            models = []
        self._model_list_results.put(models)

    def _update_model_dropdown(self, models):
        """Met à jour le widget OptionMenu avec la liste des modèles trouvés."""
        self._installed_models = models
        menu = self.model_dropdown["menu"]
        menu.delete(0, "end")
        if not models:
            menu.add_command(label="Actualiser la liste des modèles", command=self._start_model_discovery)
            return

        for model in models:
            menu.add_command(label=model, command=lambda m=model: self.on_model_selected(m))

        if self._allow_model_fallback:
            self._allow_model_fallback = False
            current = self.engine.model
            state = self.model_loading.state
            if current.casefold() not in {model.casefold() for model in models} and state.phase not in ("ready", "remote"):
                base = current.rsplit(":", 1)[0].casefold()
                fallback = next((model for model in models if model.rsplit(":", 1)[0].casefold() == base), models[0])
                self._select_model(fallback)
                self.append_chat("Système", f"Modèle '{current}' non trouvé localement. Repli sur : {fallback}")

    def on_model_selected(self, model_name):
        """Callback appelé lors de la sélection d'un modèle."""
        if not self.generating:
            self._select_model(model_name)

    def _select_model(self, model_name):
        self._allow_model_fallback = False
        if self.live_voice_session is not None and self.engine.model != model_name:
            self.live_voice_session.interrupt()
        self.model_var.set(model_name)
        self.engine.model = model_name
        self.router.model = model_name
        self._request_model_load(model_name)
        if self.settings.get_setting("selected_model") != model_name:
            self.settings.set_setting("selected_model", model_name)

    def _request_model_load(self, model_name):
        context_size = self.settings.get_setting("model_context_size", DEFAULT_MODEL_CONTEXT_SIZE)
        self.model_loading.select(model_name, context_size)
        self._render_status()
        self._schedule_model_poll()

    def _retry_model_loading(self):
        self._request_model_load(self.engine.model)
        if not self._installed_models:
            self._start_model_discovery()

    def _schedule_model_poll(self):
        if self._model_poll_job is None:
            self._model_poll_job = self.root.after(40, self._poll_model_loading)

    def _poll_model_loading(self):
        self._model_poll_job = None
        if self._model_list_pending:
            try:
                models = self._model_list_results.get_nowait()
            except Empty:
                pass
            else:
                self._model_list_pending = False
                self._update_model_dropdown(models)
        state = self.model_loading.state
        if state != self._last_model_state:
            self._last_model_state = state
            self._render_status()
            if state.phase in ("ready", "remote") and storage.writable:
                self.ctrl.conversation.resume_learning()
        if self._send_when_model_ready and state.phase in ("ready", "remote", "failed"):
            self._send_when_model_ready = False
            self.set_input_state(True)
            if state.phase in ("ready", "remote"):
                self.root.after(0, self.send_message)
        if self._model_list_pending or state.phase == "loading":
            self._schedule_model_poll()

    def show_diff_block(self, file_path, block_type, search_content="", replace_content="", create_content="", invalid=False, error_message="", parent_frame=None, pending_list=None, on_state_change=None, change_id=None):
        """
        Crée un cadre Tkinter contenant le diff visuel et les boutons interactifs,
        et l'insère directement dans la zone de chat ou dans un parent_frame.
        """
        # Activer le chat pour insertion
        if not parent_frame:
            self.chat_area.config(state='normal')
            
        # Création du cadre du diff
        diff_frame = tk.Frame(parent_frame if parent_frame else self.chat_area, bg=neon.PANEL, highlightbackground=neon.BORDER, highlightthickness=1, bd=0, padx=15, pady=15)
        if not parent_frame:
            diff_frame.pack(fill="x", pady=10)
        else:
            diff_frame.pack(fill="x")
            
        # Titre du bloc
        title_text = f"📂 CRÉATION DE FICHIER : {file_path}" if block_type == "create" else f"📂 MODIFICATION DE FICHIER : {file_path}"
        title_label = tk.Label(diff_frame, text=title_text, bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 10, "bold"), anchor="w")
        title_label.pack(fill="x", pady=(0, 10))
        
        # Affichage du contenu
        text_frame = tk.Frame(diff_frame, bg=neon.FIELD, bd=0)
        text_frame.pack(fill="both", expand=True, pady=(0, 10))
        
        # Calcul de la hauteur exacte pour éviter un scrollbar inutile
        num_lines = len(create_content.splitlines()) if block_type == "create" else len(search_content.splitlines()) + len(replace_content.splitlines()) + 1
        height_val = min(15, max(3, num_lines))
        
        # Zone de texte
        text_area = tk.Text(text_frame, wrap="none", height=height_val, bg=neon.FIELD, fg=neon.TEXT, insertbackground=neon.TEXT, relief="flat", bd=0, font=(neon.MONO, 10))
        text_area.pack(fill="both", expand=True)
        
        text_area.tag_config("minus", background="#4a1515", foreground="#ff8080")
        text_area.tag_config("plus", background="#154a15", foreground=neon.GREEN)
        text_area.tag_config("info", foreground=neon.MUTED)
        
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
        btn_frame = tk.Frame(diff_frame, bg=neon.PANEL)
        btn_frame.pack(fill="x")
        
        btn_apply = None
        btn_cancel = None
        
        # État local pour le suivi de ce bloc
        block_state = {"status": "invalid" if invalid else "pending"}
        
        # Label d'erreur dynamique (affiché initialement si invalide, mis à jour si échec d'application)
        error_status_label = tk.Label(btn_frame, text=f"⚠ {error_message}" if invalid else "", bg=neon.PANEL, fg=neon.RED, font=(neon.FONT, 9, "bold"), wraplength=500, justify="left", anchor="w")
        if invalid:
            error_status_label.pack(fill="x", pady=(0, 5))
            
        # Label de statut visuel (ex: Appliqué, Annulé, Échoué)
        status_label = tk.Label(btn_frame, text="", bg=neon.PANEL, font=(neon.FONT, 9, "bold"))
        status_label.pack(side="left", padx=10)
        
        def update_ui_for_status():
            status = block_state["status"]
            if status == "applied":
                status_label.config(text="✓ Appliqué", fg=neon.GREEN)
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text=f"✓ {action_title}", command=on_apply, state="disabled")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "cancelled":
                status_label.config(text="✗ Annulé", fg=neon.MUTED)
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text=f"✓ {action_title}", command=on_apply, state="disabled")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "failed":
                status_label.config(text="⚠ Échoué", fg=neon.RED)
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(text="Réessayer", command=on_retry, state="normal")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="normal")
            elif status in ("apply_pending", "retry_pending"):
                status_label.config(text="🔄 Analyse en cours...", fg=neon.BLUE)
                if btn_apply and btn_apply.winfo_exists():
                    btn_apply.config(state="disabled")
                if btn_cancel and btn_cancel.winfo_exists():
                    btn_cancel.config(state="disabled")
            elif status == "invalid":
                status_label.config(text="⚠ Invalide", fg=neon.RED)
            else:
                status_label.config(text="", fg=neon.TEXT)
        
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
            btn_cancel = neon.Button(btn_frame, text="✗ Ignorer", command=on_cancel, tone="red")
            btn_cancel.pack(side="left")
        else:
            btn_apply = neon.Button(btn_frame, text=f"✓ {action_title}", command=on_apply, tone="primary")
            btn_apply.pack(side="left", padx=(0, 10))
            
            btn_cancel = neon.Button(btn_frame, text="✗ Annuler", command=on_cancel, tone="red")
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
            self._append_chat_window(diff_frame)
            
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
            cmd_frame = tk.Frame(parent_frame, bg=neon.PANEL, bd=0, padx=5, pady=5)
        else:
            cmd_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.BORDER, highlightthickness=1, bd=0, padx=10, pady=10)
        
        title_text = "🖥️ COMMANDE SYSTÈME PROPOSÉE"
        title = tk.Label(cmd_frame, text=title_text, bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 5))
        
        # Zone de texte montrant la commande
        cmd_text = tk.Text(cmd_frame, wrap=tk.WORD, font=(neon.MONO, 10), bg=neon.FIELD, fg=neon.TEXT, bd=0, height=2, width=70)
        cmd_text.insert(tk.END, command)
        cmd_text.config(state="disabled")
        cmd_text.pack(fill="x", pady=5)
        
        # Cadre pour les boutons d'approbation
        btn_frame = tk.Frame(cmd_frame, bg=neon.PANEL)
        btn_frame.pack(fill="x", pady=(5, 0))
        
        # Variables de boutons
        btn_run = None
        btn_refuse = None
        block_state = {"status": "invalid" if invalid else "pending"}
        
        # Label d'erreur si la commande est interdite ou le dossier de travail absent
        error_status_label = tk.Label(btn_frame, text=f"⚠ {error_message}" if invalid else "", bg=neon.PANEL, fg=neon.RED, font=(neon.FONT, 9, "bold"), wraplength=500, justify="left", anchor="w")
        if invalid:
            error_status_label.pack(fill="x", pady=(0, 5))
            
        # Label de statut visuel (ex: Refusé, En cours..., Terminé (code 0))
        status_label = tk.Label(btn_frame, text="", bg=neon.PANEL, font=(neon.FONT, 9, "bold"))
        status_label.pack(side="left", padx=10)

        # Console de sortie (affichée seulement lors de l'exécution)
        console_frame = tk.Frame(cmd_frame, bg=neon.PANEL)
        console_text = scrolledtext.ScrolledText(console_frame, wrap=tk.WORD, font=(neon.MONO, 9), bg=neon.FIELD, fg=neon.GREEN, bd=0, height=6, width=70)
        console_text.config(state="disabled")
        
        btn_stop = None
        current_pid = [None]  # mutable list wrapper pour stocker l'id de processus
        
        def update_ui_for_status():
            status = block_state["status"]
            if status == "running":
                status_label.config(text="● En cours...", fg=neon.BLUE)
                if btn_run and btn_run.winfo_exists():
                    btn_run.pack_forget()
                if btn_refuse and btn_refuse.winfo_exists():
                    btn_refuse.pack_forget()
                console_frame.pack(fill="both", expand=True, pady=5)
                console_text.pack(fill="both", expand=True, side="left")
                # Afficher le bouton Arrêter
                nonlocal btn_stop
                if not btn_stop:
                    btn_stop = neon.Button(btn_frame, text="⏹ Arrêter", command=on_stop, tone="red")
                    btn_stop.pack(side="right", padx=5)
            elif status == "finished":
                pass
            elif status == "cancelled":
                status_label.config(text="✗ Refusée", fg=neon.MUTED)
                if btn_run and btn_run.winfo_exists():
                    btn_run.config(state="disabled")
                if btn_refuse and btn_refuse.winfo_exists():
                    btn_refuse.config(state="disabled")
            elif status == "invalid":
                status_label.config(text="⚠ Bloquée (Sécurité)", fg=neon.RED)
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
                        status_label.config(text="✓ Succès", fg=neon.GREEN)
                        self.append_chat("Système", f"Commande exécutée avec succès (code 0).")
                    else:
                        block_state["status"] = "finished"
                        status_label.config(text=f"✗ Échec (code {return_code})", fg=neon.RED)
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
            btn_refuse = neon.Button(btn_frame, text="✗ Ignorer", command=on_refuse, tone="red")
            btn_refuse.pack(side="left")
        else:
            btn_run = neon.Button(btn_frame, text="✓ Exécuter", command=on_run, tone="primary")
            btn_run.pack(side="left", padx=(0, 10))
            
            btn_refuse = neon.Button(btn_frame, text="✗ Refuser", command=on_refuse, tone="red")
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
            self._append_chat_window(cmd_frame)
            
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
            if not self.moving_data:
                self.ctrl.image_manager.settings.set_selected_checkpoint(first_cp)

    def on_sd_checkpoint_selected(self, checkpoint_name):
        """Callback appelé lors de la sélection d'un checkpoint Stable Diffusion."""
        self.sd_checkpoint_var.set(checkpoint_name)
        self.ctrl.image_manager.settings.set_selected_checkpoint(checkpoint_name)
        print(f"[IMAGE SETTINGS] Checkpoint SD configuré à chaud : {checkpoint_name}")

    def show_sd_settings_dialog(self):
        """Affiche une boîte de dialogue Tkinter (Toplevel) pour configurer les dossiers Stable Diffusion."""
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("Configuration Stable Diffusion")
        dialog.configure(bg=neon.PANEL)
        dialog.transient(self.root)

        # Fonction locale de navigation de dossier
        def browse_directory(entry_widget, title):
            directory = filedialog.askdirectory(parent=dialog, title=title)
            if directory:
                entry_widget.delete(0, tk.END)
                entry_widget.insert(0, os.path.normpath(directory))

        # Labels et Entrées
        tk.Label(dialog, text="Configuration Stable Diffusion", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 11, "bold")).pack(pady=(15, 15))

        # URL API
        tk.Label(dialog, text="URL API de Stable Diffusion (ex: http://127.0.0.1:7860) :", bg=neon.PANEL, fg=neon.TEXT, anchor="w").pack(fill="x", padx=20)
        api_entry = tk.Entry(dialog, bg=neon.FIELD, fg=neon.TEXT, insertbackground=neon.TEXT, relief="flat", bd=5)
        api_entry.pack(fill="x", padx=20, pady=(5, 10))
        api_entry.insert(0, self.ctrl.image_manager.settings.api_url)

        # Dossier Installation
        tk.Label(dialog, text="Dossier d'installation Stable Diffusion (optionnel) :", bg=neon.PANEL, fg=neon.TEXT, anchor="w").pack(fill="x", padx=20)
        install_frame = tk.Frame(dialog, bg=neon.PANEL)
        install_frame.pack(fill="x", padx=20, pady=(5, 10))
        install_entry = tk.Entry(install_frame, bg=neon.FIELD, fg=neon.TEXT, insertbackground=neon.TEXT, relief="flat", bd=5)
        install_entry.pack(side="left", fill="x", expand=True)
        install_btn = neon.Button(install_frame, icon="folder", compact=True, command=lambda: browse_directory(install_entry, "Sélectionner le dossier d'installation"), tone="blue")
        install_btn.pack(side="right", padx=(5, 0))
        install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)

        # Dossier Checkpoints
        tk.Label(dialog, text="Dossier des checkpoints Stable Diffusion (optionnel) :", bg=neon.PANEL, fg=neon.TEXT, anchor="w").pack(fill="x", padx=20)
        checkpoints_frame = tk.Frame(dialog, bg=neon.PANEL)
        checkpoints_frame.pack(fill="x", padx=20, pady=(5, 10))
        checkpoints_entry = tk.Entry(checkpoints_frame, bg=neon.FIELD, fg=neon.TEXT, insertbackground=neon.TEXT, relief="flat", bd=5)
        checkpoints_entry.pack(side="left", fill="x", expand=True)
        checkpoints_btn = neon.Button(checkpoints_frame, icon="folder", compact=True, command=lambda: browse_directory(checkpoints_entry, "Sélectionner le dossier des checkpoints"), tone="blue")
        checkpoints_btn.pack(side="right", padx=(5, 0))
        checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)

        tk.Label(
            dialog, text=f"Images générées\n{self.ctrl.image_manager.settings.output_dir}",
            bg=neon.PANEL, fg=neon.TEXT, anchor="w", justify="left", wraplength=440,
        ).pack(fill="x", padx=20, pady=(0, 10))

        # Boutons Sauvegarder et Fermer
        btn_frame = tk.Frame(dialog, bg=neon.PANEL)
        btn_frame.pack(fill="x", padx=20, pady=(14, 16))

        def save():
            self.ctrl.image_manager.settings.set_api_url(api_entry.get())
            self.ctrl.image_manager.settings.set_install_dir(install_entry.get())
            self.ctrl.image_manager.settings.set_checkpoints_dir(checkpoints_entry.get())
            
            # Recalculer l'affichage dans le formulaire
            install_entry.delete(0, tk.END)
            install_entry.insert(0, self.ctrl.image_manager.settings.install_dir)
            checkpoints_entry.delete(0, tk.END)
            checkpoints_entry.insert(0, self.ctrl.image_manager.settings.checkpoints_dir)
            
            # Relancer le scan des checkpoints dans un thread
            threading.Thread(target=self._detect_sd_checkpoints_thread, daemon=True).start()
            
            messagebox.showinfo("Succès", "Configuration sauvegardée avec succès !", parent=dialog)
            dialog.destroy()

        save_btn = neon.Button(btn_frame, text="✓ Enregistrer", command=save, tone="primary")
        save_btn.pack(side="left")

        cancel_btn = neon.Button(btn_frame, text="Annuler", command=dialog.destroy, tone="red")
        cancel_btn.pack(side="right")
        width, height = neon.place_dialog(dialog, self.root, width=496)
        dialog.minsize(width, height)
        dialog.deiconify()
        dialog.grab_set()

    def _personal_data_ready(self):
        if storage.writable:
            try:
                storage.check_available()
                return True
            except OSError as exc:
                messagebox.showerror("Données d’Anna", str(exc), parent=self.root)
        else:
            self.show_context_settings_dialog()
        return False

    def _build_data_settings(self, dialog):
        panel = tk.Frame(dialog, bg=neon.PANEL)
        panel.pack(side="top", fill="x", padx=20, pady=(0, 10))
        tk.Label(
            panel, text="Données personnelles", bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 10, "bold"),
        ).pack(anchor="w")
        status = tk.Label(
            panel, bg=neon.PANEL, fg=neon.TEXT, justify="left", wraplength=455, anchor="w",
        )
        status.pack(fill="x", pady=(3, 6))
        database_path = self.ctrl.memory.database_path
        if database_path is not None:
            tk.Label(
                panel, text=f"Mémoire SQLite active\n{database_path}", bg=neon.PANEL,
                fg=neon.TEXT, justify="left", wraplength=455, anchor="w",
            ).pack(fill="x", pady=(0, 6))

        def refresh():
            if storage.cleanup_pending:
                status.config(text=f"{storage.root}\nIl reste des fichiers à retirer de l’ancien dossier.")
                button.config(text="Terminer le nettoyage")
            elif storage.pending_destination is not None:
                status.config(text=f"Déplacement à reprendre vers\n{storage.pending_destination}")
                button.config(text="Reprendre le déplacement")
            else:
                info = "Choisis un dossier vide pour déplacer les anciennes données d’Anna."
                status.config(text=info if storage.legacy_pending else str(storage.root))
                button.config(text="Déplacer mes données…")

        def change():
            if self.generating or self.dictation_busy or self.live_voice_session is not None:
                messagebox.showinfo(
                    "Déplacer mes données", "Attends la fin de l’activité en cours avant de déplacer tes données.",
                    parent=dialog,
                )
                return
            target = storage.pending_destination
            if target is None:
                start = storage.root.parent if storage.root.parent.is_dir() else storage.control
                target = filedialog.askdirectory(
                    parent=dialog, title="Choisir ou créer un dossier vide pour les données d’Anna",
                    initialdir=str(start), mustexist=True,
                )
                if not target:
                    return
            self.moving_data = True
            status.config(text="Déplacement et vérification des données en cours…")
            button.config(state="disabled")
            progress = tk.Toplevel(dialog)
            progress.withdraw()
            progress.title("Déplacer mes données")
            progress.transient(dialog)
            progress.configure(bg=neon.PANEL)
            progress.protocol("WM_DELETE_WINDOW", lambda: None)
            tk.Label(
                progress, text="Anna copie et vérifie les fichiers. Cette étape peut prendre un moment.",
                bg=neon.PANEL, fg=neon.TEXT, wraplength=320, justify="left",
            ).pack(padx=20, pady=20)
            neon.place_dialog(progress, dialog, width=360)
            progress.deiconify()
            progress.grab_set()
            results = Queue()

            def move():
                try:
                    storage.move_to(target)
                except (OSError, RuntimeError, ValueError) as exc:
                    results.put(str(exc))
                else:
                    results.put(None)

            def finished():
                try:
                    error = results.get_nowait()
                except Empty:
                    self.root.after(80, finished)
                    return
                self.moving_data = False
                if not dialog.winfo_exists():
                    return
                progress.destroy()
                dialog.grab_set()
                button.config(state="normal")
                refresh()
                if error:
                    messagebox.showerror("Données d’Anna", error, parent=dialog)
                else:
                    self.ctrl.conversation.resume_learning()
                    messagebox.showinfo("Données d’Anna", f"Dossier de données actif\n{storage.root}", parent=dialog)

            threading.Thread(target=move, name="Anna-data-transfer", daemon=False).start()
            self.root.after(80, finished)

        button = neon.Button(panel, text="Déplacer mes données…", command=change, compact=True, tone="violet")
        button.pack(anchor="w")
        refresh()
        return panel

    def show_context_settings_dialog(self):
        """Affiche une boîte de dialogue pour configurer la mémoire et la taille du contexte."""
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("Réglages de l'application")
        dialog.configure(bg=neon.PANEL)
        dialog.transient(self.root)

        # Titre
        header = tk.Frame(dialog, bg=neon.PANEL)
        header.pack(side="top", fill="x", padx=20, pady=(12, 8))
        tk.Label(header, text="Réglages de l’application", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 11, "bold")).pack(side="left")
        data_panel = self._build_data_settings(dialog)
        neon.Button(
            header, text="Conversation…", command=lambda: self.show_conversation_settings_dialog(dialog),
            compact=True, tone="violet",
        ).pack(side="right")

        # Les actions restent en bas quand le formulaire doit défiler.
        btn_frame = tk.Frame(dialog, bg=neon.PANEL)
        btn_frame.pack(side="bottom", fill="x", padx=20, pady=(8, 12))
        form = ScrollPanel(dialog, background=neon.PANEL)
        form.pack(fill="both", expand=True)
        body = form.body

        # Slider de taille de contexte
        tk.Label(body, text="Nombre de messages récents envoyés mot à mot (contexte chronologique) :", bg=neon.PANEL, fg=neon.TEXT, anchor="w").pack(fill="x", padx=20)
        
        current_size = self.ctrl.settings.get_setting("history_context_size", DEFAULT_HISTORY_CONTEXT_SIZE)
        
        scale = tk.Scale(
            body,
            from_=2,
            to=40,
            orient="horizontal",
            bg=neon.PANEL,
            fg=neon.TEXT,
            troughcolor=neon.BORDER,
            activebackground=neon.BLUE,
            highlightthickness=0,
            bd=2,
            sliderrelief="raised",
            showvalue=True
        )
        scale.pack(fill="x", padx=20, pady=(5, 15))
        scale.set(current_size)

        # Case à cocher pour le tampon de contexte compressé
        current_enable = self.ctrl.settings.get_setting("enable_compressed_context", DEFAULT_ENABLE_COMPRESSED_CONTEXT)
        enable_var = tk.BooleanVar(value=current_enable)
        
        chk = tk.Checkbutton(
            body,
            text="Activer la compression sémantique du contexte (Mémoire Roulante)",
            variable=enable_var,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT,
            relief="flat",
            bd=0
        )
        chk.pack(anchor="w", padx=20, pady=(0, 10))

        # Case à cocher pour le démarrage/arrêt automatique d'Ollama
        current_auto_ollama = self.ctrl.settings.get_setting("enable_auto_ollama", True)
        auto_ollama_var = tk.BooleanVar(value=current_auto_ollama)
        
        chk_ollama = tk.Checkbutton(
            body,
            text="Gérer automatiquement le démarrage/arrêt d'Ollama",
            variable=auto_ollama_var,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT,
            relief="flat",
            bd=0
        )
        chk_ollama.pack(anchor="w", padx=20, pady=(0, 10))

        # Choix de la taille du contexte Ollama en tokens
        from config import DEFAULT_MODEL_CONTEXT_SIZE
        current_model_ctx = self.ctrl.settings.get_setting("model_context_size", DEFAULT_MODEL_CONTEXT_SIZE)
        
        ctx_label = tk.Label(body, text="Fenêtre de contexte Ollama active (tokens) :", bg=neon.PANEL, fg=neon.TEXT, anchor="w")
        ctx_label.pack(fill="x", padx=20, pady=(5, 0))
        
        ctx_options = [2048, 4096, 8192, 16384, 32768, 65536]
        ctx_var = tk.IntVar(value=current_model_ctx)
        
        if current_model_ctx not in ctx_options:
            ctx_options.append(current_model_ctx)
            ctx_options.sort()
            
        ctx_menu = neon.OptionMenu(body, ctx_var, *ctx_options)
        ctx_menu.pack(anchor="w", padx=20, pady=(5, 15))

        # Section STT (Dictée vocale)
        tk.Label(body, text="Dictée vocale (STT)", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 9, "bold")).pack(anchor="w", padx=20, pady=(5, 5))
        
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
                        progress_win.configure(bg=neon.PANEL)
                        progress_win.transient(dialog)
                        progress_win.grab_set()
                        progress_win.geometry(f"+{dialog.winfo_x() + 65}+{dialog.winfo_y() + 120}")
                        progress_win.protocol("WM_DELETE_WINDOW", lambda: None)  # Désactiver la fermeture manuelle
                        
                        tk.Label(
                            progress_win,
                            text="📥 Téléchargement du modèle de dictée...",
                            bg=neon.PANEL,
                            fg=neon.TEXT,
                            font=(neon.FONT, 10, "bold")
                        ).pack(pady=(25, 10))
                        
                        tk.Label(
                            progress_win,
                            text="Veuillez patienter, cela peut prendre un moment...",
                            bg=neon.PANEL,
                            fg=neon.MUTED,
                            font=(neon.FONT, 8, "italic")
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
            body,
            text="Standard (tiny - rapide et léger)",
            variable=stt_var,
            value="tiny",
            command=on_stt_change,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT
        )
        r_tiny.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_small = tk.Radiobutton(
            body,
            text="Amélioré (small - plus précis, recommandé pour le Québec)",
            variable=stt_var,
            value="small",
            command=on_stt_change,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT
        )
        r_small.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_medium = tk.Radiobutton(
            body,
            text="Très précis (medium - ~1.5 Go, excellent pour le français/Québec)",
            variable=stt_var,
            value="medium",
            command=on_stt_change,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT
        )
        r_medium.pack(anchor="w", padx=20, pady=(2, 2))
        
        r_large = tk.Radiobutton(
            body,
            text="Précision maximale (large-v3 - ~3 Go, très lent sur processeur standard)",
            variable=stt_var,
            value="large-v3",
            command=on_stt_change,
            bg=neon.PANEL,
            fg=neon.TEXT,
            selectcolor=neon.FIELD,
            activebackground=neon.PANEL,
            activeforeground=neon.TEXT
        )
        r_large.pack(anchor="w", padx=20, pady=(2, 15))

        tk.Label(
            body, text="Langue préférée en cas de doute (dictée et direct)",
            bg=neon.PANEL, fg=neon.TEXT,
        ).pack(anchor="w", padx=20)
        speech_language = SpeechLanguagePicker(body, self.ctrl.settings.get_preferred_speech_language())
        speech_language.pack(anchor="w", padx=20, pady=(4, 15))

        # Section TTS (Synthèse vocale)
        tk.Label(body, text="Synthèse vocale (TTS)", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 9, "bold")).pack(anchor="w", padx=20, pady=(5, 5))
        
        # Obtenir la voix sélectionnée ou par défaut
        current_voice = self.ctrl.settings.get_setting("selected_tts_voice", "fr_FR-upmc-medium")
        tts_var = tk.StringVar(value=current_voice)
        
        has_tts_deps = self.tts_manager.has_deps if self.tts_manager else False
        
        tts_frame = tk.Frame(body, bg=neon.PANEL)
        tts_frame.pack(fill="x", padx=20, pady=(0, 10))
        
        if not has_tts_deps:
            warn_lbl = tk.Label(tts_frame, text="⚠️ Dépendances de synthèse vocale manquantes.\n(sounddevice, numpy, piper-tts)", bg=neon.PANEL, fg=neon.AMBER, justify="left", anchor="w")
            warn_lbl.pack(anchor="w", pady=(0, 5))
            
            def install_from_dialog():
                dialog.destroy()
                self.install_tts_dependencies()
                
            inst_btn = neon.Button(tts_frame, text="Installer les dépendances", command=install_from_dialog, tone="violet")
            inst_btn.pack(anchor="w")
        else:
            voice_options = {voice_id: info["name"] for voice_id, info in self.tts_manager.PIPER_VOICES.items()}
            
            desc_lbl = tk.Label(tts_frame, text="", bg=neon.PANEL, fg=neon.MUTED, font=(neon.FONT, 8, "italic"), justify="left", anchor="w", wraplength=400)
            
            def update_tts_desc(*args):
                vid = tts_var.get()
                info = self.tts_manager.PIPER_VOICES.get(vid)
                if info:
                    installed = vid in self.tts_manager.get_voices()
                    inst_str = " (Installée)" if installed else " (Non installée)"
                    desc_lbl.config(text=f"Sexe : {info['gender']} | Qualité : {info['realism']} | Taille : {info['size']}{inst_str}\n{info['description']}")
            
            tts_var.trace_add("write", update_tts_desc)
            
            voice_menu = neon.OptionMenu(tts_frame, tts_var, *voice_options.keys(), command=lambda vid: self.select_voice_from_settings(vid, dialog, tts_var))
            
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

        def save():
            try:
                preferred_language = speech_language.get_language()
            except ValueError as exc:
                messagebox.showerror("Langue de transcription", str(exc), parent=dialog)
                speech_language.focus_set()
                return

            self.ctrl.settings.set_setting("history_context_size", int(scale.get()))
            self.ctrl.settings.set_setting("enable_compressed_context", enable_var.get())
            self.ctrl.settings.set_setting("enable_auto_ollama", auto_ollama_var.get())
            self.ctrl.settings.set_setting("model_context_size", int(ctx_var.get()))
            self.ctrl.settings.set_preferred_speech_language(preferred_language)
            
            # Gérer le changement de modèle STT
            old_stt_model = self.ctrl.settings.get_setting("stt_model", "tiny")
            new_stt_model = stt_var.get()
            if old_stt_model != new_stt_model:
                self.ctrl.settings.set_setting("stt_model", new_stt_model)
                if self.stt_manager:
                    # Mettre à jour visuellement le bouton micro de la GUI
                    self.mic_button.set_icon("wait")
                    self.mic_button.config(state="disabled")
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

        save_btn = neon.Button(btn_frame, text="✓ Enregistrer", command=save, tone="primary")
        save_btn.pack(side="left")

        cancel_btn = neon.Button(btn_frame, text="Annuler", command=dialog.destroy, tone="red")
        cancel_btn.pack(side="right")
        dialog.update_idletasks()
        width, height = neon.place_dialog(
            dialog, self.root, width=max(532, body.winfo_reqwidth() + 14),
            height=header.winfo_reqheight() + data_panel.winfo_reqheight() + body.winfo_reqheight()
            + btn_frame.winfo_reqheight() + 54,
        )
        dialog.minsize(width, min(340, height))
        dialog.deiconify()
        dialog.grab_set()

    def show_conversation_settings_dialog(self, parent):
        """Présente les réglages du dialogue, du rythme et de l'accès au Web."""
        settings = self.ctrl.settings
        preferences = settings.get_conversation_preferences()
        dialog = tk.Toplevel(parent)
        dialog.withdraw()
        dialog.title("Préférences de conversation")
        dialog.configure(bg=neon.PANEL)
        dialog.transient(parent)

        tk.Label(
            dialog, text="Préférence de dialogue (facultative)", bg=neon.PANEL, fg=neon.TEXT,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(16, 4))
        style_text = tk.Text(
            dialog, width=48, height=4, wrap="word", bg=neon.FIELD, fg=neon.TEXT,
            insertbackground=neon.TEXT, relief="flat", padx=8, pady=7, bd=0,
            highlightbackground=neon.BORDER, highlightcolor=neon.BLUE, highlightthickness=1,
        )
        style_text.insert("1.0", preferences.style)
        style_text.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        adaptive_pacing = tk.BooleanVar(master=dialog, value=preferences.adaptive_pacing)
        tk.Checkbutton(
            dialog, text="Adapter le débit et les pauses en conversation vocale", variable=adaptive_pacing,
            bg=neon.PANEL, fg=neon.TEXT, selectcolor=neon.FIELD, activebackground=neon.PANEL,
            activeforeground=neon.TEXT,
        ).pack(anchor="w", padx=20)

        web_access = tk.BooleanVar(master=dialog, value=preferences.web_access)
        tk.Checkbutton(
            dialog, text="Autoriser la recherche et la lecture de pages Web", variable=web_access,
            bg=neon.PANEL, fg=neon.TEXT, selectcolor=neon.FIELD, activebackground=neon.PANEL,
            activeforeground=neon.TEXT,
        ).pack(anchor="w", padx=20)

        def close():
            dialog.destroy()
            if parent.winfo_exists():
                parent.grab_set()

        def save():
            settings.set_conversation_preferences(ConversationPreferences(
                style=style_text.get("1.0", "end-1c"),
                adaptive_pacing=adaptive_pacing.get(),
                web_access=web_access.get(),
            ))
            close()

        buttons = tk.Frame(dialog, bg=neon.PANEL)
        buttons.pack(fill="x", padx=20, pady=(12, 16))
        neon.Button(
            buttons, text="Enregistrer", command=save, tone="primary",
        ).pack(side="left")
        neon.Button(
            buttons, text="Annuler", command=close, tone="red",
        ).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda _event: close())
        width, height = neon.place_dialog(dialog, parent, width=470)
        dialog.minsize(width, height)
        dialog.deiconify()
        dialog.grab_set()
        style_text.focus_set()

    def _set_image_button_active(self, active):
        self.sd_generate_button.config(text="Mode image actif" if active else "Générer une image")
        self.sd_generate_button.set_tone("primary" if active else "violet")

    def toggle_image_generation_mode(self):
        """Bascule le mode de génération d'image de façon conversationnelle (LLM-First)."""
        if not self._personal_data_ready():
            return
        if self.ctrl.image_manager.is_active():
            # 1. Annuler la session dans le contrôleur principal (MVC)
            self.ctrl.image_manager.cancel_session()
            
            # 2. Restaurer l'apparence d'origine du bouton et notifier dans le chat
            self._set_image_button_active(False)
            self.append_chat("Système", "[🎨 MODE IMAGE DÉSACTIVÉ] Retour au mode discussion standard.")
        else:
            # 1. Démarrer la session dans le contrôleur principal (MVC)
            self.ctrl.start_image_session()
            
            # 2. Mettre à jour visuellement le bouton et notifier l'utilisateur dans le chat
            self._set_image_button_active(True)
            self.append_chat("Système", "[🎨 MODE IMAGE ACTIVÉ] Décrivez l'image que vous souhaitez générer ci-dessous. (ex: 'Un petit chat astronaute'). Réappuyez sur ce bouton pour désactiver le mode.")

    def show_image_proposal_block(self, proposal, system_message):
        """Affiche une carte de pré-génération stylisée avec tous les paramètres SD, directement dans le chat."""
        self.chat_area.config(state='normal')
        
        # Cadre principal avec bordure violette
        card_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.VIOLET, highlightthickness=1, bd=0, padx=15, pady=12)
        
        # En-tête
        title = tk.Label(card_frame, text="🎨 PROPOSITION DE PARAMÈTRES IMAGE", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 10, "bold"), anchor="w")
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
            row = tk.Frame(card_frame, bg=neon.PANEL)
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg=neon.PANEL, fg=neon.BLUE, font=(neon.FONT, 9, "bold"), anchor="w", width=16)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)

        # Message d'instruction
        msg_lbl = tk.Label(card_frame, text=f"\n💬 {system_message}", bg=neon.PANEL, fg="#a0a0a0", font=(neon.FONT, 9, "italic"), justify="left", wraplength=450)
        msg_lbl.pack(fill="x", pady=(5, 0))
        
        # Insertion dans le chat
        self._append_chat_window(card_frame)
        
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
                with Image.open(image_path) as img:
                    img.thumbnail((350, 350), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(img)
            except Exception as e:
                print(f"[GUI ERROR] Erreur lors du rendu de l'image physique : {e}")

        # 2. Création de la carte stylisée (bordure violette pour la génération réelle)
        card_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.VIOLET, highlightthickness=1, bd=0, padx=15, pady=12)
        
        # En-tête de la carte
        title = tk.Label(card_frame, text="✨ GÉNÉRATION D'IMAGE RÉELLE TERMINÉE ✨", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 8))
        
        # 3. Widget d'affichage de l'image (avec sauvegarde de la référence Tkinter)
        if photo:
            img_label = tk.Label(card_frame, image=photo, bg=neon.PANEL, cursor="hand2")
            img_label.pack(pady=10)
            filename = os.path.basename(image_path)
            img_label.bind("<Button-1>", lambda event: self.open_image_directory(storage.path(f"{OUTPUT_IMAGES}/{filename}")))
            card_frame.photo = photo  # Prévention stricte du garbage collection
        else:
            err_label = tk.Label(card_frame, text="⚠️ Impossible d'afficher l'image physique.", bg=neon.PANEL, fg=neon.RED, font=(neon.FONT, 10, "italic"))
            err_label.pack(pady=10)

        # 4. Panneau des métadonnées de génération (Seed, Checkpoint, Sampler, etc.)
        details_frame = tk.Frame(card_frame, bg=neon.PANEL)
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
            row = tk.Frame(details_frame, bg=neon.PANEL)
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg=neon.PANEL, fg=neon.BLUE, font=(neon.FONT, 9, "bold"), anchor="w", width=15)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)

        # 5. Insertion en tant que fenêtre en ligne dans la chat_area
        self._append_chat_window(card_frame)
        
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
        self.progress_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.BLUE, highlightthickness=1, bd=0, padx=15, pady=10)
        
        # Label de statut/progression
        self.progress_label = tk.Label(
            self.progress_frame, 
            text="🎨 Connexion à Stable Diffusion en cours...", 
            bg=neon.PANEL,
            fg=neon.BLUE,
            font=(neon.FONT, 10, "bold")
        )
        self.progress_label.pack(side="left")
        
        # Insertion en tant que fenêtre en ligne dans la chat_area
        self._append_chat_window(self.progress_frame)
        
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
        card_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.RED, highlightthickness=1, bd=0, padx=15, pady=12)
        
        # En-tête de l'erreur
        header = tk.Label(card_frame, text=f"❌ {title}", bg=neon.PANEL, fg=neon.RED, font=(neon.FONT, 10, "bold"), anchor="w")
        header.pack(fill="x", pady=(0, 5))
        
        # Message explicatif de l'erreur
        msg_lbl = tk.Label(card_frame, text=message, bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 9), anchor="w", justify="left", wraplength=450)
        msg_lbl.pack(fill="x")
        
        # Insertion en ligne
        self._append_chat_window(card_frame)
        
        self.chat_area.config(state='disabled')
        self.chat_area.yview(tk.END)

    def show_image_simulation_block(self, result_content):
        """Affiche une carte de simulation finale de génération d'image, avec un placeholder graphique et canvas."""
        self.chat_area.config(state='normal')
        
        # Cadre principal avec bordure cyan
        card_frame = tk.Frame(self.chat_area, bg=neon.PANEL, highlightbackground=neon.BLUE, highlightthickness=1, bd=0, padx=15, pady=12)
        
        # En-tête
        title = tk.Label(card_frame, text="✨ SIMULATION DE GÉNÉRATION D'IMAGE TERMINÉE ✨", bg=neon.PANEL, fg=neon.BLUE, font=(neon.FONT, 10, "bold"), anchor="w")
        title.pack(fill="x", pady=(0, 8))
        
        # Canvas simulant l'affichage de l'image
        canvas_width = 300
        canvas_height = 180
        canvas = tk.Canvas(card_frame, width=canvas_width, height=canvas_height, bg=neon.FIELD, highlightthickness=1, highlightbackground=neon.BORDER)
        canvas.pack(pady=10)
        
        # On dessine un motif stylisé sur le canvas pour simuler le rendu d'une image
        canvas.create_rectangle(10, 10, canvas_width-10, canvas_height-10, outline=neon.VIOLET, width=1, dash=(5, 3))
        canvas.create_text(canvas_width/2, canvas_height/2 - 15, text="[ IMAGE SIMULÉE ]", fill=neon.BLUE, font=(neon.FONT, 10, "bold"))
        prompt_preview = result_content["params"].get("prompt", "")
        if len(prompt_preview) > 35:
            prompt_preview = prompt_preview[:35] + "..."
        canvas.create_text(canvas_width/2, canvas_height/2 + 15, text=prompt_preview, fill=neon.MUTED, font=(neon.FONT, 8, "italic"), width=250)

        # Récapitulatif
        details_frame = tk.Frame(card_frame, bg=neon.PANEL)
        details_frame.pack(fill="x", pady=(5, 0))
        
        details = [
            ("Prompt Final :", result_content["params"].get("prompt", "")),
            ("Checkpoint :", result_content["params"].get("checkpoint", "")),
            ("Seed finale :", str(result_content["params"].get("seed", ""))),
            ("Steps :", str(result_content["params"].get("steps", ""))),
            ("Statut :", "SIMULATION UNIQUEMENT (V0 - Prête pour la V1 API WebUI)")
        ]
        
        for label, val in details:
            row = tk.Frame(details_frame, bg=neon.PANEL)
            row.pack(fill="x", pady=2)
            lbl = tk.Label(row, text=f"• {label} ", bg=neon.PANEL, fg=neon.VIOLET, font=(neon.FONT, 9, "bold"), anchor="w", width=15)
            lbl.pack(side="left")
            val_lbl = tk.Label(row, text=val, bg=neon.PANEL, fg=neon.TEXT, font=(neon.FONT, 9), anchor="w", justify="left", wraplength=450)
            val_lbl.pack(side="left", fill="x", expand=True)
            
        # Insertion dans le chat
        self._append_chat_window(card_frame)
        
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
        if self.moving_data:
            return
        if self.live_voice_session is not None:
            self.close_after_live_voice = True
            self._stop_live_voice()
            return
        if self.avatar_job is not None:
            self.root.after_cancel(self.avatar_job)
        if self.avatar_player:
            self.avatar_player.stop.set()
        if self.tts_manager and self.tts_manager.has_deps:
            self.tts_manager.stop()
        self.ctrl.conversation.close()
        self.model_loading.close()
        try:
            debug_export_service.restore_terminal_capture()
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()
