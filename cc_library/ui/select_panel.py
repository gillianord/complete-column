from __future__ import annotations

"""Panel to choose which cells to keep from each ADCP for the combined column."""

import tkinter as tk
from tkinter import messagebox, ttk

from cc_library.combine import CombinedColumn, format_cell_ranges


class SelectCellsPanel(ttk.LabelFrame):
    def __init__(self, master, on_auto_select, on_set_cells, on_toggle_unified):
        """on_set_cells(mapping: dict[ADCPInstrument, set[int]]) updates selections;
        on_toggle_unified() sets the unified dataset, or returns to editing."""
        super().__init__(master, text="Select & combine cells", padding=5)
        self.on_auto_select = on_auto_select
        self.on_set_cells = on_set_cells
        self.on_toggle_unified = on_toggle_unified
        self._placements = []
        self._surface_depth = 0.0
        self._unified = False

        quick = ttk.Frame(self)
        quick.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 3))
        self.auto_button = ttk.Button(quick, text="Auto-select", command=self.on_auto_select)
        self.auto_button.pack(side=tk.LEFT)
        self.all_button = ttk.Button(quick, text="Select all", command=self._on_select_all)
        self.all_button.pack(side=tk.LEFT, padx=(4, 0))
        self.clear_button = ttk.Button(quick, text="Clear all", command=self._on_clear_all)
        self.clear_button.pack(side=tk.LEFT, padx=(4, 0))

        ttk.Label(self, text="ADCP:").grid(row=1, column=0, sticky="w")
        self.adcp_var = tk.StringVar()
        self.adcp_combo = ttk.Combobox(
            self, textvariable=self.adcp_var, state="readonly", width=27
        )
        self.adcp_combo.grid(row=1, column=1, columnspan=2, sticky="w", pady=2)
        self.adcp_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_spinboxes())

        ttk.Label(self, text="Cells:").grid(row=2, column=0, sticky="w")
        range_row = ttk.Frame(self)
        range_row.grid(row=2, column=1, columnspan=2, sticky="w", pady=2)
        self.first_var = tk.StringVar(value="1")
        self.last_var = tk.StringVar(value="1")
        self.first_spin = ttk.Spinbox(
            range_row, textvariable=self.first_var, from_=1, to=1, width=4, wrap=False
        )
        self.first_spin.pack(side=tk.LEFT)
        ttk.Label(range_row, text="\u2013").pack(side=tk.LEFT, padx=2)
        self.last_spin = ttk.Spinbox(
            range_row, textvariable=self.last_var, from_=1, to=1, width=4, wrap=False
        )
        self.last_spin.pack(side=tk.LEFT)
        self.keep_button = ttk.Button(range_row, text="Keep range", command=self._on_keep_range)
        self.keep_button.pack(side=tk.LEFT, padx=(6, 0))

        self.unified_button = ttk.Button(
            self, text="Set unified dataset", command=self.on_toggle_unified
        )
        self.unified_button.grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        self.info = tk.StringVar()
        ttk.Label(self, textvariable=self.info, justify=tk.LEFT, wraplength=295).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(4, 0)
        )
        self._set_enabled(False)

    def _set_enabled(self, has_data: bool):
        editing = has_data and not self._unified
        for widget in (
            self.auto_button, self.all_button, self.clear_button,
            self.adcp_combo, self.first_spin, self.last_spin, self.keep_button,
        ):
            widget.state(["!disabled"] if editing else ["disabled"])
        if editing:
            self.adcp_combo.state(["readonly"])
        self.unified_button.state(["!disabled"] if has_data else ["disabled"])
        self.unified_button.configure(
            text="Edit selection" if self._unified else "Set unified dataset"
        )

    def _selected_placement(self):
        index = self.adcp_combo.current()
        if index < 0 or index >= len(self._placements):
            return None
        return self._placements[index]

    def refresh(self, layout, combined: CombinedColumn | None, unified: bool = False):
        current = self._selected_placement()
        current_inst = None if current is None else current.instrument
        self._placements = [] if layout is None else list(layout.placements)
        self._surface_depth = 0.0 if layout is None else layout.surface_depth
        self._unified = unified

        labels = [f"#{i + 1}  {p.instrument.model}" for i, p in enumerate(self._placements)]
        self.adcp_combo.configure(values=labels)
        self._set_enabled(bool(self._placements))
        if not self._placements:
            self.adcp_var.set("")
            self.info.set("Load raw ADCP data to select and combine cells.")
            return

        instruments = [p.instrument for p in self._placements]
        index = instruments.index(current_inst) if current_inst in instruments else 0
        self.adcp_combo.current(index)
        self._sync_spinboxes()
        self._update_summary(combined)

    def _sync_spinboxes(self):
        placement = self._selected_placement()
        if placement is None:
            return
        n_cells = placement.instrument.n_cells
        self.first_spin.configure(from_=1, to=n_cells)
        self.last_spin.configure(from_=1, to=n_cells)
        kept = placement.kept_below_surface_cells(self._surface_depth)
        if kept:
            self.first_var.set(str(min(kept)))
            self.last_var.set(str(max(kept)))
        else:
            below = placement.below_surface_cells(self._surface_depth)
            self.first_var.set("1")
            self.last_var.set(str(max(below) if below else n_cells))

    def _update_summary(self, combined: CombinedColumn | None):
        if combined is None:
            self.info.set("")
            return
        parts = [
            f"#{i + 1} {format_cell_ranges(cells)}"
            for i, cells in enumerate(combined.per_placement_kept)
        ]
        text = f"Kept: {', '.join(parts)} ({combined.n_kept} combined)."
        if combined.duplicate_slots:
            s = "s" if combined.duplicate_slots != 1 else ""
            text += f"\n{combined.duplicate_slots} overlapping level{s} (closest ADCP used)."
        if self._unified:
            text += "\nUnified dataset set \u2014 ready to export."
        self.info.set(text)

    def _on_keep_range(self):
        placement = self._selected_placement()
        if placement is None:
            return
        inst = placement.instrument
        try:
            first = int(self.first_var.get())
            last = int(self.last_var.get())
        except ValueError:
            messagebox.showerror(
                "Select cells", "Cell numbers must be integers.", parent=self
            )
            return
        if first > last:
            first, last = last, first
        if first < 1 or last > inst.n_cells:
            messagebox.showerror(
                "Select cells",
                f"Cell numbers must be between 1 and {inst.n_cells}.",
                parent=self,
            )
            return
        below = set(placement.below_surface_cells(self._surface_depth))
        self.on_set_cells({inst: set(range(first, last + 1)) & below})

    def _on_select_all(self):
        if not self._placements:
            return
        self.on_set_cells(
            {
                p.instrument: set(p.below_surface_cells(self._surface_depth))
                for p in self._placements
            }
        )

    def _on_clear_all(self):
        if not self._placements:
            return
        self.on_set_cells({p.instrument: set() for p in self._placements})
