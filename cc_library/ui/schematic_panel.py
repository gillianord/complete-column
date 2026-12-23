from __future__ import annotations

"""Scrollable mooring schematic whose width grows with the number of ADCPs."""

import tkinter as tk
from tkinter import ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from cc_library.ui.schematic import draw_mooring_schematic, schematic_figure_width_px


class SchematicPanel(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.layout = None
        self.unified = False
        self.lang = "en"
        self._redraw_job = None

        self.figure = Figure(figsize=(3, 4), layout="constrained")
        self.ax = self.figure.add_subplot()

        self.viewport = tk.Canvas(self, highlightthickness=0, background="white")
        self.x_scroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.viewport.xview)
        self.viewport.configure(xscrollcommand=self.x_scroll.set)

        self.canvas = FigureCanvasTkAgg(self.figure, master=self.viewport)
        self._window = self.viewport.create_window(
            0, 0, window=self.canvas.get_tk_widget(), anchor="nw"
        )
        self.toolbar = NavigationToolbar2Tk(self.canvas, self, pack_toolbar=False)
        self.toolbar.update()

        self.toolbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.x_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.viewport.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.viewport.bind("<Configure>", lambda _event: self._apply_size())
        # Instrument images have a fixed pixel size, so axis limits depend on the figure size.
        self.canvas.mpl_connect("resize_event", lambda _event: self._schedule_redraw())

    def set_layout(self, layout, unified: bool = False):
        self.layout = layout
        self.unified = unified
        self._apply_size()
        self._schedule_redraw()

    def set_language(self, lang: str):
        if lang != self.lang:
            self.lang = lang
            self.redraw_selection()

    def redraw_selection(self, unified: bool | None = None):
        """Redraw kept/discarded cell styling while preserving any active zoom."""
        if unified is not None:
            self.unified = unified
        if self.layout is None or not self.layout.placements:
            self._schedule_redraw()
            return
        xlim = self.ax.get_xlim()
        ylim = self.ax.get_ylim()
        draw_mooring_schematic(self.ax, self.layout, self.unified, self.lang)
        self.ax.set_xlim(xlim)
        self.ax.set_ylim(ylim)
        self.canvas.draw_idle()

    def _apply_size(self):
        height = max(self.viewport.winfo_height(), 1)
        if self.layout is None or not self.layout.placements:
            width = max(self.viewport.winfo_width(), 1)
        else:
            width = int(round(schematic_figure_width_px(self.layout, self.figure.dpi)))
        self.viewport.itemconfigure(self._window, width=width, height=height)
        self.viewport.configure(scrollregion=(0, 0, width, height))

    def _schedule_redraw(self):
        if self._redraw_job is not None:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(100, self._redraw)

    def _redraw(self):
        self._redraw_job = None
        draw_mooring_schematic(self.ax, self.layout, self.unified, self.lang)
        # Reset the toolbar's home/back history to the new drawing.
        self.toolbar.update()
        self.canvas.draw_idle()
