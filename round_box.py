from __future__ import annotations

import math
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tkinter import Canvas, DoubleVar, StringVar, Tk, filedialog, messagebox
from tkinter import ttk


Point = tuple[float, float]
Polyline = list[Point]
Cut = tuple[Point, Point]


@dataclass(frozen=True)
class RoundBoxParams:
    diameter: float = 90.0
    height: float = 55.0
    thickness: float = 3.0
    kerf: float = 0.10
    slot_pitch: float = 3.0
    slot_margin: float = 6.0
    bottom_tab_count: int = 24
    bottom_tab_width: float = 8.0
    bottom_tab_depth: float = 5.0
    bottom_slot_inset: float = 7.0
    seam_lock_count: int = 5
    seam_lock_width: float = 5.5
    seam_lock_depth: float = 5.0
    top_lock_count: int = 12
    top_lock_width: float = 7.0
    top_lock_depth: float = 5.0
    top_lock_offset: float = 5.0
    seam_tab: float = 12.0
    lid_overhang: float = 2.0
    spacing: float = 8.0
    circle_segments: int = 160

    def validate(self) -> None:
        values = {
            "диаметр": self.diameter,
            "высота": self.height,
            "толщина": self.thickness,
            "шаг прорезей": self.slot_pitch,
            "отступ прорезей": self.slot_margin,
            "количество зубцов дна": self.bottom_tab_count,
            "ширина зубца дна": self.bottom_tab_width,
            "глубина зубца дна": self.bottom_tab_depth,
            "отступ пазов дна": self.bottom_slot_inset,
            "количество замков шва": self.seam_lock_count,
            "ширина замка шва": self.seam_lock_width,
            "глубина замка шва": self.seam_lock_depth,
            "количество верхних замков": self.top_lock_count,
            "ширина верхнего замка": self.top_lock_width,
            "глубина верхнего замка": self.top_lock_depth,
            "отступ верхнего паза": self.top_lock_offset,
            "клапан склейки": self.seam_tab,
            "зазор между деталями": self.spacing,
        }
        for name, value in values.items():
            if value <= 0:
                raise ValueError(f"Параметр '{name}' должен быть больше 0.")
        if self.kerf < 0:
            raise ValueError("Компенсация прожига не может быть отрицательной.")
        if self.lid_overhang < 0:
            raise ValueError("Свес крышки не может быть отрицательным.")
        if self.diameter <= self.thickness * 8:
            raise ValueError("Диаметр слишком мал относительно толщины материала.")
        if self.height <= self.slot_margin * 2 + self.thickness:
            raise ValueError("Высота слишком мала для выбранных отступов прорезей.")
        if self.slot_pitch < max(self.kerf * 4, 0.4):
            raise ValueError("Шаг прорезей слишком мал для выбранной компенсации прожига.")
        if self.bottom_tab_count < 6:
            raise ValueError("Для круглого дна нужно минимум 6 зубцов.")
        neutral_circumference = math.pi * (self.diameter - self.thickness)
        tab_step = neutral_circumference / self.bottom_tab_count
        if self.bottom_tab_width >= tab_step * 0.75:
            raise ValueError("Ширина зубца дна слишком велика для выбранного количества зубцов.")
        bottom_slot_radial = self.thickness + self.kerf
        if self.bottom_slot_inset <= bottom_slot_radial / 2 + self.kerf:
            raise ValueError("Пазы дна слишком близко к внешней кромке.")
        if self.bottom_slot_inset >= self.diameter / 2 - self.thickness * 2:
            raise ValueError("Пазы дна расположены слишком близко к центру.")
        if self.seam_lock_count < 2:
            raise ValueError("Для шва нужно минимум 2 замка.")
        seam_margin = max(self.slot_margin, self.thickness * 2)
        seam_step = (self.height - seam_margin * 2) / self.seam_lock_count
        if seam_step <= 0 or self.seam_lock_width >= seam_step * 0.8:
            raise ValueError("Замки шва слишком широкие для выбранной высоты.")
        if self.seam_tab < self.thickness * 2:
            raise ValueError("Клапан шва слишком узкий для пазов.")
        if self.top_lock_count < 4:
            raise ValueError("Для крепления крышки нужно минимум 4 верхних замка.")
        top_lock_step = neutral_circumference / self.top_lock_count
        if self.top_lock_width >= top_lock_step * 0.75:
            raise ValueError("Верхние замки слишком широкие для выбранного количества.")
        if self.top_lock_offset < self.thickness:
            raise ValueError("Верхние пазы слишком близко к кромке стенки.")
        if self.top_lock_offset > self.height - self.slot_margin:
            raise ValueError("Верхние пазы расположены слишком низко.")
        if self.circle_segments < 48:
            raise ValueError("Для круглых деталей нужно минимум 48 сегментов.")


