import tkinter as tk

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
