"""Shared colours and native Tk controls for Anna's neon interface."""

import tkinter as tk
from tkinter import ttk


BACKGROUND = "#080d19"
PANEL = "#10192b"
FIELD = "#0b1323"
BORDER = "#283a56"
TEXT = "#e6efff"
MUTED = "#9bafca"
BLUE = "#71d5ff"
RED = "#ff859c"
VIOLET = "#bea8ff"
AMBER = "#ffd196"
GREEN = "#90e5b4"
FONT = "Segoe UI"
MONO = "Consolas"

# Upper face, lower face, illuminated edge.
BUTTON_COLOURS = {
    "blue": ("#214166", "#132644", "#54bbfa"),
    "primary": ("#235d99", "#1a3670", "#83e0ff"),
    "red": ("#542741", "#351a31", "#ff7195"),
    "violet": ("#3e3263", "#261e43", "#b49afd"),
    "amber": ("#4c392d", "#302521", "#f8c781"),
}


def _button_image(top, bottom, edge, state):
    """Draw one stretchable button face with a soft halo and a lit bevel."""
    from PIL import Image, ImageColor, ImageDraw, ImageFilter

    scale = 3
    width, height = 34 * scale, 30 * scale
    pressed = state == "pressed"
    highlighted = state in ("hover", "focus")
    disabled = state == "disabled"
    if disabled:
        top, bottom, edge = "#1c2a40", "#131c2d", "#354762"

    box = (4 * scale, (4 if pressed else 3) * scale,
           width - 4 * scale - 1, height - (4 if pressed else 5) * scale - 1)
    shape = Image.new("L", (width, height))
    ImageDraw.Draw(shape).rounded_rectangle(box, radius=6 * scale, fill=255)
    alpha = 158 if highlighted else 88
    glow = shape.point(lambda value: value * alpha // 255)
    image = Image.new("RGBA", shape.size, edge)
    image.putalpha(glow.filter(ImageFilter.GaussianBlur(2.6 * scale)))
    if disabled:
        image = Image.new("RGBA", shape.size)

    if not pressed:
        ImageDraw.Draw(image).rounded_rectangle(
            (box[0], box[1] + 2 * scale, box[2], box[3] + 2 * scale),
            radius=6 * scale, fill="#060b16",
        )

    upper, lower, accent = map(ImageColor.getrgb, (top, bottom, edge))
    if highlighted:
        upper = tuple(round(base * 0.77 + light * 0.23) for base, light in zip(upper, accent))
    if pressed:
        upper = lower
    face = Image.new("RGBA", shape.size)
    pen = ImageDraw.Draw(face)
    for y in range(box[1], box[3] + 1):
        t = (y - box[1]) / (box[3] - box[1])
        colour = tuple(round(a * (1 - t) + b * t) for a, b in zip(upper, lower))
        pen.line((box[0], y, box[2], y), fill=colour)
    face.putalpha(shape)
    image.alpha_composite(face)
    outline = accent if highlighted else tuple(round(a * 0.66 + b * 0.34) for a, b in zip(accent, lower))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle(box, radius=6 * scale, outline=outline, width=scale)
    if not disabled:
        lip = tuple(round(a * 0.67 + b * 0.33) for a, b in zip(accent, upper))
        pen.line((box[0] + 7 * scale, box[1] + scale, box[2] - 7 * scale, box[1] + scale), fill=lip)
    return image.resize((34, 30), Image.Resampling.LANCZOS)


def _make_icons(root):
    """Render the small line icons used on the primary controls."""
    from PIL import Image, ImageDraw, ImageTk

    icons = {}
    for name in ("speaker", "image", "folder", "close", "copy", "settings",
                 "refresh", "voice", "mic", "recording", "wait", "send", "search"):
        icon = Image.new("RGBA", (72, 72))
        draw = ImageDraw.Draw(icon)

        def line(*points, colour=TEXT):
            draw.line([(x * 4, y * 4) for x, y in points], fill=colour, width=6, joint="curve")

        def outline(box, kind="ellipse", colour=TEXT):
            getattr(draw, kind)(tuple(value * 4 for value in box), outline=colour, width=6)

        if name == "speaker":
            line((2, 7), (5, 7), (9, 4), (9, 14), (5, 11), (2, 11), (2, 7))
            draw.arc((28, 18, 60, 54), -70, 70, fill=BLUE, width=6)
        elif name == "image":
            outline((2.5, 3.5, 15.5, 14.5), "rectangle")
            line((4, 12), (7, 9), (10, 12), (13, 8), (15, 10))
            draw.ellipse((41, 21, 49, 29), fill=BLUE)
        elif name == "folder":
            line((2, 14), (2, 5), (7, 5), (8.5, 7), (15.5, 7), (15.5, 14), (2, 14))
        elif name == "close":
            line((5, 5), (13, 13))
            line((13, 5), (5, 13))
        elif name == "copy":
            outline((6, 6, 14.5, 15.5), "rectangle")
            line((3.5, 12), (3.5, 3), (11, 3))
        elif name == "settings":
            outline((4, 4, 14, 14))
            outline((7, 7, 11, 11))
            for points in (((9, 2), (9, 4)), ((9, 14), (9, 16)), ((2, 9), (4, 9)), ((14, 9), (16, 9)),
                           ((4, 4), (5.5, 5.5)), ((12.5, 12.5), (14, 14)),
                           ((4, 14), (5.5, 12.5)), ((12.5, 5.5), (14, 4))):
                line(*points)
        elif name in ("refresh", "wait"):
            colour = AMBER if name == "wait" else TEXT
            draw.arc((13, 13, 59, 59), 45, 338, fill=colour, width=6)
            line((14.5, 3.5), (14.5, 8), (10.5, 7.5), colour=colour)
        elif name == "voice":
            for x, y in ((3, 7), (6, 5), (9, 3), (12, 6), (15, 8)):
                line((x, y), (x, 18 - y))
        elif name == "mic":
            draw.rounded_rectangle((27, 10, 45, 43), radius=9, outline=TEXT, width=6)
            draw.arc((18, 18, 54, 52), 0, 180, fill=TEXT, width=6)
            line((9, 13), (9, 16))
            line((6.5, 16), (11.5, 16))
        elif name == "recording":
            draw.ellipse((15, 15, 57, 57), fill=RED)
        elif name == "send":
            line((3, 8), (15, 3), (11, 15), (8.5, 9.5), (3, 8), (15, 3))
        elif name == "search":
            outline((3, 3, 12, 12))
            line((10.5, 10.5), (15, 15))
        icon = icon.resize((18, 18), Image.Resampling.LANCZOS)
        muted = icon.copy()
        muted.putalpha(icon.getchannel("A").point(lambda value: value * 2 // 3))
        icons[name] = (ImageTk.PhotoImage(icon, master=root), "disabled", ImageTk.PhotoImage(muted, master=root))
    return icons


def install(root: tk.Tk) -> None:
    """Install the palette and reusable controls on this Tk interpreter."""
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=BACKGROUND)
    root.option_add("*Font", (FONT, 10))
    root.option_add("*selectBackground", "#284f79")
    root.option_add("*selectForeground", TEXT)
    root.option_add("*insertBackground", TEXT)

    for axis in ("Vertical", "Horizontal"):
        name = f"{axis}.TScrollbar"
        style.layout(name, [(f"{axis}.Scrollbar.trough", {
            "sticky": "nswe", "children": [(f"{axis}.Scrollbar.thumb", {"sticky": "nswe"})],
        })])
        style.configure(name, width=8, gripcount=0, borderwidth=0, troughcolor=FIELD,
                        background="#304566", lightcolor="#304566", darkcolor="#304566",
                        bordercolor="#304566")
        style.map(name, background=[("active", "#5077a6"), ("pressed", "#5c95c0")])
    images = root.neon_images = []
    root.neon_icons = {}
    # The startup dependency checker also uses this theme when Pillow is absent.
    try:
        from PIL import Image, ImageTk
    except ImportError:
        ImageTk = None
    if ImageTk is not None:
        root.neon_icons = _make_icons(root)

    for tone, colours in BUTTON_COLOURS.items():
        textured = ImageTk is not None
        textures = {
            state: _button_image(*colours, state) for state in ("normal", "hover", "focus", "pressed", "disabled")
        } if textured else {}
        for surface in (BACKGROUND, PANEL):
            if textured:
                faces = {}
                for state, texture in textures.items():
                    # Blend the blur onto the panel before Tk draws the stretched image.
                    background = Image.new("RGBA", texture.size, surface)
                    background.alpha_composite(texture)
                    faces[state] = ImageTk.PhotoImage(background.convert("RGB"), master=root)
                images.extend(faces.values())
                border = _face_element(tone, surface)
                style.element_create(
                    border, "image", faces["normal"],
                    ("disabled", faces["disabled"]), ("pressed", faces["pressed"]),
                    ("focus", faces["focus"]), ("active", faces["hover"]),
                    border=11, padding=0, sticky="nswe",
                )
            for compact in (False, True):
                name = _button_style(tone, compact, surface)
                if textured:
                    style.layout(name, [(border, {"sticky": "nswe", "children": [
                        ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]}),
                    ]})])
                style.configure(name, foreground=TEXT, background=surface if textured else colours[1],
                                bordercolor=colours[2], font=(FONT, 9, "bold"),
                                padding=(9, 5) if compact else (13, 7), anchor="center")
                style.map(name, foreground=[("disabled", "#8b9eb9")])
                if not textured:
                    style.map(name, background=[("disabled", "#172236"), ("pressed", colours[1]), ("active", colours[0])])

    menu = "Neon.TMenubutton"
    style.layout(menu, [(_face_element("blue", PANEL) if ImageTk is not None else "Menubutton.border", {
        "sticky": "nswe", "children": [("Menubutton.padding", {
            "sticky": "nswe", "children": [
                ("Menubutton.indicator", {"side": "right", "sticky": ""}),
                ("Menubutton.label", {"sticky": "w"}),
            ],
        })],
    })])
    style.configure(menu, foreground=TEXT, background=PANEL, arrowcolor=BLUE,
                    font=(FONT, 9), padding=(11, 5))
    style.map(menu, foreground=[("disabled", MUTED)])


