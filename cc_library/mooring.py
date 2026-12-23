"""Mooring geometry: ADCP models, cell layout, reference timestamp and coverage."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# Display name -> image file (cc_library/adcp_img) used in the mooring schematic.
ADCP_MODELS = {
    "Aquadopp profiler 400kHz": "Nortek_Aquadopp-profiler-400kHz.png",
    "Aquadopp profiler Z-Cell 1MHz": "Nortek_Aquadopp-profiler-Z-Cell_1MHz.png",
    "Aquadopp profiler Gen2 400kHz": "Nortek_Aquadopp-profiler_Gen2_400kHz.png",
    "Aquadopp profiler Z-Cell Gen2 400kHz": "Nortek_Aquadopp-profiler_Gen2_400kHz_Z-Cell.png",
    "AWAC 400kHz": "Nortek_AWAC_400kHz.png",
    "AWAC Gen2 400kHz": "Nortek_AWAC-Gen2_400kHz.png",
    "Signature 500 kHz": "Nortek_Signature500_500kHz.png",
}

# 1 dbar of sea-water pressure is approximately 1 m of depth.
DBAR_TO_M = 1.0

# Gaps/overlaps smaller than this (m) are treated as numerical noise.
COVERAGE_TOLERANCE_M = 1e-3
# Cell centers of two ADCPs closer than this (m) count as lined up: half the
# 0.1 m cell-center shift step, so the best reachable shift always qualifies.
ALIGNMENT_TOLERANCE_M = 0.05 + 1e-6
# Rule of thumb: side-lobe reflections off the surface contaminate the top
# 10 % of the water column above an up-looking ADCP.
SIDE_LOBE_FRACTION = 0.10


@dataclass(eq=False)
class ADCPInstrument:
    """One loaded ADCP deployment plus the user's orientation/model choice."""

    name: str
    filepaths: list[str]
    model: str
    up_looking: bool
    datasets: dict[str, pd.DataFrame]
    auxiliary_df: pd.DataFrame | None
    cell_size: float
    blanking: float
    # Used instead of pressure when the file has no usable pressure record.
    nominal_depth: float | None = None
    # Vertical shift of the cell centers (m, + = toward the surface) chosen to
    # align cells between ADCPs; limited to +/- half a cell (cells overlap by
    # half a cell on each side, so the physical extent still covers the shift).
    center_offset: float = 0.0
    # 1-based cell numbers kept when combining instruments into one column.
    selected_cells: set[int] | None = None

    def __post_init__(self):
        if self.selected_cells is None:
            self.selected_cells = set(range(1, self.n_cells + 1))
        else:
            self.selected_cells = set(self.selected_cells)

    @property
    def orientation_label(self) -> str:
        return "Up-looking" if self.up_looking else "Down-looking"

    @property
    def along_beam_offset(self) -> float:
        """center_offset expressed as a change in distance from the transducer."""
        return self.center_offset if self.up_looking else -self.center_offset

    @property
    def is_z_cell(self) -> bool:
        return "Z-Cell" in self.model

    @property
    def z_cell_shift(self) -> float:
        """Correction applied to the reader's column distances (blanking + n * cell_size).

        A Z-Cell's first cell comes from separate horizontal beams at the ADCP
        level (no blanking), so cell n >= 2 sits where a regular cell n - 1 would.
        Cell 1 is placed one cell size before cell 2 for continuity.
        """
        return -self.cell_size if self.is_z_cell else 0.0

    def cell_distances(self, columns=None) -> np.ndarray:
        """Adjusted distance from the ADCP of each dataset column (cell center)."""
        if columns is None:
            columns = self.datasets["velocity"].columns
        columns = np.asarray(columns, dtype=float)
        return columns + self.z_cell_shift + self.along_beam_offset

    @property
    def n_cells(self) -> int:
        return int(self.datasets["velocity"].shape[1])

    @property
    def near_distance(self) -> float:
        """Distance from the transducer to the near edge of the measured range."""
        return 0.0 if self.is_z_cell else self.blanking

    @property
    def covered_distance(self) -> float:
        """Distance from the transducer to the far edge of the last cell."""
        return (self.blanking + self.n_cells * self.cell_size + self.cell_size
                + self.z_cell_shift)

    def cell_center_distances(self) -> np.ndarray:
        """Cell n (1-based) is centered at blanking + n * cell_size (+ Z-Cell and alignment shifts)."""
        n = np.arange(1, self.n_cells + 1, dtype=float)
        return self.blanking + n * self.cell_size + self.z_cell_shift + self.along_beam_offset

    def cell_boundary_distances(self) -> np.ndarray:
        """Midpoints separating consecutive cells (N + 1 boundaries, + shifts).

        A Z-Cell's first boundary is negative: it lies behind the transducer.
        """
        k = np.arange(0, self.n_cells + 1, dtype=float)
        return (self.blanking + self.cell_size / 2.0 + k * self.cell_size
                + self.z_cell_shift + self.along_beam_offset)

    def distance_to_depth(self, distance, instrument_depth: float):
        """Convert distance from the transducer to depth (m, positive down)."""
        distance = np.asarray(distance, dtype=float)
        if self.up_looking:
            return instrument_depth - distance
        return instrument_depth + distance

    def measured_depth_range(self, instrument_depth: float) -> tuple[float, float]:
        """(shallow, deep) depth limits from the near edge to the last cell edge."""
        near = float(self.distance_to_depth(self.near_distance, instrument_depth))
        far = float(self.distance_to_depth(self.covered_distance, instrument_depth))
        return min(near, far), max(near, far)

    @property
    def time_index(self) -> pd.DatetimeIndex:
        return pd.DatetimeIndex(pd.to_datetime(self.datasets["velocity"].index))

    @property
    def sampling_interval(self) -> pd.Timedelta | None:
        diffs = pd.Series(self.time_index).diff().dropna()
        diffs = diffs[diffs > pd.Timedelta(0)]
        return None if diffs.empty else diffs.median()

    @property
    def pressure(self) -> pd.Series | None:
        """Pressure (dbar) on a sorted, unique datetime index; None if unavailable."""
        aux = self.auxiliary_df
        if aux is None or "Pressure" not in aux.columns:
            return None
        series = pd.to_numeric(aux["Pressure"], errors="coerce")
        series.index = pd.DatetimeIndex(pd.to_datetime(series.index))
        series = series.dropna().sort_index()
        series = series[~series.index.duplicated(keep="first")]
        return None if series.empty else series

    def representative_depth(self) -> float | None:
        pressure = self.pressure
        if pressure is not None:
            return float(pressure.median()) * DBAR_TO_M
        return self.nominal_depth

    def depth_at(self, timestamp) -> tuple[float | None, pd.Timestamp | None]:
        """Depth (m) at the pressure sample nearest to timestamp, and that sample's time."""
        pressure = self.pressure
        if pressure is None or timestamp is None:
            return self.nominal_depth, None
        idx = int(pressure.index.get_indexer([pd.Timestamp(timestamp)], method="nearest")[0])
        return float(pressure.iloc[idx]) * DBAR_TO_M, pressure.index[idx]


