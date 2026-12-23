"""Combine selected cells from every ADCP on a mooring onto one regular grid."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from cc_library.constants import FILTER_OUTPUT_KEYS
from cc_library.mooring import MooringLayout


@dataclass
class _CellCandidate:
    slot: int
    placement_index: int
    cell_number: int
    column_pos: int
    beam_distance: float


@dataclass
class CombinedColumn:
    """Combined water-column dataset referenced to the deepest ADCP."""

    datasets: dict[str, pd.DataFrame]
    auxiliary_df: pd.DataFrame | None
    cell_size: float
    n_kept: int
    duplicate_slots: int
    # Midpoint heights (m above deepest ADCP) where the contributing ADCP changes.
    handoff_heights: list[float]
    per_placement_kept: list[list[int]]


def format_cell_ranges(cells) -> str:
    """Compact 1-based range string, e.g. [1, 2, 3, 6, 7] -> '1–3, 6–7'."""
    ordered = sorted(set(int(c) for c in cells))
    if not ordered:
        return "none"
    ranges = []
    start = prev = ordered[0]
    for cell in ordered[1:]:
        if cell == prev + 1:
            prev = cell
        else:
            ranges.append(f"{start}" if start == prev else f"{start}\u2013{prev}")
            start = prev = cell
    ranges.append(f"{start}" if start == prev else f"{start}\u2013{prev}")
    return ", ".join(ranges)


def _grid_anchor(layout: MooringLayout) -> tuple[float, float, float]:
    """(origin_depth, first_center_height, step) referenced to the deepest ADCP."""
    deepest = layout.deepest
    inst = deepest.instrument
    origin = deepest.depth
    first_depth = float(inst.distance_to_depth(inst.cell_center_distances()[0], origin))
    return origin, origin - first_depth, inst.cell_size


def _collect_candidates(layout: MooringLayout, only_selected: bool) -> list[_CellCandidate]:
    origin, first_center, step = _grid_anchor(layout)
    candidates = []
    for placement_index, placement in enumerate(layout.placements):
        inst = placement.instrument
        along_beam = inst.cell_center_distances()
        depths = placement.cell_center_depths()
        for pos in range(inst.n_cells):
            cell_number = pos + 1
            if only_selected and cell_number not in inst.selected_cells:
                continue
            depth = float(depths[pos])
            if depth < layout.surface_depth:
                continue
            height = origin - depth
            slot = int(round((height - first_center) / step))
            candidates.append(
                _CellCandidate(
                    slot=slot,
                    placement_index=placement_index,
                    cell_number=cell_number,
                    column_pos=pos,
                    beam_distance=abs(float(along_beam[pos])),
                )
            )
    return candidates


def auto_select_cells(layout: MooringLayout | None) -> None:
    """Select non-overlapping below-surface cells, preferring the closest ADCP."""
    if layout is None or not layout.placements:
        return
    by_slot: dict[int, list[_CellCandidate]] = {}
    for candidate in _collect_candidates(layout, only_selected=False):
        by_slot.setdefault(candidate.slot, []).append(candidate)

    won_by_placement: dict[int, list[int]] = {i: [] for i in range(len(layout.placements))}
    for candidates in by_slot.values():
        winner = min(candidates, key=lambda c: (c.beam_distance, c.placement_index))
        won_by_placement[winner.placement_index].append(winner.cell_number)

    # Keep only the primary contiguous run nearest each transducer so far-field
    # noise cells cannot sneak into an unclosed gap beyond another ADCP.
    for index, placement in enumerate(layout.placements):
        cells = sorted(set(won_by_placement[index]))
        contiguous = []
        for cell in cells:
            if not contiguous or cell == contiguous[-1] + 1:
                contiguous.append(cell)
            else:
                break
        placement.instrument.selected_cells = set(contiguous)


def _ordered_dataset_keys(instruments) -> list[str]:
    present = set()
    extras = []
    for inst in instruments:
        for key in inst.datasets:
            present.add(key)
            if key not in FILTER_OUTPUT_KEYS and key not in extras:
                extras.append(key)
    return [key for key in FILTER_OUTPUT_KEYS if key in present] + extras


def _time_indexer(inst, target_index: pd.DatetimeIndex, ref_step: pd.Timedelta | None):
    if inst.time_index.equals(target_index):
        return None
    inst_step = inst.sampling_interval
    steps = [s for s in (ref_step, inst_step) if s is not None]
    tolerance = max(steps) * 0.55 if steps else None
    return inst.time_index.get_indexer(target_index, method="nearest", tolerance=tolerance)


def combine_mooring(layout: MooringLayout | None) -> CombinedColumn | None:
    """Build the combined water-column dataset from currently selected cells."""
    if layout is None or not layout.placements:
        return None

    _origin, first_center, step = _grid_anchor(layout)
    per_placement_kept = [
        p.kept_below_surface_cells(layout.surface_depth) for p in layout.placements
    ]
    candidates = _collect_candidates(layout, only_selected=True)
    ref_inst = layout.deepest.instrument
    aux_df = None if ref_inst.auxiliary_df is None else ref_inst.auxiliary_df.copy()

    if not candidates:
        return CombinedColumn(
            datasets={},
            auxiliary_df=aux_df,
            cell_size=step,
            n_kept=0,
            duplicate_slots=0,
            handoff_heights=[],
            per_placement_kept=per_placement_kept,
        )

    by_slot: dict[int, list[_CellCandidate]] = {}
    for candidate in candidates:
        by_slot.setdefault(candidate.slot, []).append(candidate)

    duplicate_slots = sum(1 for group in by_slot.values() if len(group) > 1)
    winners = {
        slot: min(group, key=lambda c: (c.beam_distance, c.placement_index))
        for slot, group in by_slot.items()
    }

    slot_min, slot_max = min(winners), max(winners)
    slots = list(range(slot_min, slot_max + 1))
    columns = [round(first_center + slot * step, 4) for slot in slots]

    handoff_heights = []
    prev_slot = prev_owner = None
    for slot in sorted(winners):
        owner = winners[slot].placement_index
        if prev_owner is not None and owner != prev_owner:
            mid_height = first_center + ((prev_slot + slot) / 2.0) * step
            handoff_heights.append(float(mid_height))
        prev_slot, prev_owner = slot, owner

    target_index = ref_inst.time_index
    ref_step = ref_inst.sampling_interval
    used_placements = {w.placement_index for w in winners.values()}
    indexers = {
        idx: _time_indexer(layout.placements[idx].instrument, target_index, ref_step)
        for idx in used_placements
    }

    n_times = len(target_index)
    n_cols = len(slots)
    instruments = [p.instrument for p in layout.placements]
    combined_datasets: dict[str, pd.DataFrame] = {}

    for key in _ordered_dataset_keys(instruments):
        grid = np.full((n_times, n_cols), np.nan, dtype=float)
        for col_idx, slot in enumerate(slots):
            winner = winners.get(slot)
            if winner is None:
                continue
            inst = instruments[winner.placement_index]
            source_df = inst.datasets.get(key)
            if source_df is None:
                continue
            col_values = np.asarray(source_df.iloc[:, winner.column_pos], dtype=float)
            indexer = indexers[winner.placement_index]
            if indexer is None:
                grid[:, col_idx] = col_values
            else:
                valid = indexer >= 0
                grid[valid, col_idx] = col_values[indexer[valid]]
        combined_datasets[key] = pd.DataFrame(grid, index=target_index, columns=columns)

    return CombinedColumn(
        datasets=combined_datasets,
        auxiliary_df=aux_df,
        cell_size=step,
        n_kept=len(winners),
        duplicate_slots=duplicate_slots,
        handoff_heights=handoff_heights,
        per_placement_kept=per_placement_kept,
    )
