from __future__ import annotations

"""Control panel: choose the dataset shown in the stacked heatmaps."""

import tkinter as tk
from tkinter import ttk

from cc_library.constants import FILTER_DATASET_COLUMN_HEADERS, FILTER_DATASET_COLUMNS

DEFAULT_VIEW = "velocity"


class ControlPanel(ttk.LabelFrame):
    def __init__(self, master, on_view_changed):
        super().__init__(master, text="Control Panel", padding=5)
        self.on_view_changed = on_view_changed
        self.view_var = tk.StringVar(value=DEFAULT_VIEW)

        datasets = ttk.LabelFrame(self, text="Datasets (heatmaps)", padding=5)
        datasets.grid(row=0, column=0, sticky="nw", padx=5, pady=5)
        self.radios = {}
        for column, (views, header) in enumerate(
            zip(FILTER_DATASET_COLUMNS, FILTER_DATASET_COLUMN_HEADERS)
        ):
            if header:
                ttk.Label(datasets, text=header, font=("TkDefaultFont", 9, "bold")).grid(
                    row=0, column=column, sticky="w", padx=(0, 12)
                )
            for row, (view, label) in enumerate(views, start=1):
                radio = ttk.Radiobutton(
                    datasets, text=label, variable=self.view_var, value=view,
                    command=self._on_changed,
                )
                radio.grid(row=row, column=column, sticky="w", padx=(0, 12))
                self.radios[view] = radio

    @property
    def view(self) -> str:
        return self.view_var.get()

    def _on_changed(self):
        self.on_view_changed(self.view)

    def refresh(self, instruments):
        """Enable datasets present in at least one loaded ADCP."""
        loaded = set()
        for instrument in instruments:
            loaded.update(instrument.datasets.keys())
        for view, radio in self.radios.items():
            radio.state(["!disabled"] if view in loaded else ["disabled"])
        if loaded and self.view not in loaded:
            available = [view for view in self.radios if view in loaded]
            fallback = DEFAULT_VIEW if DEFAULT_VIEW in loaded else next(iter(available), DEFAULT_VIEW)
            self.view_var.set(fallback)