@dataclass(frozen=True)
class Panel:
    name: str
    outlines: tuple[Polyline, ...]
    cuts: tuple[Cut, ...] = ()

    @property
    def center(self) -> Point:
        min_x, min_y, max_x, max_y = panel_bounds(self)
        return ((min_x + max_x) / 2, (min_y + max_y) / 2)


def rectangle(width: float, height: float) -> Polyline:
    return [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]


def circle(radius: float, segments: int, center: Point = (0, 0)) -> Polyline:
    cx, cy = center
    return [
        (
            cx + math.cos(2 * math.pi * i / segments) * radius,
            cy + math.sin(2 * math.pi * i / segments) * radius,
        )
        for i in range(segments + 1)
    ]


def arc_points(radius: float, start_angle: float, end_angle: float, step_angle: float) -> Polyline:
    if end_angle <= start_angle:
        return []
    steps = max(1, int(math.ceil((end_angle - start_angle) / step_angle)))
    return [
        (math.cos(start_angle + (end_angle - start_angle) * i / steps) * radius,
         math.sin(start_angle + (end_angle - start_angle) * i / steps) * radius)
        for i in range(steps + 1)
    ]


def circle_with_outward_tabs(
    radius: float,
    tab_count: int,
    tab_width: float,
    tab_depth: float,
    segments: int,
    angle_offset: float = 0.0,
) -> Polyline:
    tab_angle = tab_width / radius
    step_angle = 2 * math.pi / segments
    outline: Polyline = []
    cursor = 0.0

    for index in range(tab_count):
        center_angle = angle_offset + 2 * math.pi * index / tab_count
        start_angle = max(cursor, center_angle - tab_angle / 2)
        end_angle = min(2 * math.pi, center_angle + tab_angle / 2)
        for point in arc_points(radius, cursor, start_angle, step_angle):
            if not outline or point != outline[-1]:
                outline.append(point)

        start_inner = (math.cos(start_angle) * radius, math.sin(start_angle) * radius)
        start_outer = (math.cos(start_angle) * (radius + tab_depth), math.sin(start_angle) * (radius + tab_depth))
        end_outer = (math.cos(end_angle) * (radius + tab_depth), math.sin(end_angle) * (radius + tab_depth))
        end_inner = (math.cos(end_angle) * radius, math.sin(end_angle) * radius)
        for point in (start_inner, start_outer, end_outer, end_inner):
            if not outline or point != outline[-1]:
                outline.append(point)
        cursor = end_angle

    for point in arc_points(radius, cursor, 2 * math.pi, step_angle):
        if not outline or point != outline[-1]:
            outline.append(point)
    if outline and outline[0] != outline[-1]:
        outline.append(outline[0])
    return outline


def oriented_rectangle(center: Point, tangent: Point, radial: Point, tangent_size: float, radial_size: float) -> Polyline:
    tx, ty = tangent
    rx, ry = radial
    cx, cy = center
    half_t = tangent_size / 2
    half_r = radial_size / 2
    corners = [
        (cx - tx * half_t - rx * half_r, cy - ty * half_t - ry * half_r),
        (cx + tx * half_t - rx * half_r, cy + ty * half_t - ry * half_r),
        (cx + tx * half_t + rx * half_r, cy + ty * half_t + ry * half_r),
        (cx - tx * half_t + rx * half_r, cy - ty * half_t + ry * half_r),
    ]
    return [*corners, corners[0]]


def move_polyline(polyline: Polyline, offset: Point) -> Polyline:
    ox, oy = offset
    return [(x + ox, y + oy) for x, y in polyline]


def move_cuts(cuts: tuple[Cut, ...], offset: Point) -> tuple[Cut, ...]:
    ox, oy = offset
    return tuple((((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy))) for a, b in cuts)


