from __future__ import annotations

"""Panel to shift each ADCP's cell centers (+/- half a cell) so cells line up."""

import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np

from cc_library.mooring import aligned_cell_centers, cell_gaps
from cc_library.ui.schematic import gap_label

OFFSET_STEP_M = 0.1


def offset_choices(cell_size: float) -> list[str]:
    """Shifts from -cell_size/2 to +cell_size/2 in OFFSET_STEP_M steps."""
    half = cell_size / 2.0
    values = np.round(np.arange(-half, half + OFFSET_STEP_M / 2, OFFSET_STEP_M), 1)
    return [f"{value:.1f}" for value in values]


class AdjustCellsPanel(ttk.LabelFrame):
    """Pick an ADCP, choose a vertical shift for its cell centers, and apply it."""

    def __init__(self, master, on_apply):
        """on_apply(instruments, offset) sets center_offset on each instrument."""
        super().__init__(master, text="Adjust cell centers", padding=5)
        self.on_apply = on_apply
        self._placements = []
        self._alignments = []
        self._gaps = []

        ttk.Label(self, text="ADCP:").grid(row=0, column=0, sticky="w")
        self.adcp_var = tk.StringVar()
        self.adcp_combo = ttk.Combobox(
            self, textvariable=self.adcp_var, state="readonly", width=28
        )
        self.adcp_combo.grid(row=0, column=1, columnspan=2, sticky="w", pady=2)
        self.adcp_combo.bind("<<ComboboxSelected>>", lambda _event: self._on_adcp_selected())

        ttk.Label(self, text="Shift (m, + = up):").grid(row=1, column=0, sticky="w")
        self.offset_var = tk.StringVar(value="0.0")
        self.offset_spin = ttk.Spinbox(
            self, textvariable=self.offset_var, values=offset_choices(1.0),
            width=7, wrap=False,
        )
        self.offset_spin.grid(row=1, column=1, sticky="w", pady=2)
        ttk.Button(self, text="Apply", command=self._on_apply).grid(
            row=1, column=2, sticky="w", padx=(6, 0)
        )
        ttk.Button(self, text="Reset all", command=self._on_reset_all).grid(
            row=2, column=2, sticky="w", padx=(6, 0), pady=(2, 0)
        )

        self.info = tk.StringVar()
        ttk.Label(self, textvariable=self.info, justify=tk.LEFT, wraplength=290).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(4, 0)
        )
        self._set_enabled(False)

    def _set_enabled(self, enabled: bool):
        for widget in (self.adcp_combo, self.offset_spin):
            widget.state(["!disabled"] if enabled else ["disabled"])
        if enabled:
            self.adcp_combo.state(["readonly"])

    def _selected_instrument(self):
        index = self.adcp_combo.current()
        if index < 0 or index >= len(self._placements):
            return None
        return self._placements[index].instrument

    def refresh(self, layout):
        """Rebuild the ADCP list (shallow -> deep), keeping the current selection."""
        current = self._selected_instrument()
        self._placements = [] if layout is None else list(layout.placements)
        self._alignments = aligned_cell_centers(layout)
        self._gaps = cell_gaps(layout)
        labels = [
            f"#{i + 1}  {p.instrument.model}" for i, p in enumerate(self._placements)
        ]
        self.adcp_combo.configure(values=labels)
        self._set_enabled(bool(self._placements))
        if not self._placements:
            self.adcp_var.set("")
            self.info.set("Load raw ADCP data to adjust cell centers.")
            return
        instruments = [p.instrument for p in self._placements]
        index = instruments.index(current) if current in instruments else 0
        self.adcp_combo.current(index)
        self._on_adcp_selected()

    def _on_adcp_selected(self):
        inst = self._selected_instrument()
        if inst is None:
            return
        self.offset_spin.configure(values=offset_choices(inst.cell_size))
        self.offset_var.set(f"{inst.center_offset:.1f}")
        cell_sizes = {round(p.instrument.cell_size, 3) for p in self._placements}
        text = f"Cell size {inst.cell_size:g} m; shift limited to \u00b1{inst.cell_size / 2:g} m."
        selected = self.adcp_combo.current()
        counts = {}
        for i, j, _depth in self._alignments:
            if selected in (i, j):
                other = j if i == selected else i
                counts[other] = counts.get(other, 0) + 1
        gaps = [gap for gap in self._gaps if selected in (gap.upper, gap.lower)]
        aligned_by_other = {
            other: f"#{other + 1} ({count} cell{'s' if count > 1 else ''})"
            for other, count in counts.items()
        }
        for gap in gaps:
            if gap.aligned and not gap.overlapping:
                other = gap.lower if gap.upper == selected else gap.upper
                aligned_by_other.setdefault(other, f"#{other + 1} (consecutive)")
        if aligned_by_other:
            aligned = ", ".join(aligned_by_other[k] for k in sorted(aligned_by_other))
            text += f"\nAligned with {aligned}."
        else:
            text += "\nCell centers not aligned with any other ADCP."
        for gap in gaps:
            if not gap.aligned:
                other = gap.lower if gap.upper == selected else gap.upper
                text += f"\nAlignment gap with #{other + 1}: {gap_label(gap)}."
        if len(cell_sizes) > 1:
            sizes = ", ".join(f"{size:g}" for size in sorted(cell_sizes))
            text += f"\nWarning: the ADCPs have different cell sizes ({sizes} m)."
        self.info.set(text)

    def _on_apply(self):
        inst = self._selected_instrument()
        if inst is None:
            return
        try:
            offset = float(self.offset_var.get())
        except ValueError:
            messagebox.showerror("Adjust cell centers", "Shift must be a number.", parent=self)
            return
        half = inst.cell_size / 2.0
        if abs(offset) > half + 1e-9:
            messagebox.showerror(
                "Adjust cell centers",
                f"Shift must be between -{half:g} and +{half:g} m.",
                parent=self,
            )
            return
        self.on_apply([inst], round(offset, 3))

    def _on_reset_all(self):
        instruments = [p.instrument for p in self._placements]
        if instruments:
            self.on_apply(instruments, 0.0)