@dataclass
class InstrumentPlacement:
    instrument: ADCPInstrument
    depth: float
    # False when the nearest sample is far from the reference time
    # (instrument not recording then).
    in_record: bool = True

    @property
    def measured_range(self) -> tuple[float, float]:
        return self.instrument.measured_depth_range(self.depth)

    def cell_center_depths(self) -> np.ndarray:
        return np.asarray(
            self.instrument.distance_to_depth(
                self.instrument.cell_center_distances(), self.depth
            ),
            dtype=float,
        )

    def below_surface_cells(self, surface_depth: float = 0.0) -> list[int]:
        return [
            i + 1 for i, depth in enumerate(self.cell_center_depths()) if depth >= surface_depth
        ]

    def kept_below_surface_cells(self, surface_depth: float = 0.0) -> list[int]:
        selected = self.instrument.selected_cells
        return [cell for cell in self.below_surface_cells(surface_depth) if cell in selected]


@dataclass
class MooringLayout:
    reference_time: pd.Timestamp | None
    reference_instrument: ADCPInstrument | None
    # Sorted shallow -> deep.
    placements: list[InstrumentPlacement]
    target_top: float
    target_bottom: float
    gaps: list[tuple[float, float]] = field(default_factory=list)
    surface_depth: float = 0.0

    @property
    def deepest(self) -> InstrumentPlacement | None:
        return self.placements[-1] if self.placements else None

    @property
    def covered_length(self) -> float:
        total = self.target_bottom - self.target_top
        return total - sum(b - a for a, b in self.gaps)

    @property
    def fully_covered(self) -> bool:
        return not self.gaps


