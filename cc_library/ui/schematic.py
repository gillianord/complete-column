"""Mooring schematic drawing (matplotlib) and ADCP model images."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from matplotlib import cm
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import Patch

from cc_library.mooring import (
    ADCP_MODELS,
    SIDE_LOBE_FRACTION,
    MooringLayout,
    aligned_cell_centers,
    cell_gaps,
    side_lobe_depth,
    side_lobe_reference,
)
from cc_library.paths import resource_path

IMAGE_HEIGHT_PX = 160
SCHEMATIC_IMAGE_HEIGHT_PX = 50
# Horizontal layout in screen pixels (x data units are pixels), so lanes keep
# their size instead of stretching with the window. Each instrument gets one
# lane: cell lines as wide as the widest image (plus padding), with the image
# centered under (up-looking) or over (down-looking) them.
X_MARGIN_PX = 6
MOORING_GAP_PX = 6
LINE_PADDING_PX = 4
LANE_GAP_PX = 14
# Room for the depth axis (left) and distance-from-deepest twin axis (right).
AXES_DECORATION_PX = 60
TWIN_AXIS_DECORATION_PX = 50
MIN_FIGURE_WIDTH_PX = 260
MAX_LABELED_CELLS = 30
ALIGNED_COLOR = "limegreen"
MISALIGNED_GAP_COLOR = "darkorange"
DISCARDED_COLOR = "0.75"
DISCARDED_TEXT_COLOR = "0.62"
SIDE_LOBE_COLOR = "mediumpurple"

SCHEMATIC_LANGUAGES = {"English": "en", "Español": "es"}
SCHEMATIC_TEXT = {
    "en": {
        "empty": "Load raw ADCP data to build the mooring schematic.",
        "title": "Mooring schematic",
        "unified": " (unified)",
        "max_depth_of": "max. depth of",
        "depth": "Depth (m)",
        "distance_from": "Distance from #{index} (m)",
        "surface": "Estimated surface",
        "shift": "shift",
        "aligned": "aligned",
        "consecutive": "consecutive",
        "overlap": "overlap",
        "side_lobe_label": "{percent:g}% of {depth:.1f} m",
        "blanking": "Blanking",
        "cell_center": "Cell center",
        "cell_boundary": "Cell boundary",
        "instrument_depth": "Instrument depth",
        "aligned_centers": "Aligned centers",
        "discarded": "Discarded cell",
        "alignment_gap": "Alignment gap",
        "not_covered": "Not covered",
        "side_lobe": "Side-lobe zone",
    },
    "es": {
        "empty": "Cargue datos ADCP para construir el esquema del fondeo.",
        "title": "Esquema del fondeo",
        "unified": " (unificado)",
        "max_depth_of": "prof. máx. de",
        "depth": "Profundidad (m)",
        "distance_from": "Distancia desde #{index} (m)",
        "surface": "Superficie estimada",
        "shift": "desplaz.",
        "aligned": "alineado",
        "consecutive": "consecutivo",
        "overlap": "traslape",
        "side_lobe_label": "{percent:g}% de {depth:.1f} m",
        "blanking": "Blanking",
        "cell_center": "Centro de celda",
        "cell_boundary": "Límite de celda",
        "instrument_depth": "Profundidad del instrumento",
        "aligned_centers": "Centros alineados",
        "discarded": "Celda descartada",
        "alignment_gap": "Desfase de alineación",
        "not_covered": "Sin cobertura",
        "side_lobe": "Zona de lóbulos laterales",
    },
}


def _text(lang: str) -> dict[str, str]:
    return SCHEMATIC_TEXT.get(lang, SCHEMATIC_TEXT["en"])


@lru_cache(maxsize=None)
def instrument_image(model: str, down_looking: bool, height_px: int = IMAGE_HEIGHT_PX):
    """RGBA PIL image of the ADCP model with a transparent background.

    Source images show the transducer head at the top, so down-looking
    instruments are flipped vertically.
    """
    from PIL import Image, ImageDraw

    image = Image.open(resource_path("cc_library", "adcp_img", ADCP_MODELS[model])).convert("RGBA")
    scale = height_px / image.height
    image = image.resize(
        (max(1, round(image.width * scale)), height_px), Image.Resampling.LANCZOS
    )
    width, height = image.size
    # Flood fill from the corners so white parts of the housing stay opaque.
    for corner in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
        r, g, b, a = image.getpixel(corner)
        if a > 0 and min(r, g, b) >= 235:
            ImageDraw.floodfill(image, corner, (255, 255, 255, 0), thresh=12)
    if down_looking:
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def instrument_colors(n: int):
    """Blues from light (shallowest, first) to dark (deepest, last)."""
    if n == 1:
        return [cm.Blues(0.95)]
    return [cm.Blues(0.45 + 0.5 * i / (n - 1)) for i in range(n)]


def instrument_label(index: int, placement, lang: str = "en") -> str:
    """Short lane label; index is the 0-based position in the shallow -> deep order."""
    arrow = "\u2191" if placement.instrument.up_looking else "\u2193"
    label = f"#{index + 1}\n{arrow} {placement.depth:.1f} m"
    if not placement.in_record:
        label += " *"
    if placement.instrument.center_offset:
        label += f"\n{_text(lang)['shift']} {placement.instrument.center_offset:+.1f}"
    return label


def gap_label(gap, lang: str = "en") -> str:
    text = _text(lang)
    if gap.aligned:
        return text["aligned"] if gap.overlapping else text["consecutive"]
    if gap.size < 0:
        return f"{text['overlap']} {-gap.size:.2f} m"
    return f"{gap.size:.2f} m"


def _draw_side_lobe_zone(ax, layout: MooringLayout, x_max: float, lang: str) -> bool:
    """Shade the near-surface layer that may be contaminated by side lobes."""
    bottom = side_lobe_depth(layout)
    reference = side_lobe_reference(layout)
    if bottom is None or bottom <= layout.surface_depth:
        return False
    ax.axhspan(
        layout.surface_depth, bottom,
        color=SIDE_LOBE_COLOR, alpha=0.18, zorder=0.5, linewidth=0,
    )
    ax.axhline(bottom, color=SIDE_LOBE_COLOR, linewidth=0.9, linestyle="-.", zorder=3.6)
    ax.text(
        x_max - 4, bottom, _text(lang)["side_lobe_label"].format(
            percent=SIDE_LOBE_FRACTION * 100, depth=reference.depth - layout.surface_depth
        ),
        ha="right", va="bottom", fontsize=6, color="indigo", zorder=8,
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.7, "pad": 0.5},
    )
    return True


def _draw_cell_gap(ax, gap, x_left, x_right, lang: str = "en"):
    """Draw green lines when consecutive, or shade and label the alignment gap."""
    if gap.aligned:
        if not gap.overlapping:
            for depth in (gap.upper_center, gap.lower_center):
                ax.plot(
                    [x_left, x_right], [depth, depth],
                    color=ALIGNED_COLOR, linewidth=1.6, zorder=4,
                )
        return

    ax.fill_between(
        [x_left, x_right], gap.top, gap.bottom,
        color=MISALIGNED_GAP_COLOR, alpha=0.3, linewidth=0, zorder=2.5,
    )
    for edge in (gap.top, gap.bottom):
        ax.plot(
            [x_left, x_right], [edge, edge],
            color=MISALIGNED_GAP_COLOR, linewidth=0.9, zorder=3.5,
        )
    x_mid = (x_left + x_right) / 2
    bbox = {
        "facecolor": "white", "edgecolor": MISALIGNED_GAP_COLOR,
        "alpha": 0.9, "pad": 1.0, "linewidth": 0.6,
    }
    if gap.overlapping:
        ax.annotate(
            gap_label(gap, lang), xy=(x_mid, gap.bottom), xytext=(0, -3),
            textcoords="offset points", fontsize=6, ha="center", va="top",
            color="saddlebrown", bbox=bbox, zorder=8,
        )
    else:
        ax.text(
            x_mid, (gap.top + gap.bottom) / 2, gap_label(gap, lang),
            fontsize=6, ha="center", va="center", color="saddlebrown",
            bbox=bbox, zorder=8,
        )


def _axes_pixel_size(ax) -> tuple[float, float]:
    bbox = ax.get_window_extent()
    return max(bbox.width, 200.0), max(bbox.height, 200.0)


def _vertical_limits(layout: MooringLayout, image_px: float, axes_height_px: float):
    """(y_bottom, y_top) so lines, the surface and every instrument image fit."""
    placements = layout.placements
    shallow = layout.surface_depth
    deep = max(max(p.measured_range[1] for p in placements), layout.deepest.depth)
    core = max(deep - shallow, 1.0)
    pad = max(1.0, 0.03 * core)
    # Images are drawn at a fixed pixel size: convert their height to metres.
    image_fraction = min((image_px + 10) / axes_height_px, 0.4)
    image_m = image_fraction * (core + 2 * pad) / (1 - image_fraction)

    y_top = shallow - 2 * pad
    y_bottom = deep + pad
    for placement in placements:
        if placement.instrument.up_looking:
            y_bottom = max(y_bottom, placement.depth + image_m)
        else:
            y_top = min(y_top, placement.depth - image_m)
    return y_bottom, y_top


def _lane_geometry(placements, dpi: float):
    """(images, scale, image_height_px, line_px, lane_px) at the given figure dpi."""
    # Pixel constants are defined at 100 dpi; follow the canvas dpi (high-DPI screens).
    scale = dpi / 100.0
    images = [
        instrument_image(p.instrument.model, not p.instrument.up_looking) for p in placements
    ]
    image_height_px = SCHEMATIC_IMAGE_HEIGHT_PX * scale
    line_px = max(image.width for image in images) * image_height_px / IMAGE_HEIGHT_PX
    line_px += LINE_PADDING_PX * scale
    lane_px = line_px + LANE_GAP_PX * scale
    return images, scale, image_height_px, line_px, lane_px


def schematic_figure_width_px(layout: MooringLayout | None, dpi: float) -> float:
    """Figure width that fits one lane per instrument plus the depth axis decorations."""
    scale = dpi / 100.0
    minimum = MIN_FIGURE_WIDTH_PX * scale
    if layout is None or not layout.placements:
        return minimum
    _images, scale, _image_h, _line_px, lane_px = _lane_geometry(layout.placements, dpi)
    width = (
        AXES_DECORATION_PX + TWIN_AXIS_DECORATION_PX + X_MARGIN_PX + MOORING_GAP_PX
    ) * scale
    width += len(layout.placements) * lane_px
    return max(minimum, width)


def _draw_distance_from_deepest_axis(ax, layout: MooringLayout, y_bottom, y_top, lang="en"):
    """Right twin axis: distance above the deepest ADCP, ticked on its cell centers.

    Faint horizontal lines at those ticks give a regular reference grid for
    aligning the cell centers of the other ADCPs.
    """
    deepest = layout.deepest
    inst = deepest.instrument
    deepest_index = len(layout.placements)
    origin = deepest.depth

    def depth_to_height(depth):
        return origin - np.asarray(depth, dtype=float)

    twin = ax.secondary_yaxis("right", functions=(depth_to_height, depth_to_height))
    twin.set_ylabel(_text(lang)["distance_from"].format(index=deepest_index), fontsize=8)
    twin.tick_params(labelsize=6)

    first_center = float(depth_to_height(
        inst.distance_to_depth(inst.cell_center_distances()[0], origin)
    ))
    step = inst.cell_size
    heights = np.arange(
        first_center + np.floor((origin - y_bottom - first_center) / step) * step,
        origin - y_top + step,
        step,
    )
    twin.set_yticks(heights)
    twin.yaxis.set_major_formatter(lambda value, _pos: f"{value:g}")
    for height in heights:
        ax.axhline(origin - height, color="0.88", linewidth=0.6, zorder=0)


def draw_mooring_schematic(
    ax, layout: MooringLayout | None, unified: bool = False, lang: str = "en"
):
    """Draw the mooring at the layout reference time on ax (depth positive down).

    unified: the combined dataset is set; only kept cells are drawn and the
    alignment aids (green lines, alignment gaps) are hidden.
    lang: "en" or "es" for every text on the figure.
    """
    text = _text(lang)
    ax.clear()
    if layout is None or not layout.placements:
        ax.set_axis_off()
        ax.text(
            0.5, 0.5, text["empty"],
            ha="center", va="center", transform=ax.transAxes, color="gray",
        )
        return
    ax.set_axis_on()

    placements = layout.placements
    colors = instrument_colors(len(placements))
    n = len(placements)

    axes_width_px, axes_height_px = _axes_pixel_size(ax)
    images, scale, image_height_px, line_px, lane_px = _lane_geometry(
        placements, ax.figure.dpi
    )
    # Shrink everything proportionally when the lanes do not fit the axes.
    needed_px = (X_MARGIN_PX + MOORING_GAP_PX) * scale + n * lane_px
    fit = min(1.0, axes_width_px / needed_px)
    scale *= fit
    image_height_px *= fit
    line_px *= fit
    lane_px *= fit
    zoom = image_height_px / IMAGE_HEIGHT_PX
    x_min = -X_MARGIN_PX * scale
    x_max = x_min + axes_width_px

    y_bottom, y_top = _vertical_limits(layout, image_height_px, axes_height_px)
    surface = layout.surface_depth

    for gap_top, gap_bottom in layout.gaps:
        ax.axhspan(gap_top, gap_bottom, color="red", alpha=0.08, zorder=0, linewidth=0)
    shown_side_lobe = _draw_side_lobe_zone(ax, layout, x_max, lang)

    ax.plot(
        [0, 0], [placements[0].depth, y_bottom],
        color="dimgray", linewidth=1.5, zorder=1,
    )

    lane_lefts = [MOORING_GAP_PX * scale + i * lane_px for i in range(n)]
    lane_centers = []
    placement_centers = [p.cell_center_depths() for p in placements]

    def _cell_kept_near(p_idx: int, target_depth: float) -> bool:
        depths = placement_centers[p_idx]
        if depths.size == 0:
            return False
        pos = int(np.argmin(np.abs(depths - target_depth)))
        return (pos + 1) in placements[p_idx].instrument.selected_cells

    alignments = [] if unified else aligned_cell_centers(layout)
    shown_alignments = False
    for i, j, depth in alignments:
        if _cell_kept_near(i, depth) or _cell_kept_near(j, depth):
            shown_alignments = True
            ax.plot(
                [lane_lefts[i], lane_lefts[j] + line_px], [depth, depth],
                color=ALIGNED_COLOR, linewidth=1.6, zorder=3.8,
            )
    gaps = [] if unified else cell_gaps(layout)
    for gap in gaps:
        if gap.aligned and not gap.overlapping:
            if not (
                _cell_kept_near(gap.upper, gap.upper_center)
                or _cell_kept_near(gap.lower, gap.lower_center)
            ):
                continue
            shown_alignments = True
        _draw_cell_gap(ax, gap, lane_lefts[gap.upper], lane_lefts[gap.lower] + line_px, lang)

    any_discarded = False
    for index, (placement, color, image) in enumerate(zip(placements, colors, images)):
        inst = placement.instrument
        left = lane_lefts[index]
        right = left + line_px
        center = (left + right) / 2
        lane_centers.append(center)
        selected = inst.selected_cells

        def hline(depth, line_color=color, zorder=3, **style):
            if depth >= surface:
                ax.plot([left, right], [depth, depth], color=line_color, zorder=zorder, **style)

        ax.plot(
            [0, left], [placement.depth, placement.depth],
            color=color, linewidth=0.8, linestyle=":", zorder=2,
        )
        ax.plot(0, placement.depth, "o", color=color, markersize=5, zorder=4)

        hline(float(inst.distance_to_depth(inst.blanking, placement.depth)),
              linewidth=2.0, solid_capstyle="butt")
        centers = placement_centers[index]
        for cell_number, depth in enumerate(centers, start=1):
            if depth < surface:
                continue
            if cell_number in selected:
                hline(depth, linewidth=1.2, zorder=3)
            elif not unified:
                any_discarded = True
                hline(depth, line_color="white", linewidth=2.6, zorder=4.2)
                hline(depth, line_color=DISCARDED_COLOR, linewidth=1.0, zorder=4.3)
        for k, distance in enumerate(inst.cell_boundary_distances()):
            neighbors = [c for c in (k, k + 1) if 1 <= c <= inst.n_cells]
            boundary_kept = any(c in selected for c in neighbors)
            if unified and not boundary_kept:
                continue
            # Behind the transducer (Z-Cell): drawn over the ADCP image.
            hline(
                float(inst.distance_to_depth(distance, placement.depth)),
                line_color=color if boundary_kept else "0.84",
                zorder=7 if distance < 0 else 3,
                linewidth=0.9 if boundary_kept else 0.7,
                linestyle="--",
            )

        step = 1 if inst.n_cells <= MAX_LABELED_CELLS else 5
        for cell_number, depth in enumerate(centers, start=1):
            if cell_number not in (1, inst.n_cells) and cell_number % step:
                continue
            if depth < surface:
                continue
            kept = cell_number in selected
            if unified and not kept:
                continue
            ax.text(
                right + 2 * scale, depth, str(cell_number),
                fontsize=6, va="center", ha="left",
                color=color if kept else DISCARDED_TEXT_COLOR, zorder=5,
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.3},
            )

        # Anchor the transducer head (top of an up-looking image, bottom of a
        # flipped down-looking one) at the instrument depth.
        box_alignment = (0.5, 1.0) if inst.up_looking else (0.5, 0.0)
        ax.add_artist(
            AnnotationBbox(
                OffsetImage(np.asarray(image), zoom=zoom, dpi_cor=False),
                (center, placement.depth),
                frameon=False, box_alignment=box_alignment, zorder=6,
            )
        )

    amplitude = 0.005 * (y_bottom - y_top)
    x = np.linspace(x_min, x_max, 400)
    ax.plot(x, surface + amplitude * np.sin(2 * np.pi * x / 40.0),
            color="navy", linewidth=1.5, zorder=4)
    ax.text(
        x_max - 4, surface - 2 * amplitude, text["surface"],
        ha="right", va="bottom", fontsize=7, color="navy", zorder=5,
    )

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_bottom, y_top)
    ax.set_ylabel(text["depth"])
    ax.set_xticks(
        lane_centers,
        [instrument_label(i, p, lang) for i, p in enumerate(placements)],
        fontsize=7,
    )
    ax.tick_params(axis="x", length=0)
    ax.tick_params(axis="y", labelsize=7)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    _draw_distance_from_deepest_axis(ax, layout, y_bottom, y_top, lang)

    title = text["title"] + (text["unified"] if unified else "")
    ref_index = next(
        (i for i, p in enumerate(placements) if p.instrument is layout.reference_instrument),
        None,
    )
    if layout.reference_time is not None and ref_index is not None:
        title += (
            f"\n{layout.reference_time:%Y-%m-%d %H:%M}"
            f" ({text['max_depth_of']} #{ref_index + 1})"
        )

    legend_handles = [
        Line2D([], [], color="0.3", linewidth=2.0, label=text["blanking"]),
        Line2D([], [], color="0.3", linewidth=1.2, label=text["cell_center"]),
        Line2D([], [], color="0.3", linewidth=0.9, linestyle="--", label=text["cell_boundary"]),
        Line2D([], [], color="0.3", linewidth=0.8, linestyle=":", marker="o",
               markersize=4, label=text["instrument_depth"]),
    ]
    if shown_alignments:
        legend_handles.append(
            Line2D([], [], color=ALIGNED_COLOR, linewidth=1.6, label=text["aligned_centers"])
        )
    if any_discarded:
        legend_handles.append(
            Line2D([], [], color=DISCARDED_COLOR, linewidth=1.2, label=text["discarded"])
        )
    if any(not gap.aligned for gap in gaps):
        legend_handles.append(
            Patch(color=MISALIGNED_GAP_COLOR, alpha=0.35, label=text["alignment_gap"])
        )
    if layout.gaps:
        legend_handles.append(Patch(color="red", alpha=0.15, label=text["not_covered"]))
    if shown_side_lobe:
        legend_handles.append(Patch(color=SIDE_LOBE_COLOR, alpha=0.3, label=text["side_lobe"]))
    legend_columns = 2
    ax.legend(
        handles=legend_handles, loc="lower center", bbox_to_anchor=(0.5, 1.0),
        ncol=legend_columns, fontsize=7, frameon=False,
    )
    legend_rows = -(-len(legend_handles) // legend_columns)
    ax.set_title(title, fontsize=9, pad=6 + 11 * legend_rows)


def save_schematic_png(
    layout: MooringLayout, path: str, unified: bool = True, dpi: int = 150, lang: str = "en"
):
    """Render the schematic on its own figure (independent of the window) and save it."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    width_px = schematic_figure_width_px(layout, dpi)
    figure = Figure(figsize=(width_px / dpi, 9.0), dpi=dpi, layout="constrained")
    FigureCanvasAgg(figure)
    ax = figure.add_subplot()
    # Axes size must be known before drawing: image sizes are in screen pixels.
    figure.canvas.draw()
    draw_mooring_schematic(ax, layout, unified, lang)
    figure.savefig(path, dpi=dpi, facecolor="white")