def panel_bounds(panel: Panel) -> tuple[float, float, float, float]:
    points = [point for outline in panel.outlines for point in outline]
    for start, end in panel.cuts:
        points.extend([start, end])
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def panel_size(panel: Panel) -> tuple[float, float]:
    min_x, min_y, max_x, max_y = panel_bounds(panel)
    return max_x - min_x, max_y - min_y


def place_panel(panel: Panel, target: Point) -> Panel:
    min_x, min_y, _, _ = panel_bounds(panel)
    offset = (target[0] - min_x, target[1] - min_y)
    return Panel(
        panel.name,
        tuple(move_polyline(outline, offset) for outline in panel.outlines),
        move_cuts(panel.cuts, offset),
    )


def bottom_tab_ranges(params: RoundBoxParams) -> list[tuple[float, float, float]]:
    neutral_diameter = params.diameter - params.thickness
    wall_length = math.pi * neutral_diameter
    step = wall_length / params.bottom_tab_count
    tab_width = max(params.thickness * 1.2, params.bottom_tab_width - params.kerf)
    return [
        (step * (index + 0.5) - tab_width / 2, step * (index + 0.5) + tab_width / 2, step * (index + 0.5))
        for index in range(params.bottom_tab_count)
    ]


def seam_lock_ranges(params: RoundBoxParams) -> list[tuple[float, float, float]]:
    margin = max(params.slot_margin, params.thickness * 2)
    usable = params.height - margin * 2
    step = usable / params.seam_lock_count
    width = max(params.thickness * 1.2, params.seam_lock_width - params.kerf)
    return [
        (margin + step * (index + 0.5) - width / 2, margin + step * (index + 0.5) + width / 2, margin + step * (index + 0.5))
        for index in range(params.seam_lock_count)
    ]


def top_lock_ranges(params: RoundBoxParams) -> list[tuple[float, float, float]]:
    neutral_diameter = params.diameter - params.thickness
    wall_length = math.pi * neutral_diameter
    step = wall_length / params.top_lock_count
    width = max(params.thickness * 1.2, params.top_lock_width + params.kerf)
    return [
        (step * (index + 0.5) - width / 2, step * (index + 0.5) + width / 2, step * (index + 0.5))
        for index in range(params.top_lock_count)
    ]


def axis_aligned_slot(center: Point, width: float, height: float) -> Polyline:
    cx, cy = center
    half_w = width / 2
    half_h = height / 2
    return [
        (cx - half_w, cy - half_h),
        (cx + half_w, cy - half_h),
        (cx + half_w, cy + half_h),
        (cx - half_w, cy + half_h),
        (cx - half_w, cy - half_h),
    ]


def wall_panel(params: RoundBoxParams) -> Panel:
    neutral_diameter = params.diameter - params.thickness
    wall_length = math.pi * neutral_diameter
    total_length = wall_length + params.seam_tab
    outline: Polyline = [(0, 0)]
    for start, end, _center in bottom_tab_ranges(params):
        outline.extend(
            [
                (start, 0),
                (start, -params.bottom_tab_depth),
                (end, -params.bottom_tab_depth),
                (end, 0),
            ]
        )
    outline.extend([(total_length, 0), (total_length, params.height), (0, params.height)])
    for start, end, _center in reversed(seam_lock_ranges(params)):
        outline.extend(
            [
                (0, end),
                (-params.seam_lock_depth, end),
                (-params.seam_lock_depth, start),
                (0, start),
            ]
        )
    outline.append((0, 0))
    cuts: list[Cut] = []

    x = params.slot_pitch
    while x < wall_length - params.slot_pitch / 2:
        cuts.append(((x, params.slot_margin), (x, params.height - params.slot_margin)))
        x += params.slot_pitch

    seam_slots = [
        axis_aligned_slot(
            (wall_length + params.seam_tab / 2, center),
            params.thickness + params.kerf,
            params.seam_lock_width + params.kerf,
        )
        for _start, _end, center in seam_lock_ranges(params)
    ]
    top_slots = [
        axis_aligned_slot(
            (center, params.height - params.top_lock_offset),
            params.top_lock_width + params.kerf,
            params.thickness + params.kerf,
        )
        for _start, _end, center in top_lock_ranges(params)
    ]

    return Panel("Гибкая стенка", tuple([outline, *seam_slots, *top_slots]), tuple(cuts))


