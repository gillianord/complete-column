from __future__ import annotations

"""Stacked per-ADCP heatmaps beside the combined water-column heatmap."""

import tkinter as tk
from tkinter import ttk

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

from cc_library.constants import (
    BEAM_VELOCITY_VIEWS,
    HEATMAP_TITLES,
    PREPROCESS_DISTANCE_LABEL,
    VIEW_LABELS,
)
from cc_library.plot_helpers import heatmap_color_limits, is_intensity_view

SIGNED_VIEWS = {"E", "N", "U1", "U2", *BEAM_VELOCITY_VIEWS}
COLOR_LIMIT_PERCENTILE = 99.0


def shared_color_limits(view, frames) -> dict:
    """One color scale for every instrument so overlapping cells compare directly."""
    if is_intensity_view(view):
        return heatmap_color_limits(view)
    if view == "direction":
        return {"vmin": 0.0, "vmax": 360.0}
    values = [
        np.asarray(df.to_numpy(dtype=float)).ravel()
        for df in frames
        if df is not None and not df.empty
    ]
    values = np.concatenate(values) if values else np.array([])
    values = values[np.isfinite(values)]
    if values.size == 0:
        return {}
    if view in SIGNED_VIEWS:
        limit = float(np.percentile(np.abs(values), COLOR_LIMIT_PERCENTILE))
        return {"vmin": -limit, "vmax": limit}
    return {"vmin": 0.0, "vmax": float(np.percentile(values, COLOR_LIMIT_PERCENTILE))}


def _grid_heatmap(ax, df: pd.DataFrame, distances: np.ndarray, cell_size: float, color_limits: dict):
    times = mdates.date2num(pd.DatetimeIndex(pd.to_datetime(df.index)).to_pydatetime())
    step = float(np.median(np.diff(times))) if len(times) > 1 else 1.0 / 1440.0
    half_cell = cell_size / 2.0
    return ax.imshow(
        df.to_numpy(dtype=float).T,
        origin="lower",
        aspect="auto",
        cmap="jet",
        interpolation="nearest",
        extent=[
            times[0] - step / 2, times[-1] + step / 2,
            distances[0] - half_cell, distances[-1] + half_cell,
        ],
        **color_limits,
    )


def draw_distance_heatmap(ax, df: pd.DataFrame, instrument, color_limits: dict):
    """Heatmap vs time with y = distance from the ADCP, oriented like the instrument."""
    distances = instrument.cell_distances(df.columns)
    image = _grid_heatmap(ax, df, distances, instrument.cell_size, color_limits)
    # Up-looking: distance increases upward; down-looking: downward.
    if not instrument.up_looking:
        ax.invert_yaxis()
    return image