def _button_style(tone, compact, surface):
    return f"{'Panel' if surface == PANEL else 'Window'}.{'Compact.' if compact else ''}{tone.title()}.Neon.TButton"


def _face_element(tone, surface):
    return f"Anna.{tone}.{'panel' if surface == PANEL else 'window'}.face"


class Button(ttk.Button):
    """Keep Tk button bindings and commands while applying the shared style."""

    def __init__(self, parent, *, tone="blue", compact=False, icon=None, **options):
        self.compact = compact
        self.surface = PANEL if parent.cget("background") == PANEL else BACKGROUND
        options.setdefault("cursor", "hand2")
        options.setdefault("width", 0)
        super().__init__(parent, style=_button_style(tone, compact, self.surface), **options)
        if icon:
            self.set_icon(icon)

    def set_tone(self, tone):
        self.configure(style=_button_style(tone, self.compact, self.surface))

    def set_icon(self, name):
        image = self._root().neon_icons.get(name, "")
        self.configure(image=image, compound="left")


def style_menu(menu):
    menu.configure(bg=PANEL, fg=TEXT, activebackground="#253e60", activeforeground=TEXT,
                   disabledforeground=MUTED, relief="flat", bd=1)


class OptionMenu(ttk.OptionMenu):
    def __init__(self, parent, variable, *values, **options):
        super().__init__(parent, variable, None, *values, direction="below",
                         style="Neon.TMenubutton", **options)
        self.configure(cursor="hand2")
        style_menu(self["menu"])