def bottom_panel(params: RoundBoxParams) -> Panel:
    radius = params.diameter / 2
    slot_radius = radius - params.bottom_slot_inset
    slot_tangent = params.bottom_tab_width + params.kerf
    slot_radial = params.thickness + params.kerf
    outlines = [circle(radius, params.circle_segments)]
    wall_length = math.pi * (params.diameter - params.thickness)

    for _start, _end, center_x in bottom_tab_ranges(params):
        angle = center_x / wall_length * 2 * math.pi
        radial = (math.cos(angle), math.sin(angle))
        tangent = (-math.sin(angle), math.cos(angle))
        center = (radial[0] * slot_radius, radial[1] * slot_radius)
        outlines.append(oriented_rectangle(center, tangent, radial, slot_tangent, slot_radial))

    return Panel("Дно с пазами", tuple(outlines))


def lid_panel(params: RoundBoxParams) -> Panel:
    lid_radius = params.diameter / 2 + params.lid_overhang
    outer = circle_with_outward_tabs(
        lid_radius,
        params.top_lock_count,
        max(params.thickness * 1.2, params.top_lock_width - params.kerf),
        params.top_lock_depth,
        params.circle_segments,
        angle_offset=math.pi / params.top_lock_count,
    )
    inner_radius = max(params.thickness * 2, lid_radius - params.thickness * 3)
    return Panel("Круг крышки с зубцами", (outer, circle(inner_radius, params.circle_segments)))


def make_panels(params: RoundBoxParams) -> list[Panel]:
    params.validate()
    bottom = bottom_panel(params)
    lid = lid_panel(params)
    wall = wall_panel(params)

    gap = params.spacing
    _, wall_h = panel_size(wall)
    bottom_w, _ = panel_size(bottom)
    row_y = wall_h + gap

    return [
        place_panel(wall, (0, 0)),
        place_panel(bottom, (0, row_y)),
        place_panel(lid, (bottom_w + gap, row_y)),
    ]


def dxf_pair(code: int, value: object) -> str:
    return f"{code}\n{value}\n"


def write_dxf(path: Path, panels: list[Panel]) -> None:
    lines: list[str] = [
        dxf_pair(0, "SECTION"),
        dxf_pair(2, "HEADER"),
        dxf_pair(9, "$INSUNITS"),
        dxf_pair(70, 4),
        dxf_pair(0, "ENDSEC"),
        dxf_pair(0, "SECTION"),
        dxf_pair(2, "TABLES"),
        dxf_pair(0, "TABLE"),
        dxf_pair(2, "LAYER"),
        dxf_pair(70, 3),
        dxf_pair(0, "LAYER"),
        dxf_pair(2, "CUT"),
        dxf_pair(70, 0),
        dxf_pair(62, 1),
        dxf_pair(6, "CONTINUOUS"),
        dxf_pair(0, "LAYER"),
        dxf_pair(2, "HINGE"),
        dxf_pair(70, 0),
        dxf_pair(62, 3),
        dxf_pair(6, "CONTINUOUS"),
        dxf_pair(0, "LAYER"),
        dxf_pair(2, "LABEL"),
        dxf_pair(70, 0),
        dxf_pair(62, 7),
        dxf_pair(6, "CONTINUOUS"),
        dxf_pair(0, "ENDTAB"),
        dxf_pair(0, "ENDSEC"),
        dxf_pair(0, "SECTION"),
        dxf_pair(2, "ENTITIES"),
    ]

    for panel in panels:
        for outline in panel.outlines:
            for start, end in zip(outline, outline[1:]):
                lines.extend(
                    [
                        dxf_pair(0, "LINE"),
                        dxf_pair(8, "CUT"),
                        dxf_pair(10, f"{start[0]:.4f}"),
                        dxf_pair(20, f"{start[1]:.4f}"),
                        dxf_pair(30, "0.0"),
                        dxf_pair(11, f"{end[0]:.4f}"),
                        dxf_pair(21, f"{end[1]:.4f}"),
                        dxf_pair(31, "0.0"),
                    ]
                )
        for start, end in panel.cuts:
            lines.extend(
                [
                    dxf_pair(0, "LINE"),
                    dxf_pair(8, "HINGE"),
                    dxf_pair(10, f"{start[0]:.4f}"),
                    dxf_pair(20, f"{start[1]:.4f}"),
                    dxf_pair(30, "0.0"),
                    dxf_pair(11, f"{end[0]:.4f}"),
                    dxf_pair(21, f"{end[1]:.4f}"),
                    dxf_pair(31, "0.0"),
                ]
            )
        cx, cy = panel.center
        lines.extend(
            [
                dxf_pair(0, "TEXT"),
                dxf_pair(8, "LABEL"),
                dxf_pair(10, f"{cx:.4f}"),
                dxf_pair(20, f"{cy:.4f}"),
                dxf_pair(30, "0.0"),
                dxf_pair(40, "4.0"),
                dxf_pair(1, panel.name),
                dxf_pair(50, "0.0"),
                dxf_pair(72, "1"),
                dxf_pair(11, f"{cx:.4f}"),
                dxf_pair(21, f"{cy:.4f}"),
                dxf_pair(31, "0.0"),
            ]
        )

    lines.extend([dxf_pair(0, "ENDSEC"), dxf_pair(0, "EOF")])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")