class HeatmapPanel(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self._primary_ax = None
        self.figure = Figure(figsize=(8, 4), layout="constrained")
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.toolbar = NavigationToolbar2Tk(self.canvas, self, pack_toolbar=False)
        self.toolbar.update()
        self.toolbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.redraw(None, "velocity")

    def redraw(self, layout, view: str, combined=None, *, preserve_xlim: bool = False):
        saved_xlim = None
        if preserve_xlim and self._primary_ax is not None:
            saved_xlim = self._primary_ax.get_xlim()

        self.figure.clear()
        self._primary_ax = None
        placements = [] if layout is None else layout.placements
        if not placements:
            ax = self.figure.add_subplot()
            ax.set_axis_off()
            ax.text(
                0.5, 0.5, "Load raw ADCP data to display heatmaps.",
                ha="center", va="center", transform=ax.transAxes, color="gray",
            )
            self._finish(reset_history=True)
            return

        n_rows = len(placements)
        gs = self.figure.add_gridspec(n_rows, 2, width_ratios=(1.0, 1.0))
        axes = []
        for row in range(n_rows):
            ax = self.figure.add_subplot(gs[row, 0], sharex=axes[0] if axes else None)
            if row < n_rows - 1:
                ax.tick_params(labelbottom=False)
            axes.append(ax)
        ax_combined = self.figure.add_subplot(gs[:, 1], sharex=axes[0])
        self._primary_ax = axes[0]

        frames = [p.instrument.datasets.get(view) for p in placements]
        combined_df = None if combined is None else combined.datasets.get(view)
        has_combined = (
            combined_df is not None
            and not combined_df.empty
            and bool(np.isfinite(combined_df.to_numpy(dtype=float)).any())
        )
        color_limits = shared_color_limits(
            view, [combined_df] if has_combined else frames
        )
        last_image = None
        ref_num = None if layout.reference_time is None else mdates.date2num(layout.reference_time)

        for index, (ax, placement, df) in enumerate(zip(axes, placements, frames)):
            inst = placement.instrument
            arrow = "\u2191" if inst.up_looking else "\u2193"
            ax.set_title(
                f"#{index + 1}  {inst.model}  {arrow} {inst.orientation_label}  \u2014  {inst.name}",
                fontsize=8, loc="left",
            )
            ax.set_ylabel(PREPROCESS_DISTANCE_LABEL, fontsize=7)
            ax.tick_params(labelsize=7)
            if df is None or df.empty:
                ax.text(
                    0.5, 0.5, f"{VIEW_LABELS.get(view, view)} not available",
                    ha="center", va="center", transform=ax.transAxes, color="gray",
                )
                continue
            last_image = draw_distance_heatmap(ax, df, inst, color_limits)
            if ref_num is not None:
                ax.axvline(ref_num, color="magenta", linestyle="--", linewidth=1.0)

        self._draw_combined_subplot(
            ax_combined, combined, combined_df, view, n_rows, color_limits, ref_num
        )
        if ax_combined.images:
            last_image = ax_combined.images[-1]

        for bottom_ax in (axes[-1], ax_combined):
            locator = mdates.AutoDateLocator()
            bottom_ax.xaxis.set_major_locator(locator)
            bottom_ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))

        if saved_xlim is not None:
            axes[0].set_xlim(saved_xlim)

        if last_image is not None:
            colorbar = self.figure.colorbar(
                last_image, ax=[*axes, ax_combined],
                location="right", pad=0.01, fraction=0.025,
            )
            colorbar.set_label(HEATMAP_TITLES.get(view, view), fontsize=8)
            colorbar.ax.tick_params(labelsize=7)
        self._finish(reset_history=saved_xlim is None)

    def _draw_combined_subplot(
        self, ax, combined, combined_df, view: str, deepest_number: int, color_limits: dict, ref_num
    ):
        title = "Combined water column"
        if combined is not None and combined.n_kept > 0:
            s = "s" if combined.n_kept != 1 else ""
            title += f"  ({combined.n_kept} cell{s})"
            if combined.duplicate_slots:
                o = "s" if combined.duplicate_slots != 1 else ""
                title += f"  [{combined.duplicate_slots} overlap{o}]"
        ax.set_title(title, fontsize=8, loc="left")
        ax.set_ylabel(f"Distance from #{deepest_number} (m)", fontsize=7)
        ax.tick_params(labelsize=7)

        if combined is None or combined.n_kept == 0:
            ax.text(
                0.5, 0.5,
                "No cells selected.\nClick cells in the schematic or press Auto-select.",
                ha="center", va="center", transform=ax.transAxes, color="gray",
            )
            return

        has_values = (
            combined_df is not None
            and not combined_df.empty
            and not bool(combined_df.isna().all().all())
        )
        if not has_values:
            ax.text(
                0.5, 0.5, f"{VIEW_LABELS.get(view, view)} not available",
                ha="center", va="center", transform=ax.transAxes, color="gray",
            )
            return

        heights = np.asarray(combined_df.columns, dtype=float)
        _grid_heatmap(ax, combined_df, heights, combined.cell_size, color_limits)
        for handoff in combined.handoff_heights:
            # White dashes over a black line stay visible on both dark and bright colors.
            ax.axhline(handoff, color="black", linewidth=2.4)
            ax.axhline(handoff, color="white", linestyle="--", linewidth=1.4)
        if ref_num is not None:
            ax.axvline(ref_num, color="magenta", linestyle="--", linewidth=1.0)

    def _finish(self, *, reset_history: bool = True):
        if reset_history:
            self.toolbar.update()
        self.canvas.draw_idle()