def text_with_scrollbar(parent, *, horizontal=False, **options):
    """Create a text widget with themed scrollbars shown when needed."""
    background = options.get("bg", FIELD)
    frame = tk.Frame(parent, bg=background)
    view = tk.Frame(frame, bg=background)
    view.pack(fill="both", expand=True)
    text = tk.Text(view, **options)
    text.pack(side="left", fill="both", expand=True)

    _attach_scrollbar(text, view, "vertical", before=text, side="right", fill="y")
    if horizontal:
        _attach_scrollbar(text, frame, "horizontal", before=view, side="bottom", fill="x")
    return frame, text


def _attach_scrollbar(text, parent, orient, **packing):
    horizontal = orient == "horizontal"
    scrollbar = ttk.Scrollbar(parent, orient=orient, command=text.xview if horizontal else text.yview)

    def sync(first, last):
        scrollbar.set(first, last)
        if float(first) == 0 and float(last) == 1:
            scrollbar.pack_forget()
        elif not scrollbar.winfo_manager():
            scrollbar.pack(**packing)

    text.configure(**{"xscrollcommand" if horizontal else "yscrollcommand": sync})


def place_dialog(dialog, parent, *, width=0, height=0):
    """Size a dialog to its content and center it within the display."""
    dialog.update_idletasks()
    screen_width, screen_height = dialog.winfo_screenwidth(), dialog.winfo_screenheight()
    width = min(max(width, dialog.winfo_reqwidth()), screen_width - 32)
    height = min(max(height, dialog.winfo_reqheight()), screen_height - 90)
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    x = max(0, min(x, screen_width - width - 16))
    y = max(0, min(y, screen_height - height - 90))
    dialog.geometry(f"{width}x{height}+{x}+{y}")
    return width, height