def write_svg(path: Path, panels: list[Panel]) -> None:
    points = [point for panel in panels for outline in panel.outlines for point in outline]
    for panel in panels:
        for start, end in panel.cuts:
            points.extend([start, end])

    min_x = min(x for x, _ in points)
    max_x = max(x for x, _ in points)
    min_y = min(y for _, y in points)
    max_y = max(y for _, y in points)
    margin = 8.0
    width = max_x - min_x + margin * 2
    height = max_y - min_y + margin * 2

    def svg_point(point: Point) -> Point:
        x, y = point
        return (x - min_x + margin, max_y - y + margin)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" viewBox="0 0 {width:.3f} {height:.3f}">\n',
        "  <style>\n",
        "    .cut { fill: none; stroke: #1f5aa6; stroke-width: 0.18; }\n",
        "    .hinge { stroke: #c26a00; stroke-width: 0.14; stroke-linecap: round; }\n",
        "    .label { fill: #555; font-family: Arial, sans-serif; font-size: 4px; text-anchor: middle; dominant-baseline: middle; }\n",
        "  </style>\n",
    ]

    for panel in panels:
        for outline in panel.outlines:
            coords = " ".join(f"{x:.3f},{y:.3f}" for x, y in (svg_point(point) for point in outline))
            lines.append(f'  <polyline class="cut" points="{coords}" />\n')
        for start, end in panel.cuts:
            x1, y1 = svg_point(start)
            x2, y2 = svg_point(end)
            lines.append(f'  <line class="hinge" x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" />\n')
        cx, cy = svg_point(panel.center)
        lines.append(f'  <text class="label" x="{cx:.3f}" y="{cy:.3f}">{escape(panel.name)}</text>\n')

    lines.append("</svg>\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")


def write_export(path: Path, panels: list[Panel]) -> None:
    if path.suffix.lower() == ".svg":
        write_svg(path, panels)
        return
    write_dxf(path, panels)


