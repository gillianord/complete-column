from __future__ import annotations

"""Modal dialog asking for ADCP orientation and model after a raw-data file is chosen."""

import tkinter as tk
from tkinter import ttk

from cc_library.mooring import ADCP_MODELS
from cc_library.ui.schematic import instrument_image

PREVIEW_HEIGHT_PX = 140


class InstrumentSetupDialog(tk.Toplevel):
    """Returns (up_looking, model) via ask(), or None when cancelled."""

    def __init__(self, parent, file_label: str, default_model: str | None = None):
        super().__init__(parent)
        self.title("ADCP setup")
        self.resizable(False, False)
        self.transient(parent)
        self.result = None

        content = ttk.Frame(self, padding=12)
        content.pack(fill=tk.BOTH, expand=True)

        ttk.Label(content, text=f"File: {file_label}", font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )

        orientation = ttk.LabelFrame(content, text="Orientation", padding=8)
        orientation.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        self.up_looking = tk.BooleanVar(value=True)
        ttk.Radiobutton(
            orientation, text="Up-looking", variable=self.up_looking, value=True,
            command=self._update_preview,
        ).pack(anchor="w")
        ttk.Radiobutton(
            orientation, text="Down-looking", variable=self.up_looking, value=False,
            command=self._update_preview,
        ).pack(anchor="w")

        ttk.Label(orientation, text="ADCP model:").pack(anchor="w", pady=(10, 2))
        models = list(ADCP_MODELS)
        self.model = tk.StringVar(value=default_model if default_model in ADCP_MODELS else models[0])
        combo = ttk.Combobox(
            orientation, textvariable=self.model, values=models, state="readonly", width=34
        )
        combo.pack(anchor="w")
        combo.bind("<<ComboboxSelected>>", lambda _event: self._update_preview())

        self.preview = ttk.Label(content)
        self.preview.grid(row=1, column=1, sticky="n")
        self._preview_photo = None

        buttons = ttk.Frame(content)
        buttons.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="OK", command=self._on_ok, width=10).pack(side=tk.LEFT, padx=4)
        ttk.Button(buttons, text="Cancel", command=self.destroy, width=10).pack(side=tk.LEFT)

        self.bind("<Return>", lambda _event: self._on_ok())
        self.bind("<Escape>", lambda _event: self.destroy())
        self._update_preview()

    def _update_preview(self):
        from PIL import ImageTk

        image = instrument_image(
            self.model.get(), not self.up_looking.get(), height_px=PREVIEW_HEIGHT_PX
        )
        self._preview_photo = ImageTk.PhotoImage(image)
        self.preview.configure(image=self._preview_photo)

    def _on_ok(self):
        self.result = (bool(self.up_looking.get()), self.model.get())
        self.destroy()

    @classmethod
    def ask(cls, parent, file_label: str, default_model: str | None = None):
        dialog = cls(parent, file_label, default_model)
        dialog.grab_set()
        dialog.focus_force()
        parent.wait_window(dialog)
        return dialog.result
