# Complete Column — handoff notes

## Goal
Desktop app (Tkinter + embedded matplotlib, same stack as the sibling project
`C:\Users\gilli\OneDrive\Documents\GIT\cdp`, "Current Data Processing") to prepare
**complete water-column ADCP studies**: 2–4 (sometimes more) Nortek ADCPs on one
mooring, up- and/or down-looking, different models/raw formats. The app loads
them, checks the column is covered, aligns their cells, combines the selected
cells into one dataset and exports it (raw Excel + schematic PNG) for `cdp`.

## Run / environment
- Windows, PowerShell, Python 3.13 venv in `.venv` (requirements already installed).
- `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`
- `.\.venv\Scripts\python.exe CC.py` (entry point, mirrors `cdp/CDP.py`).
- User rule: never run or suggest `pio run` / PlatformIO builds.

## Sample case study (`datos/`)
| File | Model (assumed) | Orientation | Depth at ref. time |
|---|---|---|---|
| `S107893A002_MarimeliS_avgd.mat` | Signature 500 kHz | up | ~52 m |
| `MARII02.hdr` (+ `.a1-3 .v1-3 .sen`) | Aquadopp profiler Z-Cell 1MHz | down | ~54 m |
| `A400993002_MarimeliF_avgd.mat` | Aquadopp profiler Gen2 400kHz | up (deepest) | ~108 m |
All have 4 m cells; blanking 0.5 / 0.5 / 1.0 m. The Signature (#1) and the
Z-Cell (#2) face away from each other, so their cells don't overlap: only the
far end of #3 (invalid data) spans that gap. Alignment there means making #1's
deepest cell and #2's shallowest cell consecutive (e.g. shifts -0.7 / +2.0;
unshifted gap is 2.74 m).

## Code layout
- `cc_library/read_data.py`, `DMUV.py`, `export.py`, `constants.py`,
  `plot_helpers.py`, `numpy_utils.py`: copied from `cdp/CDP_library` (imports
  renamed `CDP_library` -> `cc_library`) and **pruned to what this app uses**
  (no processed-Excel loading, deletion history, MATLAB export or plotting
  helpers; `cc_library/__init__.py` imports nothing). If something from `cdp` is
  needed again, copy it back from `cdp/CDP_library`. Key entry points:
  `load_raw_data_files(paths)` -> `(datasets, auxiliary_df, cell_size, blanking, T)`;
  `fill_time_gaps(datasets, aux)`. `datasets` is a dict of DataFrames
  (index = timestamps, columns = cell-center **distance from the ADCP** =
  `blanking + n*cell_size`, n = 1..N, ascending), keys like `velocity`,
  `direction`, `E`, `N`, `U1`, `U2`, `VB1-4`, `signal_strength`, `beam1-4`,
  `cor1-4`. `auxiliary_df` has `Heading/Pitch/Roll/Temperature/Pressure` (dbar).
- `cc_library/paths.py`: `resource_path()`. ADCP model PNGs live in `cc_library/adcp_img/`
  (loaded in `schematic.instrument_image`).
- `cc_library/mooring.py` (no UI):
  - `ADCP_MODELS` (display name -> PNG).
  - `ADCPInstrument` dataclass: data + user choices (`model`, `up_looking`,
    `nominal_depth` when no pressure, `center_offset`). Geometry helpers:
    `covered_distance = blanking + N*cs + cs`, `cell_center_distances()`,
    `cell_boundary_distances()` (dashed midpoints), `cell_distances(columns)`
    (adjusted distance per dataset column — always use this instead of raw
    column labels), `along_beam_offset`, `near_distance`, `distance_to_depth()`,
    `measured_depth_range()`, `pressure`, `depth_at(t)` (nearest sample).
  - **Z-Cell models** (`is_z_cell`: "Z-Cell" in model name): cell 1 comes from
    horizontal beams at the ADCP level (no blanking). Cell 2 onward sits where a
    regular cell 1.. would (`blanking + (n-1)*cs`); cell 1 is placed at cell 2
    minus cs (= blanking) for continuity. Implemented as `z_cell_shift = -cs`
    applied to reader column distances; `near_distance = 0`; cell 1's lower boundary
    is negative (behind the transducer) and the schematic draws it dashed on
    top of the ADCP image (zorder above the image). Readers' column labels are left unchanged.
  - `build_mooring_layout(instruments)` -> `MooringLayout`: reference time =
    max pressure of the deepest ADCP **within the common recording window**;
    `placements` sorted shallow -> deep (this order defines labels `#1..#n`
    everywhere); coverage `gaps` between surface (0 m) and the deepest ADCP
    (minus its blanking if up-looking). Depth = pressure (1 dbar ≈ 1 m).
  - `aligned_cell_centers(layout)` -> `[(i, j, depth)]`: cell centers of
    placements i < j within `ALIGNMENT_TOLERANCE_M` (0.05 m = half the shift
    step) below the surface. Drawn as green lines in the schematic (spanning
    lanes i..j) and summarized in the adjust panel. Useful input for the
    combine step (aligned pairs are the duplicated cells to choose between).
  - `cell_gaps(layout)` -> `[CellGap]`: one entry per pair of depth-consecutive
    placements. When their cells don't overlap (`overlapping=False`), `top..bottom`
    is the space between the facing cell boundaries (`size = 0` when consecutive,
    `< 0` if shifted past consecutive) and `aligned` requires `|size| <= tol`
    (no missing cells). When their cells do overlap (`overlapping=True`),
    `top..bottom` spans the closest pair of cell centers at the deeper end of
    the overlap. When misaligned, the schematic shades `top..bottom` in orange
    across both lanes and labels just the gap size (`schematic.gap_label`);
    when aligned, the shading/label disappear and green lines mark the consecutive
    (or overlapping) cell centers. Adjust panel shows the same status per neighbour.
  - Side lobes: `side_lobe_reference(layout)` = shallowest up-looking placement;
    `side_lobe_depth(layout)` = surface + `SIDE_LOBE_FRACTION` (0.10) × its depth
    (None without up-looking ADCPs). Only drawn (purple band in the schematic);
    cells are **not** removed here — the user trims them in `cdp`.
- `cc_library/combine.py` (no UI):
  - `combine_mooring(layout)` -> `CombinedColumn`: builds one regular vertical
    grid (spacing = deepest ADCP's `cell_size`, columns = ascending distance
    above the deepest ADCP, matching the schematic's right twin axis) from each
    ADCP's `selected_cells` (1-based, below surface). Time base = deepest ADCP's
    `time_index`, matching other ADCPs by nearest timestamp within `0.55 * step`
    (handles e.g. `:02` vs `:00` 10-min clocks). Keeps all dataset keys present
    in any ADCP (`NaN` where an instrument lacks a key); resolves any remaining
    overlapping kept cells by choosing the cell closest to its transducer and
    reports `duplicate_slots` + `handoff_heights`.
  - `auto_select_cells(layout)`: picks non-overlapping below-surface cells by
    closest transducer per grid slot, keeping only the primary contiguous run
    nearest each transducer so end-of-range noise cannot sneak into gaps.
- `cc_library/ui/`:
  - `app.py` `MainApp`: window layout + load flow (file dialog -> orientation/
    model dialog -> `load_raw_data_files(..., orientation_up=up_looking)` ->
    `fill_time_gaps` -> ask depth if no pressure -> refresh -> if gaps, ask to
    load another ADCP). `refresh()` rebuilds layout, combined column, and every panel.
  - `instrument_dialog.py`: orientation radiobuttons + model combobox + image preview.
  - `schematic.py`: `draw_mooring_schematic(ax, layout, unified=False, lang="en")`.
    With `unified=True` only kept cells (lines, boundaries, numbers) are drawn and
    green alignment lines / alignment gaps are hidden. All figure text comes from
    `SCHEMATIC_TEXT[lang]` (`"en"` / `"es"`; add a key to both when adding text);
    `SCHEMATIC_LANGUAGES` maps the UI names (English / Español) to codes. The
    side-lobe zone (surface -> `side_lobe_depth`) is shaded purple in both modes
    with a "10% of X m" note and legend entry.
    x data units are **screen pixels** (lanes keep a fixed size); one lane per
    ADCP; solid lines = blanking + cell centers, dashed = cell boundaries, color
    dark (deep) -> light (shallow) blue; discarded cells and their numbers are
    greyed out; images flipped for down-looking, flood-filled transparent
    background, `dpi_cor=False`; right twin axis = distance above the deepest
    ADCP, ticked (with faint grid) at the deepest ADCP's cell centers as an
    alignment reference. `schematic_figure_width_px()` sizes the figure.
  - `schematic_panel.py`: scrollable (horizontal) canvas holding the schematic
    figure; width grows with number of ADCPs; toolbar at bottom;
    `redraw_selection(unified=...)` restyles while keeping the current zoom;
    `set_language(lang)` redraws in the chosen language.
    (Click-to-toggle cells was tried and removed: unreliable and redundant.)
  - `heatmap_panel.py`: 2-column `GridSpec`: left column = stacked per-ADCP
    subplots (#1 on top, `y` = adjusted distance from that ADCP), right column =
    full-height `Combined water column` subplot (`y` = distance from deepest
    ADCP, dashed lines at ADCP handoffs), shared time x-axis, shared colorbar
    and color limits (scaled from combined kept cells when available), magenta
    line at the reference time.
  - `control_panel.py`: dataset radiobuttons (groups from
    `constants.FILTER_DATASET_COLUMNS`), disables datasets no ADCP has.
  - `adjust_panel.py`: "Adjust cell centers": ADCP combobox (`#n  model`),
    spinbox -cs/2..+cs/2 step 0.1 (symmetric, includes +cs/2), Apply, Reset all.
    Sets `instrument.center_offset` (vertical, + = toward surface) and
    refreshes; info line lists which ADCPs the selected one is aligned with.
  - `select_panel.py`: "Select & combine cells": `Auto-select`, `Select all`,
    `Clear all`, per-ADCP `first–last` range spinboxes + `Keep range`, summary
    of kept cell ranges + overlap count, and `Set unified dataset` (toggles to
    `Edit selection`; editing controls are disabled while unified).
  - Unified flow (`app.py`): `Set unified dataset` freezes `self.combined` into
    `self.unified`, cleans the schematic and enables `Export Combined` (top
    left, next to Clear All). Any selection change, shift, load or removal
    clears `self.unified`. Export writes `{centro}_raw_complete.xlsx` via
    `export_data(..., "raw", sheet_names=EXPORT_SHEET_NAMES)` — the raw Excel
    format `cdp` loads for preprocessing (columns = distance above the deepest
    ADCP, so `cdp` infers cell size and blanking from them; `auxiliary_data` =
    deepest ADCP's sensors incl. pressure; time base = deepest ADCP). Export also
    saves `{centro}_schematic.png` next to the workbook, rendered by
    `schematic.save_schematic_png` on its own figure (unified style, 150 dpi,
    independent of window size/zoom) in the language picked in the
    "Schematic language" combobox (below the top-left buttons; it also switches
    the on-screen schematic); a PNG failure does not fail the export.

## Window layout (current)
- Left column = `LEFT_COLUMN_FRACTION` (0.25) of width, fixed via
  `pack_propagate(False)`: "Loaded ADCPs" (buttons, schematic language, Treeview with `#`, model,
  orientation, depth, `kept/total` cells, cell size, blanking, shift, covered,
  measured depths, file; status line) above the schematic panel.
- Right column: 2-column heatmap panel (stacked ADCPs + combined water column,
  toolbar bottom) above a bottom row with `ControlPanel`, `AdjustCellsPanel`,
  and `SelectCellsPanel` packed left-to-right.

## Conventions / user preferences
- Match `cdp` style (ttk LabelFrames, radiobuttons, `layout="constrained"`
  figures, `NavigationToolbar2Tk` packed at the bottom).
- Keep the schematic compact; cell lines only as wide as the widest image.
- Heatmaps in distance from each ADCP, not depth (depth corrections happen in `cdp`).
- All ADCPs in a study should share the same cell size (panel warns otherwise).
- Comments only for constraints the code can't show.

## Verification approach used
No test suite. Probe scripts (deleted afterwards) built `MainApp`, drove the
load flow with `unittest.mock` (patch `filedialog.askopenfilenames`,
`InstrumentSetupDialog.ask`, and every `messagebox.*` — an unpatched
"load another ADCP?" `askyesno` blocks the run), then auto-select -> unify ->
`on_export_combined` with a patched `asksaveasfilename`, reloading the workbook
with `load_raw_data`. `save_schematic_png` alone is the quickest way to check
schematic rendering. Screenshots via `PIL.ImageGrab.grab()` (window coordinates
are skewed by Windows display scaling). Write probe scripts to files
(PowerShell mangles quotes in `python -c`); `pyflakes` is installed in `.venv`
for unused-code checks.

## Known caveats
- Surface is 0 m by construction (pressure taken as depth, no atmospheric offset).
- Cell lines above the estimated surface are hidden in the schematic and excluded
  when combining.

## Status
Load → align → select → combine → set unified → export (raw Excel for `cdp` +
English/Spanish schematic PNG) is implemented, with side-lobe zone shading.
`README.md` documents setup and features. Possible follow-ups: MATLAB export,
loading the export in `cdp` end to end, a screenshot `app.png` for the README.