class RoundBoxApp:
    def __init__(self, root: Tk) -> None:
        self.root = root
        self.root.title("Круглая коробка для лазерной резки")
        self.root.minsize(980, 720)
        self.colors = {
            "bg": "#111827",
            "panel": "#1f2937",
            "panel_alt": "#0f172a",
            "field": "#111827",
            "border": "#374151",
            "text": "#e5e7eb",
            "muted": "#9ca3af",
            "accent": "#60a5fa",
            "accent_hover": "#93c5fd",
            "hinge": "#f59e0b",
            "error": "#fca5a5",
        }
        self.configure_theme()

        self.diameter = DoubleVar(value=90.0)
        self.height = DoubleVar(value=55.0)
        self.thickness = DoubleVar(value=3.0)
        self.kerf = DoubleVar(value=0.10)
        self.slot_pitch = DoubleVar(value=3.0)
        self.slot_margin = DoubleVar(value=6.0)
        self.bottom_tab_count = DoubleVar(value=24.0)
        self.bottom_tab_width = DoubleVar(value=8.0)
        self.bottom_tab_depth = DoubleVar(value=5.0)
        self.bottom_slot_inset = DoubleVar(value=7.0)
        self.seam_lock_count = DoubleVar(value=5.0)
        self.seam_lock_width = DoubleVar(value=5.5)
        self.seam_lock_depth = DoubleVar(value=5.0)
        self.top_lock_count = DoubleVar(value=12.0)
        self.top_lock_width = DoubleVar(value=7.0)
        self.top_lock_depth = DoubleVar(value=5.0)
        self.top_lock_offset = DoubleVar(value=5.0)
        self.seam_tab = DoubleVar(value=12.0)
        self.lid_overhang = DoubleVar(value=2.0)
        self.output = StringVar(value=str(Path.cwd() / "exports" / "round_box.dxf"))

        self.build_ui()
        self.refresh_preview()

    def configure_theme(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        colors = self.colors
        self.root.configure(bg=colors["bg"])
        style.configure(".", background=colors["bg"], foreground=colors["text"], fieldbackground=colors["field"])
        style.configure("TFrame", background=colors["bg"])
        style.configure("Panel.TFrame", background=colors["panel"])
        style.configure("TLabel", background=colors["panel"], foreground=colors["text"])
        style.configure("Title.TLabel", background=colors["panel"], foreground=colors["text"], font=("Segoe UI", 11, "bold"))
        style.configure("Status.TLabel", background=colors["panel"], foreground=colors["muted"])
        style.configure(
            "TEntry",
            fieldbackground=colors["field"],
            foreground=colors["text"],
            insertcolor=colors["text"],
            bordercolor=colors["border"],
            lightcolor=colors["border"],
            darkcolor=colors["border"],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=colors["field"],
            foreground=colors["text"],
            arrowsize=12,
            arrowcolor=colors["text"],
            bordercolor=colors["border"],
            lightcolor=colors["border"],
            darkcolor=colors["border"],
        )
        style.map(
            "TSpinbox",
            fieldbackground=[("readonly", colors["field"]), ("focus", colors["field"])],
            foreground=[("disabled", colors["muted"]), ("!disabled", colors["text"])],
            arrowcolor=[("pressed", colors["accent_hover"]), ("active", colors["accent_hover"]), ("!disabled", colors["text"])],
        )
        style.configure(
            "TButton",
            background=colors["border"],
            foreground=colors["text"],
            bordercolor=colors["border"],
            focusthickness=1,
            focuscolor=colors["accent"],
            padding=(10, 5),
        )
        style.map(
            "TButton",
            background=[("pressed", colors["accent"]), ("active", "#4b5563")],
            foreground=[("disabled", colors["muted"]), ("!disabled", colors["text"])],
        )

    def build_ui(self) -> None:
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)

        controls = ttk.Frame(self.root, padding=14, style="Panel.TFrame")
        controls.grid(row=0, column=0, sticky="ns")
        controls.columnconfigure(1, weight=1)

        ttk.Label(controls, text="Круглая коробка", style="Title.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10)
        )
        fields = [
            ("Диаметр, мм", self.diameter),
            ("Высота, мм", self.height),
            ("Толщина, мм", self.thickness),
            ("Прожиг, мм", self.kerf),
            ("Шаг прорезей, мм", self.slot_pitch),
            ("Отступ прорезей, мм", self.slot_margin),
            ("Зубцов дна, шт", self.bottom_tab_count),
            ("Ширина зубца, мм", self.bottom_tab_width),
            ("Глубина зубца, мм", self.bottom_tab_depth),
            ("Отступ пазов дна, мм", self.bottom_slot_inset),
            ("Замков шва, шт", self.seam_lock_count),
            ("Ширина замка, мм", self.seam_lock_width),
            ("Глубина замка, мм", self.seam_lock_depth),
            ("Верхних замков, шт", self.top_lock_count),
            ("Ширина верхнего замка, мм", self.top_lock_width),
            ("Глубина верхнего замка, мм", self.top_lock_depth),
            ("Отступ пазов сверху, мм", self.top_lock_offset),
            ("Клапан склейки, мм", self.seam_tab),
            ("Свес крышки, мм", self.lid_overhang),
        ]
        for row, (label, var) in enumerate(fields, start=1):
            ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w", pady=5)
            spin = ttk.Spinbox(controls, from_=0, to=1000, increment=0.5, textvariable=var, width=10, command=self.refresh_preview)
            spin.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=5)
            spin.bind("<KeyRelease>", lambda _event: self.refresh_preview())

        file_row = len(fields) + 2
        ttk.Label(controls, text="Файл экспорта").grid(row=file_row, column=0, sticky="w", pady=(18, 5))
        ttk.Entry(controls, textvariable=self.output, width=34).grid(row=file_row + 1, column=0, columnspan=2, sticky="ew")
        ttk.Button(controls, text="...", width=3, command=self.pick_output).grid(row=file_row + 1, column=2, padx=(8, 0))
        ttk.Button(controls, text="Сохранить", command=self.export).grid(row=file_row + 2, column=0, columnspan=3, sticky="ew", pady=(16, 0))

        self.status = StringVar(value="")
        ttk.Label(controls, textvariable=self.status, wraplength=290, style="Status.TLabel").grid(
            row=file_row + 3, column=0, columnspan=3, sticky="ew", pady=(12, 0)
        )

        preview_frame = ttk.Frame(self.root, padding=(0, 14, 14, 14))
        preview_frame.grid(row=0, column=1, sticky="nsew")
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(0, weight=1)
        self.canvas = Canvas(
            preview_frame,
            bg=self.colors["panel_alt"],
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            highlightcolor=self.colors["accent"],
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _event: self.refresh_preview())

    def params(self) -> RoundBoxParams:
        return RoundBoxParams(
            diameter=float(self.diameter.get()),
            height=float(self.height.get()),
            thickness=float(self.thickness.get()),
            kerf=float(self.kerf.get()),
            slot_pitch=float(self.slot_pitch.get()),
            slot_margin=float(self.slot_margin.get()),
            bottom_tab_count=int(round(float(self.bottom_tab_count.get()))),
            bottom_tab_width=float(self.bottom_tab_width.get()),
            bottom_tab_depth=float(self.bottom_tab_depth.get()),
            bottom_slot_inset=float(self.bottom_slot_inset.get()),
            seam_lock_count=int(round(float(self.seam_lock_count.get()))),
            seam_lock_width=float(self.seam_lock_width.get()),
            seam_lock_depth=float(self.seam_lock_depth.get()),
            top_lock_count=int(round(float(self.top_lock_count.get()))),
            top_lock_width=float(self.top_lock_width.get()),
            top_lock_depth=float(self.top_lock_depth.get()),
            top_lock_offset=float(self.top_lock_offset.get()),
            seam_tab=float(self.seam_tab.get()),
            lid_overhang=float(self.lid_overhang.get()),
        )

    def pick_output(self) -> None:
        filename = filedialog.asksaveasfilename(
            title="Куда сохранить файл",
            defaultextension=".dxf",
            filetypes=[("DXF файлы", "*.dxf"), ("SVG файлы", "*.svg"), ("Все файлы", "*.*")],
            initialfile=Path(self.output.get()).name,
        )
        if filename:
            self.output.set(filename)

    def refresh_preview(self) -> None:
        try:
            params = self.params()
            panels = make_panels(params)
        except Exception as exc:
            self.status.set(str(exc))
            return

        self.canvas.delete("all")
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        points = [point for panel in panels for outline in panel.outlines for point in outline]
        min_x = min(x for x, _ in points)
        max_x = max(x for x, _ in points)
        min_y = min(y for _, y in points)
        max_y = max(y for _, y in points)
        scale = min((width - 40) / (max_x - min_x), (height - 40) / (max_y - min_y))
        scale = max(scale, 0.1)

        def to_screen(point: Point) -> Point:
            x, y = point
            return (20 + (x - min_x) * scale, height - 20 - (y - min_y) * scale)

        for panel in panels:
            for outline in panel.outlines:
                coords: list[float] = []
                for point in outline:
                    sx, sy = to_screen(point)
                    coords.extend([sx, sy])
                self.canvas.create_line(*coords, fill=self.colors["accent"], width=1.5)
            for start, end in panel.cuts:
                sx1, sy1 = to_screen(start)
                sx2, sy2 = to_screen(end)
                self.canvas.create_line(sx1, sy1, sx2, sy2, fill=self.colors["hinge"], width=1)
            cx, cy = to_screen(panel.center)
            self.canvas.create_text(cx, cy, text=panel.name, fill=self.colors["muted"], font=("Segoe UI", 9))

        self.status.set("Готово: стенка с пазами, дно с пазами и круг крышки с зубцами.")

    def export(self) -> None:
        try:
            params = self.params()
            path = Path(self.output.get())
            write_export(path, make_panels(params))
        except Exception as exc:
            messagebox.showerror("Ошибка экспорта", str(exc))
            return
        self.status.set(f"Файл сохранен: {path}")
        messagebox.showinfo("Экспорт", f"Файл сохранен:\n{path}")


def main() -> None:
    root = Tk()
    RoundBoxApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
