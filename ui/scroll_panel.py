"""Scrollable Tk frame for rows of attachments and tall settings forms."""

import tkinter as tk
from tkinter import ttk


class ScrollPanel(tk.Frame):
    def __init__(self, parent, *, background, horizontal=False):
        super().__init__(parent, bg=background)
        self.horizontal = horizontal
        self.canvas = tk.Canvas(self, bg=background, bd=0, highlightthickness=0,
                                width=1, height=1 if horizontal else 64, takefocus=False)
        self.body = tk.Frame(self.canvas, bg=background)
        self.content = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        orient = "horizontal" if horizontal else "vertical"
        self.view = self.canvas.xview if horizontal else self.canvas.yview
        self.scrollbar = ttk.Scrollbar(self, orient=orient, command=self.view)
        if horizontal:
            self.canvas.configure(xscrollcommand=self.scrollbar.set)
        else:
            self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<Map>", self._resize)
        self.body.bind("<Configure>", self._resize)

        # Handle scrolling while the pointer or keyboard focus is on a child.
        window = self.winfo_toplevel()
        window.bind("<MouseWheel>", self._on_wheel, add="+")
        window.bind("<Button-4>", self._on_wheel, add="+")
        window.bind("<Button-5>", self._on_wheel, add="+")
        window.bind("<FocusIn>", self._reveal_focus, add="+")

    def _resize(self, _event=None):
        if self.horizontal:
            span = self.body.winfo_reqwidth()
            viewport = self.canvas.winfo_width()
            height = self.body.winfo_reqheight()
            self.canvas.configure(height=height, scrollregion=(0, 0, span, height))
        else:
            span = self.body.winfo_reqheight()
            viewport = self.canvas.winfo_height()
            width = self.canvas.winfo_width()
            self.canvas.configure(scrollregion=(0, 0, width, span))
            self.canvas.itemconfigure(self.content, width=width)

        if span > viewport:
            if not self.scrollbar.winfo_manager():
                side, fill = ("bottom", "x") if self.horizontal else ("right", "y")
                self.scrollbar.pack(side=side, fill=fill, before=self.canvas)
        elif self.scrollbar.winfo_manager():
            self.scrollbar.pack_forget()
            self.view("moveto", 0)

    def _contains(self, widget):
        path = str(widget)
        return path == str(self) or path.startswith(f"{self}.")

    def _on_wheel(self, event):
        if not self._contains(event.widget) or not self.scrollbar.winfo_ismapped():
            return
        up = event.num == 4 or (event.num != 5 and event.delta > 0)
        self.view("scroll", -1 if up else 1, "units")
        return "break"

    def _reveal_focus(self, event):
        widget = event.widget
        if not str(widget).startswith(f"{self.body}.") or not self.scrollbar.winfo_ismapped():
            return
        if self.horizontal:
            offset = widget.winfo_rootx() - self.body.winfo_rootx()
            size, span = widget.winfo_width(), self.body.winfo_width()
            start, end = self.canvas.canvasx(0), self.canvas.canvasx(self.canvas.winfo_width())
        else:
            offset = widget.winfo_rooty() - self.body.winfo_rooty()
            size, span = widget.winfo_height(), self.body.winfo_height()
            start, end = self.canvas.canvasy(0), self.canvas.canvasy(self.canvas.winfo_height())
        if offset < start:
            self.view("moveto", offset / span)
        elif offset + size > end:
            self.view("moveto", (offset + size - (end - start)) / span)