def common_recording_window(instruments) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Period when every instrument is recording, or None if they do not overlap."""
    starts, ends = [], []
    for instrument in instruments:
        index = instrument.time_index
        if len(index) == 0:
            continue
        starts.append(index.min())
        ends.append(index.max())
    if not starts:
        return None
    start, end = max(starts), min(ends)
    return (start, end) if start <= end else None


def reference_timestamp(instruments) -> tuple[pd.Timestamp | None, ADCPInstrument | None]:
    """Time of maximum pressure of the deepest ADCP that has a pressure record.

    The search is restricted to the period when all instruments are recording
    whenever such a common period exists.
    """
    with_pressure = [inst for inst in instruments if inst.pressure is not None]
    if not with_pressure:
        return None, None
    deepest = max(with_pressure, key=lambda inst: inst.representative_depth())
    pressure = deepest.pressure
    window = common_recording_window(instruments)
    if window is not None:
        windowed = pressure.loc[window[0]:window[1]]
        if not windowed.empty:
            pressure = windowed
    return pressure.idxmax(), deepest


def coverage_gaps(intervals, top: float, bottom: float, tol: float = COVERAGE_TOLERANCE_M):
    """Depth ranges within [top, bottom] not covered by any (shallow, deep) interval."""
    gaps = []
    cursor = top
    for shallow, deep in sorted(intervals):
        if cursor >= bottom:
            break
        if shallow > cursor:
            gaps.append((cursor, min(shallow, bottom)))
        cursor = max(cursor, deep)
    if cursor < bottom:
        gaps.append((cursor, bottom))
    return [(a, b) for a, b in gaps if b - a > tol]


def _center_depths(layout: MooringLayout) -> list[np.ndarray]:
    """Sorted cell-center depths (shallow -> deep) of each placement below the surface."""
    result = []
    for p in layout.placements:
        depths = np.asarray(
            p.instrument.distance_to_depth(p.instrument.cell_center_distances(), p.depth),
            dtype=float,
        )
        result.append(np.sort(depths[depths >= layout.surface_depth]))
    return result


def aligned_cell_centers(layout: MooringLayout | None, tolerance: float = ALIGNMENT_TOLERANCE_M):
    """(i, j, depth) for cell centers of placements i < j that sit at the same depth.

    Only centers below the estimated surface are considered; depth is the mean
    of the two matched centers.
    """
    if layout is None:
        return []
    centers = _center_depths(layout)
    matches = []
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            if centers[j].size == 0:
                continue
            for depth in centers[i]:
                k = int(np.argmin(np.abs(centers[j] - depth)))
                if abs(centers[j][k] - depth) <= tolerance:
                    matches.append((i, j, float((depth + centers[j][k]) / 2.0)))
    return matches


@dataclass
class CellGap:
    """Alignment gap between two depth-consecutive ADCPs (depths in m, positive down).

    When ``overlapping`` is False, the two profiles do not share a depth range
    and ``top..bottom`` spans the facing cell boundaries (``size < 0`` if shifted
    past consecutive). When ``overlapping`` is True, ``top..bottom`` spans the
    closest pair of cell centers at the deeper end of the overlap.
    """

    upper: int
    lower: int
    upper_center: float
    lower_center: float
    top: float
    bottom: float
    size: float
    overlapping: bool
    tolerance: float = ALIGNMENT_TOLERANCE_M

    @property
    def aligned(self) -> bool:
        return abs(self.size) <= self.tolerance


def cell_gaps(layout: MooringLayout | None, tolerance: float = ALIGNMENT_TOLERANCE_M):
    """CellGap for each pair of depth-consecutive placements."""
    if layout is None:
        return []
    centers = _center_depths(layout)
    gaps = []
    for i in range(len(centers) - 1):
        a, b = centers[i], centers[i + 1]
        if a.size == 0 or b.size == 0:
            continue
        cs_a = layout.placements[i].instrument.cell_size
        cs_b = layout.placements[i + 1].instrument.cell_size
        half_cell = (cs_a + cs_b) / 4.0

        if b[0] - a[-1] > half_cell:
            upper_center, lower_center = float(a[-1]), float(b[0])
            upper_edge = upper_center + cs_a / 2.0
            lower_edge = lower_center - cs_b / 2.0
            size = lower_edge - upper_edge
            top, bottom = min(upper_edge, lower_edge), max(upper_edge, lower_edge)
            gaps.append(
                CellGap(i, i + 1, upper_center, lower_center, top, bottom, size, False, tolerance)
            )
        elif a[0] - b[-1] > half_cell:
            upper_center, lower_center = float(b[-1]), float(a[0])
            upper_edge = upper_center + cs_b / 2.0
            lower_edge = lower_center - cs_a / 2.0
            size = lower_edge - upper_edge
            top, bottom = min(upper_edge, lower_edge), max(upper_edge, lower_edge)
            gaps.append(
                CellGap(i, i + 1, upper_center, lower_center, top, bottom, size, False, tolerance)
            )
        else:
            if a[-1] <= b[-1]:
                c_a = float(a[-1])
                c_b = float(b[int(np.argmin(np.abs(b - c_a)))])
            else:
                c_b = float(b[-1])
                c_a = float(a[int(np.argmin(np.abs(a - c_b)))])
            top, bottom = min(c_a, c_b), max(c_a, c_b)
            gaps.append(
                CellGap(i, i + 1, top, bottom, top, bottom, bottom - top, True, tolerance)
            )
    return gaps


def side_lobe_reference(layout: MooringLayout | None) -> InstrumentPlacement | None:
    """Shallowest up-looking placement (the one whose beams reach the surface)."""
    if layout is None:
        return None
    up_looking = [p for p in layout.placements if p.instrument.up_looking]
    return min(up_looking, key=lambda p: p.depth) if up_looking else None


def side_lobe_depth(layout: MooringLayout | None) -> float | None:
    """Depth (m) above which cells may suffer side-lobe surface interference."""
    reference = side_lobe_reference(layout)
    if reference is None:
        return None
    surface = layout.surface_depth
    return surface + SIDE_LOBE_FRACTION * max(reference.depth - surface, 0.0)


def build_mooring_layout(instruments) -> MooringLayout | None:
    """Place every instrument at its depth at the reference timestamp."""
    instruments = list(instruments)
    if not instruments:
        return None

    ref_time, ref_instrument = reference_timestamp(instruments)
    placements = []
    for instrument in instruments:
        depth, sample_time = instrument.depth_at(ref_time)
        if depth is None:
            continue
        in_record = True
        if sample_time is not None and ref_time is not None:
            step = instrument.sampling_interval or pd.Timedelta(0)
            in_record = abs(sample_time - ref_time) <= max(step * 1.5, pd.Timedelta(minutes=1))
        placements.append(InstrumentPlacement(instrument, depth, in_record))
    if not placements:
        return None
    placements.sort(key=lambda placement: placement.depth)

    deepest = placements[-1]
    # Nothing is measured inside the blanking zone above an up-looking bottom ADCP,
    # so the column to cover ends at its first measured depth.
    target_bottom = deepest.depth
    if deepest.instrument.up_looking:
        target_bottom -= deepest.instrument.near_distance
    target_top = 0.0
    gaps = coverage_gaps(
        [placement.measured_range for placement in placements],
        target_top,
        target_bottom,
    )
    return MooringLayout(
        reference_time=ref_time,
        reference_instrument=ref_instrument,
        placements=placements,
        target_top=target_top,
        target_bottom=target_bottom,
        gaps=gaps,
    )
