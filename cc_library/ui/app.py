from __future__ import annotations

"""Main application window: loaded ADCPs, mooring schematic, heatmaps and controls."""

import os
import tkinter as tk
import warnings
from tkinter import filedialog, messagebox, simpledialog, ttk

from cc_library.combine import auto_select_cells, combine_mooring
from cc_library.constants import EXPORT_SHEET_NAMES
from cc_library.export import centro_from_filepath, export_data, prepare_auxiliary_for_export
from cc_library.mooring import ADCPInstrument, build_mooring_layout
from cc_library.read_data import fill_time_gaps, load_raw_data_files
from cc_library.ui.adjust_panel import AdjustCellsPanel
from cc_library.ui.control_panel import ControlPanel
from cc_library.ui.heatmap_panel import HeatmapPanel
from cc_library.ui.instrument_dialog import InstrumentSetupDialog
from cc_library.ui.schematic import SCHEMATIC_LANGUAGES, save_schematic_png
from cc_library.ui.schematic_panel import SchematicPanel
from cc_library.ui.select_panel import SelectCellsPanel

# Fraction of the window width used by the ADCP table + mooring schematic column.
LEFT_COLUMN_FRACTION = 0.25

# Emitted while Tk is still sizing the window (canvas near zero size); harmless.
warnings.filterwarnings("ignore", message="constrained_layout not applied")

RAW_DATA_FILETYPES = [
    ("ADCP raw data", "*.mat *.xlsx *.xls *.prf *.wpr *.hdr"),
    ("MATLAB", "*.mat"),
    ("Nortek text export", "*.prf *.wpr *.hdr"),
    ("Excel", "*.xlsx *.xls"),
    ("All files", "*.*"),
]

TABLE_COLUMNS = (
    ("index", "#", 30),
    ("model", "Model", 200),
    ("orientation", "Orientation", 90),
    ("depth", "Depth (m)", 75),
    ("cells", "Cells", 60),
    ("cell_size", "Cell size (m)", 80),
    ("blanking", "Blanking (m)", 80),
    ("shift", "Shift (m)", 65),
    ("covered", "Covered dist. (m)", 105),
    ("range", "Measured depths (m)", 130),
    ("file", "File", 200),
)


class MainApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Complete Column")
        self.geometry("1450x850")
        try:
            self.state("zoomed")
        except tk.TclError:
            pass

        self.instruments: list[ADCPInstrument] = []
        self.layout = None
        self.combined = None
        # Combined dataset frozen by "Set unified dataset"; this is what gets exported.
        self.unified = None
        self._last_dir = None
        self._last_export_dir = None
        self._last_model = None

        # Left column (fixed fraction of the width): ADCP table above the schematic.
        # Right column: stacked heatmaps above the control panel.
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        self.left_column = ttk.Frame(self, padding=(6, 6, 3, 6), width=360)
        self.left_column.grid(row=0, column=0, sticky="ns")
        # Fixed width: the table's natural width must not widen the column.
        self.left_column.pack_propagate(False)
        self._build_adcp_panel(self.left_column)
        self.schematic_panel = SchematicPanel(self.left_column)
        self.schematic_panel.pack(side=tk.TOP, fill=tk.BOTH, expand=True, pady=(6, 0))

        right_column = ttk.Frame(self, padding=(3, 6, 6, 6))
        right_column.grid(row=0, column=1, sticky="nsew")
        bottom = ttk.Frame(right_column)
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        self.control_panel = ControlPanel(bottom, on_view_changed=self._on_view_changed)
        self.control_panel.pack(side=tk.LEFT, anchor="nw")
        self.adjust_panel = AdjustCellsPanel(bottom, on_apply=self._on_apply_cell_offset)
        self.adjust_panel.pack(side=tk.LEFT, anchor="nw", padx=(6, 0))
        self.select_panel = SelectCellsPanel(
            bottom,
            on_auto_select=self._on_auto_select_cells,
            on_set_cells=self._on_set_selected_cells,
            on_toggle_unified=self._on_toggle_unified,
        )
        self.select_panel.pack(side=tk.LEFT, anchor="nw", padx=(6, 0))
        self.heatmap_panel = HeatmapPanel(right_column)
        self.heatmap_panel.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.bind("<Configure>", self._on_window_configure)
        self.refresh()

    def _on_window_configure(self, event):
        if event.widget is not self:
            return
        width = max(int(event.width * LEFT_COLUMN_FRACTION), 200)
        if int(self.left_column.cget("width")) != width:
            self.left_column.configure(width=width)
            self.status_label.configure(wraplength=width - 30)

    def _build_adcp_panel(self, parent):
        panel = ttk.LabelFrame(parent, text="Loaded ADCPs", padding=6)
        panel.pack(side=tk.TOP, fill=tk.X)

        buttons = ttk.Frame(panel)
        buttons.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(buttons, text="Load Raw Data", command=self.on_load_raw_data).pack(
            side=tk.LEFT
        )
        ttk.Button(buttons, text="Remove", command=self.on_remove_selected).pack(
            side=tk.LEFT, padx=(4, 0)
        )
        ttk.Button(buttons, text="Clear All", command=self.on_clear_all).pack(
            side=tk.LEFT, padx=(4, 0)
        )
        self.export_button = ttk.Button(
            buttons, text="Export Combined", command=self.on_export_combined
        )
        self.export_button.pack(side=tk.LEFT, padx=(4, 0))
        self.export_button.state(["disabled"])

        language_row = ttk.Frame(panel)
        language_row.pack(side=tk.TOP, fill=tk.X, pady=(4, 0))
        ttk.Label(language_row, text="Schematic language:").pack(side=tk.LEFT)
        self.language_var = tk.StringVar(value=next(iter(SCHEMATIC_LANGUAGES)))
        language_box = ttk.Combobox(
            language_row, textvariable=self.language_var, state="readonly", width=9,
            values=list(SCHEMATIC_LANGUAGES),
        )
        language_box.pack(side=tk.LEFT, padx=(4, 0))
        language_box.bind("<<ComboboxSelected>>", lambda _event: self._on_language_changed())

        table_frame = ttk.Frame(panel)
        table_frame.pack(side=tk.TOP, fill=tk.X, pady=(6, 0))
        table_frame.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(
            table_frame, columns=[key for key, _title, _width in TABLE_COLUMNS],
            show="headings", height=4, selectmode="extended",
        )
        for key, title, width in TABLE_COLUMNS:
            self.table.heading(key, text=title)
            self.table.column(
                key, width=width, minwidth=width, stretch=False,
                anchor="w" if key in ("file", "model") else "center",
            )
        self.table.grid(row=0, column=0, sticky="ew")
        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.table.yview)
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.table.xview)
        x_scroll.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        self.status = tk.StringVar(value="Load raw data from each ADCP on the mooring.")
        self.status_label = ttk.Label(
            panel, textvariable=self.status, wraplength=300, justify=tk.LEFT
        )
        self.status_label.pack(side=tk.TOP, fill=tk.X, pady=(6, 0))

    # ------------------------------------------------------------------ loading
    def on_load_raw_data(self):
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Load raw ADCP data",
            filetypes=RAW_DATA_FILETYPES,
            initialdir=self._last_dir,
        )
        paths = [os.path.normpath(path) for path in paths if path]
        if not paths:
            return
        self._last_dir = os.path.dirname(paths[0])

        file_label = os.path.basename(paths[0])
        if len(paths) > 1:
            file_label += f" (+{len(paths) - 1} consecutive part(s))"

        setup = InstrumentSetupDialog.ask(self, file_label, self._last_model)
        if setup is None:
            return
        up_looking, model = setup
        self._last_model = model

        self.status.set(f"Loading {file_label} ...")
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            datasets, auxiliary_df, cell_size, blanking, _beam_transform = load_raw_data_files(
                paths, orientation_up=up_looking
            )
        except Exception as exc:
            messagebox.showerror("Load raw data", f"Could not load {file_label}:\n\n{exc}", parent=self)
            self.refresh()
            return
        finally:
            self.configure(cursor="")

        if cell_size is None or blanking is None:
            messagebox.showerror(
                "Load raw data",
                f"Cell size / blanking distance could not be determined for {file_label}.",
                parent=self,
            )
            self.refresh()
            return

        # NaN ensembles fill recording gaps so heatmaps stay on a regular time grid.
        datasets, auxiliary_df, _gap_info = fill_time_gaps(datasets, auxiliary_df)
        instrument = ADCPInstrument(
            name=file_label,
            filepaths=paths,
            model=model,
            up_looking=up_looking,
            datasets=datasets,
            auxiliary_df=auxiliary_df,
            cell_size=float(cell_size),
            blanking=float(blanking),
        )
        if instrument.pressure is None:
            depth = simpledialog.askfloat(
                "Instrument depth",
                f"{file_label} has no pressure record.\n\nEnter the instrument depth (m):",
                parent=self,
                minvalue=0.0,
            )
            if depth is None:
                self.refresh()
                return
            instrument.nominal_depth = depth

        self.instruments.append(instrument)
        self.refresh()
        self.after(150, self._prompt_if_column_not_covered)

    def _prompt_if_column_not_covered(self):
        layout = self.layout
        if layout is None or layout.fully_covered:
            return
        total = layout.target_bottom - layout.target_top
        gap_lines = "\n".join(f"    {top:.1f} \u2013 {bottom:.1f} m" for top, bottom in layout.gaps)
        message = (
            f"The loaded ADCPs cover {layout.covered_length:.1f} m of the {total:.1f} m "
            f"between the estimated surface and the deepest ADCP "
            f"({layout.deepest.depth:.1f} m).\n\n"
            f"Depths not covered:\n{gap_lines}\n\n"
            "Load raw data from another ADCP?"
        )
        if messagebox.askyesno("Water column not fully covered", message, parent=self):
            self.on_load_raw_data()

    # ------------------------------------------------------------------ editing
    def on_remove_selected(self):
        selected = {int(iid) for iid in self.table.selection()}
        if not selected:
            return
        self.instruments = [inst for inst in self.instruments if id(inst) not in selected]
        self.refresh()

    def on_clear_all(self):
        if self.instruments and messagebox.askyesno(
            "Clear all", "Remove every loaded ADCP?", parent=self
        ):
            self.instruments = []
            self.refresh()

    # ------------------------------------------------------------------ display
    def refresh(self):
        self.layout = build_mooring_layout(self.instruments)
        self.combined = combine_mooring(self.layout)
        self.unified = None
        self._refresh_table()
        self._refresh_status()
        self._redraw()

    def _refresh_table(self):
        self.table.delete(*self.table.get_children())
        placements = {}
        surface = 0.0 if self.layout is None else self.layout.surface_depth
        if self.layout is not None:
            placements = {
                id(p.instrument): (i, p) for i, p in enumerate(self.layout.placements)
            }
        rows = sorted(
            self.instruments,
            key=lambda inst: placements[id(inst)][0] if id(inst) in placements else -1,
        )
        for inst in rows:
            index, placement = placements.get(id(inst), (None, None))
            depth = range_text = ""
            label = "" if index is None else f"#{index + 1}"
            cells_text = str(inst.n_cells)
            if placement is not None:
                depth = f"{placement.depth:.2f}"
                if not placement.in_record:
                    depth += " *"
                shallow, deep = placement.measured_range
                range_text = f"{shallow:.1f} \u2013 {deep:.1f}"
                kept_count = len(placement.kept_below_surface_cells(surface))
                cells_text = f"{kept_count}/{inst.n_cells}"
            self.table.insert(
                "", tk.END, iid=str(id(inst)),
                values=(
                    label, inst.model, inst.orientation_label, depth, cells_text,
                    f"{inst.cell_size:g}", f"{inst.blanking:g}",
                    f"{inst.center_offset:+.1f}",
                    f"{inst.covered_distance:g}", range_text, inst.name,
                ),
            )

    def _refresh_status(self):
        layout = self.layout
        if layout is None:
            self.status.set("Load raw data from each ADCP on the mooring.")
            return
        total = layout.target_bottom - layout.target_top
        text = (
            f"{len(layout.placements)} ADCP(s) \u2014 "
            f"coverage {layout.covered_length:.1f} of {total:.1f} m"
        )
        text += " (complete)." if layout.fully_covered else f" ({len(layout.gaps)} gap(s))."
        if any(not p.in_record for p in layout.placements):
            text += "  * not recording at the reference time (nearest sample used)."
        self.status.set(text)

    def _redraw(self):
        self.schematic_panel.set_layout(self.layout, unified=self.unified is not None)
        self.control_panel.refresh(self.instruments)
        self.adjust_panel.refresh(self.layout)
        self._refresh_unified_widgets()
        self.heatmap_panel.redraw(self.layout, self.control_panel.view, self.combined)

    def _refresh_unified_widgets(self):
        self.select_panel.refresh(self.layout, self.combined, unified=self.unified is not None)
        self.export_button.state(["!disabled"] if self.unified is not None else ["disabled"])

    def _on_view_changed(self, view):
        self.heatmap_panel.redraw(
            self.layout, view, self.combined, preserve_xlim=True
        )

    def _on_apply_cell_offset(self, instruments, offset):
        for instrument in instruments:
            instrument.center_offset = offset
        self.refresh()

    def _on_selection_changed(self):
        self.combined = combine_mooring(self.layout)
        self.unified = None
        self.schematic_panel.redraw_selection(unified=False)
        self._refresh_table()
        self._refresh_unified_widgets()
        self.heatmap_panel.redraw(
            self.layout, self.control_panel.view, self.combined, preserve_xlim=True
        )

    def _on_auto_select_cells(self):
        auto_select_cells(self.layout)
        self._on_selection_changed()

    def _on_set_selected_cells(self, mapping):
        for instrument, cells in mapping.items():
            instrument.selected_cells = set(cells)
        self._on_selection_changed()

    def _on_toggle_unified(self):
        if self.unified is not None:
            self.unified = None
        else:
            if self.combined is None or self.combined.n_kept == 0:
                messagebox.showwarning(
                    "Set unified dataset",
                    "No cells are selected. Use Auto-select or Keep range first.",
                    parent=self,
                )
                return
            self.unified = self.combined
        self.schematic_panel.redraw_selection(unified=self.unified is not None)
        self._refresh_unified_widgets()

    # ------------------------------------------------------------------ export
    @property
    def schematic_lang(self) -> str:
        return SCHEMATIC_LANGUAGES.get(self.language_var.get(), "en")

    def _on_language_changed(self):
        self.schematic_panel.set_language(self.schematic_lang)

    def _default_export_name(self) -> str:
        deepest = None if self.layout is None else self.layout.deepest
        if deepest is None or not deepest.instrument.filepaths:
            return "combined"
        return f"{centro_from_filepath(deepest.instrument.filepaths[0])}_combined"

    def on_export_combined(self):
        unified = self.unified
        if unified is None or not unified.datasets:
            return
        initial_dir = self._last_export_dir or self._last_dir
        chosen = filedialog.asksaveasfilename(
            parent=self,
            title="Export combined data (raw Excel for cdp preprocessing)",
            initialdir=initial_dir,
            initialfile=f"{self._default_export_name()}_raw_complete.xlsx",
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
        )
        if not chosen:
            return
        directory = os.path.dirname(chosen)
        # export_data names the file {centro}_raw_complete.xlsx.
        centro = centro_from_filepath(chosen)
        file_path = os.path.join(directory, f"{centro}_raw_complete.xlsx")
        self._last_export_dir = directory

        datasets = {key: df.copy() for key, df in unified.datasets.items()}
        auxiliary_df = prepare_auxiliary_for_export(unified.auxiliary_df, datasets)
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            export_data(
                directory, centro, datasets, auxiliary_df, "raw",
                sheet_names=EXPORT_SHEET_NAMES,
            )
        except Exception as exc:
            messagebox.showerror(
                "Export combined data", f"Could not export:\n\n{exc}", parent=self
            )
            return
        finally:
            self.configure(cursor="")
        message = f"Combined dataset ({unified.n_kept} cells) exported to:\n{file_path}"
        png_path = os.path.join(directory, f"{centro}_schematic.png")
        try:
            save_schematic_png(self.layout, png_path, unified=True, lang=self.schematic_lang)
            message += f"\n\nSchematic saved to:\n{png_path}"
        except Exception as exc:
            message += f"\n\nThe schematic image could not be saved:\n{exc}"
        messagebox.showinfo("Export combined data", message, parent=self)
