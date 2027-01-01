"""Layered glass surfaces drawn with plain Tk. No vault state lives here.

Tk has no blur or window translucency per widget, so depth comes from layers: a
backdrop with two soft glows, cards with a lit upper edge, and darker insets for
fields. Text always sits on one opaque color, which keeps its contrast measurable.
"""

import ctypes
import math
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import TYPE_CHECKING, Callable, Iterable

if TYPE_CHECKING:
    from .styles import StyleManager

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "desktop"


def enable_dpi_awareness() -> None:
    """Ask Windows for real pixels before Tk starts, so text is sharp at 125 % and up."""
    if sys.platform == "win32":
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass  # Older Windows versions stretch the window instead.


# ============================================================================
# COLOR AND SHAPE HELPERS
# ============================================================================

def mix(first: str, second: str, amount: float) -> str:
    """Blend two #rrggbb colors. An amount of 0 returns the first one."""
    amount = min(1.0, max(0.0, amount))
    pairs = zip(bytes.fromhex(first[1:]), bytes.fromhex(second[1:]))
    return "#%02x%02x%02x" % tuple(round(a + (b - a) * amount) for a, b in pairs)


def backdrop_color(colors: dict[str, str], x: float, y: float, width: float, height: float) -> str:
    """Color of the window backdrop at one point, shared with the card corners."""
    span = math.hypot(width, height) or 1
    near = max(0.0, 1 - math.hypot(x - width * .12, y) / (span * .52)) ** 1.6
    far = max(0.0, 1 - math.hypot(x - width * .95, y - height) / (span * .42)) ** 1.6
    return (mix(colors["bg"], colors["glow_a"], near) if near >= far
            else mix(colors["bg"], colors["glow_b"], far))


def _put(image: tk.PhotoImage, rows: Iterable[Iterable[str]]) -> tk.PhotoImage:
    image.put(" ".join("{" + " ".join(row) + "}" for row in rows))
    return image


def rounded_box(master: tk.Misc, radius: int, fill: str, edge: str, back: str,
                line: float = 1.0) -> tk.PhotoImage:
    """Antialiased rounded rectangle that ttk stretches to the size of a control."""
    size = 2 * radius + 8

    def shade(x: int, y: int) -> str:
        dx, dy = max(0.0, radius - x - .5), max(0.0, radius - y - .5)
        depth = radius - math.hypot(dx, dy) if dx and dy else min(x, y) + .5
        return mix(mix(back, edge, depth + .5), fill, depth - line + .5)

    corner = [[shade(x, y) for x in range(radius + 1)] for y in range(radius + 1)]
    rows = [row + [row[-1]] * (size - 2 * len(row)) + row[::-1] for row in corner]
    rows = rows + [rows[-1]] * (size - 2 * len(rows)) + rows[::-1]
    return _put(tk.PhotoImage(master=master, width=size, height=size), rows)


def drawing(master: tk.Misc, size: int, back: str,
            layers: Iterable[tuple[Callable[[float, float], float], str]]) -> tk.PhotoImage:
    """Draw small icons from distance functions, in units of the icon size."""
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            color = back
            for distance, ink in layers:
                color = mix(color, ink, .5 - distance((x + .5) / size, (y + .5) / size) * size)
            row.append(color)
        rows.append(row)
    return _put(tk.PhotoImage(master=master, width=size, height=size), rows)


def stroke(points: tuple[tuple[float, float], ...], width: float) -> Callable[[float, float], float]:
    """Distance to a line through several points, for check marks and arrows."""
    def distance(x: float, y: float) -> float:
        best = 9.0
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            vx, vy = bx - ax, by - ay
            t = min(1, max(0, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy)))
            best = min(best, math.hypot(x - ax - t * vx, y - ay - t * vy))
        return best - width / 2
    return distance


def box(inset: float, radius: float) -> Callable[[float, float], float]:
    """Distance to a centered rounded square."""
    def distance(x: float, y: float) -> float:
        dx, dy = abs(x - .5) - (.5 - inset - radius), abs(y - .5) - (.5 - inset - radius)
        return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - radius
    return distance


def art(master: tk.Misc, name: str, scale: float) -> tk.PhotoImage | None:
    """Load the sharpest available size of a decorative image."""
    for suffix, minimum in (("@2x", 1.75), ("@1.5x", 1.2), ("", 0)):
        path = ASSETS / f"{name}{suffix}.png"
        if scale >= minimum and path.is_file():
            return tk.PhotoImage(master=master, file=str(path))
    return None


# ============================================================================
# CRAFTED VECTOR VAULT DIAL
# ============================================================================

def draw_vault_dial(
    canvas: tk.Canvas,
    cx: float,
    cy: float,
    radius: float,
    styles: "StyleManager",
    mode: str = "unlock",
    show_caption: bool = True,
) -> None:
    """Draw a precision calibrated vault dial using crisp Tk vector primitives.

    Adapts to dark, light and high-contrast themes and clearly distinguishes
    locked, setup (init) and unlocked states without relying on bitmaps.
    """
    colors, px = styles.get_colors(), styles.px
    creating = mode == "init"
    unlocked = mode == "unlocked"
    locked = not unlocked
    primary = colors["accent"] if (creating or unlocked) else colors.get("brass", colors["warning"])

    if styles.flat:
        canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                           outline=primary, width=max(2, px(2.5)), fill=colors["bg"])
        inner = radius * 0.68
        canvas.create_oval(cx - inner, cy - inner, cx + inner, cy + inner,
                           outline=colors["fg"], width=max(1, px(1.5)))
        for idx in range(12):
            ang = math.radians(idx * 30 - 90)
            r0 = radius * (0.76 if idx % 3 == 0 else 0.83)
            r1 = radius * 0.94
            canvas.create_line(
                cx + r0 * math.cos(ang), cy + r0 * math.sin(ang),
                cx + r1 * math.cos(ang), cy + r1 * math.sin(ang),
                fill=primary if idx % 3 == 0 else colors["fg"],
                width=max(1, px(2 if idx % 3 == 0 else 1)),
            )
        _draw_dial_core(canvas, cx, cy, radius * 0.34, colors, primary, mode, flat=True)
        if show_caption and radius >= px(64):
            tag = "NEW VAULT" if creating else ("UNLOCKED" if unlocked else "LOCKED")
            canvas.create_text(cx, cy + radius + px(22), text=tag, fill=primary,
                               font=styles.get_font("button"))
        return

    # Subtle radial aura behind the machined dial housing
    aura_color = colors["glow_a"] if (creating or unlocked) else mix(colors["glow_a"], primary, 0.25)
    for step in range(8, 0, -1):
        ar = radius * (1.02 + step * 0.055)
        canvas.create_oval(cx - ar, cy - ar, cx + ar, cy + ar, outline="",
                           fill=mix(colors["bg"], aura_color, (1 - step / 9) * 0.55))

    # Outer architectural caliper guide ring
    caliper = radius * 1.12
    canvas.create_oval(cx - caliper, cy - caliper, cx + caliper, cy + caliper,
                       outline=mix(colors["bg"], colors["hairline"], 0.65), width=1, dash=(3, 4))

    # Outer machined housing + subtle directional highlight
    canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                       fill=mix(colors["inset"], colors["surface"], 0.55),
                       outline=colors["edge"], width=max(1, px(1.5)))
    canvas.create_arc(cx - radius, cy - radius, cx + radius, cy + radius,
                      start=35, extent=155, style=tk.ARC, outline=colors["edge_hi"],
                      width=max(1, px(1.5)))

    # 60 calibrated horological ticks around the dial perimeter
    for idx in range(60):
        ang = math.radians(idx * 6 - 90)
        major = idx % 5 == 0
        cardinal = idx % 15 == 0
        r_outer = radius * 0.92
        r_inner = radius * (0.76 if cardinal else (0.81 if major else 0.86))
        tick_color = primary if cardinal else (colors["fg_secondary"] if major else colors["edge"])
        canvas.create_line(
            cx + r_inner * math.cos(ang), cy + r_inner * math.sin(ang),
            cx + r_outer * math.cos(ang), cy + r_outer * math.sin(ang),
            fill=tick_color, width=max(1, px(2.0 if cardinal else (1.3 if major else 1.0))),
        )

    # 12 o'clock zero-index pointer chevron
    tip_y = cy - radius * 0.97
    ch = max(4, px(6))
    canvas.create_polygon(
        cx, tip_y + ch * 1.2, cx - ch, tip_y - ch * 0.5, cx + ch, tip_y - ch * 0.5,
        fill=primary, outline="",
    )

    # Recessed combination ring track + state arc
    track_r = radius * 0.69
    canvas.create_oval(cx - track_r, cy - track_r, cx + track_r, cy + track_r,
                       fill=colors["bg_input"], outline=colors["hairline"], width=max(1, px(1.2)))
    arc_r = radius * 0.63
    arc_w = max(2, px(3.2))
    canvas.create_oval(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                       outline=colors["quiet"], width=arc_w)
    if unlocked:
        canvas.create_arc(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                          start=90, extent=-290, style=tk.ARC, outline=primary, width=arc_w)
    elif creating:
        canvas.create_arc(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                          start=90, extent=-220, style=tk.ARC, outline=primary, width=arc_w)
        canvas.create_arc(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                          start=145, extent=65, style=tk.ARC,
                          outline=colors.get("brass", colors["warning"]), width=max(1, px(2)))
    else:
        # Locked: paired brass security arcs flanking the top detent
        canvas.create_arc(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                          start=115, extent=130, style=tk.ARC, outline=primary, width=arc_w)
        canvas.create_arc(cx - arc_r, cy - arc_r, cx + arc_r, cy + arc_r,
                          start=-65, extent=130, style=tk.ARC, outline=colors["accent"], width=max(1, px(2)))

    # Sculpted central vault core chamber
    core_r = radius * 0.45
    canvas.create_oval(cx - core_r, cy - core_r, cx + core_r, cy + core_r,
                       fill=mix(colors["surface"], colors["sheen"], 0.35),
                       outline=mix(colors["edge"], primary, 0.45), width=max(1, px(1.5)))
    inner_bevel = core_r * 0.86
    canvas.create_arc(cx - inner_bevel, cy - inner_bevel, cx + inner_bevel, cy + inner_bevel,
                      start=30, extent=150, style=tk.ARC, outline=colors["edge_hi"], width=1)
    _draw_dial_core(canvas, cx, cy, core_r * 0.72, colors, primary, mode, flat=False)

    # Detent index pip at 4 o'clock on the combination ring
    pip_ang = math.radians(32)
    pip_x, pip_y = cx + arc_r * math.cos(pip_ang), cy + arc_r * math.sin(pip_ang)
    pr = max(2.5, px(3.5))
    canvas.create_oval(pip_x - pr, pip_y - pr, pip_x + pr, pip_y + pr,
                       fill=colors["accent"] if locked else primary, outline=colors["bg_input"], width=1)

    if show_caption and radius >= px(64):
        pill_y = cy + radius + px(28)
        badge_text = "NEW LOCAL VAULT" if creating else ("VAULT UNLOCKED" if unlocked else "LOCKED  ·  LOCAL")
        pill_w = px(78)
        pill_h = px(13)
        canvas.create_rectangle(cx - pill_w, pill_y - pill_h, cx + pill_w, pill_y + pill_h,
                                fill=mix(colors["surface"], primary, 0.14),
                                outline=mix(colors["edge"], primary, 0.50), width=1)
        canvas.create_text(cx, pill_y, text=badge_text, fill=primary,
                           font=("Segoe UI Semibold", 8))
        canvas.create_text(cx, pill_y + px(23), text="OFFLINE  ·  NO CLOUD",
                           fill=colors["fg_secondary"], font=("Consolas", 8))


def _draw_dial_core(
    canvas: tk.Canvas,
    cx: float,
    cy: float,
    r: float,
    colors: dict[str, str],
    primary: str,
    mode: str,
    flat: bool,
) -> None:
    """Draw the geometric lock / key core inside the center of the dial."""
    if mode == "unlocked":
        # Open shackle + precision jade core
        sh_r = r * 0.36
        canvas.create_arc(cx - sh_r, cy - r * 0.85, cx + sh_r, cy - r * 0.12,
                          start=25, extent=155, style=tk.ARC, outline=primary, width=max(2, round(r * 0.16)))
        bw, bh = r * 0.56, r * 0.44
        canvas.create_rectangle(cx - bw, cy - r * 0.10, cx + bw, cy + bh * 1.45,
                                fill=primary, outline=colors["fg"] if flat else "", width=1)
        kr = max(2.0, r * 0.14)
        canvas.create_oval(cx - kr, cy + r * 0.12, cx + kr, cy + r * 0.12 + 2 * kr,
                           fill=colors["bg_input"], outline="")
    elif mode == "init":
        # Keyhole with precision ward ring for new vault creation
        ring_r = r * 0.42
        canvas.create_oval(cx - ring_r, cy - ring_r - r * 0.14, cx + ring_r, cy + ring_r - r * 0.14,
                           fill=primary, outline="")
        canvas.create_polygon(
            cx - r * 0.24, cy + r * 0.08,
            cx + r * 0.24, cy + r * 0.08,
            cx + r * 0.34, cy + r * 0.68,
            cx - r * 0.34, cy + r * 0.68,
            fill=primary, outline="",
        )
        inner = r * 0.16
        canvas.create_oval(cx - inner, cy - inner - r * 0.14, cx + inner, cy + inner - r * 0.14,
                           fill=colors["bg_input"], outline="")
    else:
        # Locked sculpted brass keyhole silhouette
        head_r = r * 0.38
        canvas.create_oval(cx - head_r, cy - head_r - r * 0.16, cx + head_r, cy + head_r - r * 0.16,
                           fill=primary, outline="")
        canvas.create_polygon(
            cx - r * 0.22, cy + r * 0.06,
            cx + r * 0.22, cy + r * 0.06,
            cx + r * 0.35, cy + r * 0.72,
            cx - r * 0.35, cy + r * 0.72,
            fill=primary, outline="",
        )


# ============================================================================
# SURFACES
# ============================================================================

class Backdrop(tk.Canvas):
    """The lowest layer of a window: atmospheric jade/ink glows and optional dial."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager", dial_width: int = 0,
                 dial_mode: str = "unlock") -> None:
        super().__init__(parent, highlightthickness=0, bd=0, takefocus=False)
        self.styles, self.dial_width, self.dial_mode = styles, dial_width, dial_mode
        self.place(x=0, y=0, relwidth=1, relheight=1)
        # Canvas.lower() acts on canvas items, so address the window itself.
        self.tk.call("lower", self._w)
        self.bind("<Configure>", self.redraw)
        self.bind("<<ThemeChanged>>", self.redraw)

    def redraw(self, event: tk.Event | None = None) -> None:
        """Paint layered glows and the vector dial when requested."""
        width, height, colors = self.winfo_width(), self.winfo_height(), self.styles.get_colors()
        self.delete("all")
        self.configure(bg=colors["bg"])
        if self.styles.flat:
            self._draw_dial(colors, height)
            return
        span = math.hypot(width, height)
        for x, y, reach, glow in ((width * .12, 0, .52, "glow_a"),
                                  (width * .95, height, .42, "glow_b")):
            for step in range(46):
                radius = span * reach * (1 - step / 46)
                self.create_oval(x - radius, y - radius, x + radius, y + radius, outline="",
                                 fill=mix(colors["bg"], colors[glow], (step / 46) ** 1.6))
        self._draw_dial(colors, height)

    def _draw_dial(self, colors: dict[str, str], height: int) -> None:
        if not self.dial_width or height < 40:
            return
        x = self.dial_width * 0.52
        y = height * 0.46
        radius = min(self.dial_width * 0.34, height * 0.30)
        draw_vault_dial(self, x, y, radius, self.styles, mode=self.dial_mode, show_caption=True)


class GlassCard(tk.Canvas):
    """A beveled translucent-style glass panel. Put widgets inside its opaque ``body``."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager", pad: int = 16, behind: str = "",
                 accent_top: str = "") -> None:
        """Set ``behind`` to a color name if the card is not on the window backdrop."""
        super().__init__(parent, highlightthickness=0, bd=0, takefocus=False)
        self.styles, self.pad, self.behind = styles, styles.px(pad), behind
        self.accent_top = accent_top
        self.body = ttk.Frame(self)
        self.body.pack(fill=tk.BOTH, expand=True, padx=self.pad, pady=self.pad)
        self._corners: list[tk.PhotoImage] = []
        self.bind("<Configure>", self.redraw)
        self.bind("<<ThemeChanged>>", self.redraw)

    def redraw(self, event: tk.Event | None = None) -> None:
        """Repaint the layered glass perimeter: sheen, inner bevel, border and corners."""
        width, height, colors = self.winfo_width(), self.winfo_height(), self.styles.get_colors()
        self.delete("all")
        self.configure(bg=colors["surface"])
        if width < 4 or height < 4:
            return
        radius = min(self.styles.px(14), width // 2, height // 2)

        if self.styles.flat:
            bw = max(2, self.styles.px(2))
            self.create_rectangle(bw // 2, bw // 2, width - bw // 2 - 1, height - bw // 2 - 1,
                                  outline=colors["edge"], width=bw, fill=colors["surface"])
            return

        sheen_band = max(self.pad, self.styles.px(22))

        def fill(row: float) -> str:
            return mix(colors["surface"], colors["sheen"], (1 - min(1, row / sheen_band)) ** 2.1)

        def edge(column: float, row: float) -> str:
            # Directional light from upper-left mirrors the top-left jade glow.
            light = (1 - row / height) ** 1.9 * (1 - .72 * abs(column / width - .22))
            return mix(colors["edge"], colors["edge_hi"], light)

        for row in range(1, min(sheen_band, height - 1)):
            self.create_line(1, row, width - 1, row, fill=fill(row))

        # Subtle inner glass chamfer hairline (1 px inside the outer border)
        hair = mix(colors["surface"], colors.get("hairline", colors["edge"]), 0.55)
        self.create_line(radius, 2, width - radius, 2, fill=mix(hair, colors["edge_hi"], 0.25))
        self.create_line(2, radius, 2, height - radius, fill=hair)
        self.create_line(width - 2, radius, width - 2, height - radius, fill=mix(colors["surface"], colors["bg"], 0.35))
        self.create_line(radius, height - 2, width - radius, height - 2, fill=mix(colors["surface"], colors["bg"], 0.45))

        pieces = 32
        for i in range(pieces):
            x1, x2 = width * i / pieces, width * (i + 1) / pieces + 1
            y1, y2 = height * i / pieces, height * (i + 1) / pieces + 1
            self.create_line(x1, 0, x2, 0, fill=edge(x1, 0))
            self.create_line(x1, height - 1, x2, height - 1, fill=edge(x1, height))
            self.create_line(0, y1, 0, y2, fill=edge(0, y1))
            self.create_line(width - 1, y1, width - 1, y2, fill=edge(width, y1))

        # Optional subtle luminous top accent bar for hero / locked / header cards
        if self.accent_top and self.accent_top in colors and width > radius * 3:
            bar_color = colors[self.accent_top]
            inset_x = max(radius + self.styles.px(8), int(width * 0.06))
            self.create_line(inset_x, 1, width - inset_x, 1, fill=mix(colors["edge_hi"], bar_color, 0.72), width=2)

        top = self.winfo_toplevel()
        left, above = self.winfo_rootx() - top.winfo_rootx(), self.winfo_rooty() - top.winfo_rooty()
        self._corners = []
        for right in (False, True):
            for bottom in (False, True):
                x0, y0 = (width - radius) * right, (height - radius) * bottom
                back = colors[self.behind] if self.behind else backdrop_color(
                    colors, left + width * right, above + height * bottom,
                    top.winfo_width(), top.winfo_height())
                rows = []
                for y in range(radius):
                    row = []
                    for x in range(radius):
                        dx = x + .5 if right else radius - x - .5
                        dy = y + .5 if bottom else radius - y - .5
                        depth = radius - math.hypot(dx, dy)
                        row.append(mix(mix(back, edge(x0 + x, y0 + y), depth + .5),
                                       fill(y0 + y), depth - .5))
                    rows.append(row)
                image = tk.PhotoImage(master=self, width=radius, height=radius)
                self._corners.append(_put(image, rows))
                self.create_image(x0, y0, image=image, anchor=tk.NW)


# ============================================================================
# WINDOWS
# ============================================================================

def dress_window(window: tk.Tk | tk.Toplevel, styles: "StyleManager") -> None:
    """Match the native title bar to the theme where Windows supports it."""
    if sys.platform != "win32":
        return
    try:
        dwm = ctypes.WinDLL("dwmapi")
        user = ctypes.WinDLL("user32")
        user.GetParent.restype = ctypes.c_void_p
        user.GetParent.argtypes = (ctypes.c_void_p,)
        handle = ctypes.c_void_p(user.GetParent(window.winfo_id()))
        red, green, blue = bytes.fromhex(styles.get_colors()["bg"][1:])
        for attribute, value in ((20, int(styles.current_theme != "light")),
                                 (35, red | green << 8 | blue << 16)):
            dwm.DwmSetWindowAttribute(handle, attribute, ctypes.byref(ctypes.c_int(value)), 4)
    except (OSError, AttributeError, tk.TclError):
        pass


class GlassDialog(tk.Toplevel):
    """Shared behavior of every dialog: backdrop, card, Escape, focus and placement."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager", title: str,
                 heading: str = "", hint: str = "", dial_width: int = 0,
                 dial_mode: str = "unlock", accent_top: str = "") -> None:
        super().__init__(parent)
        self.withdraw()
        self.style_mgr = self.styles = styles
        self.title(f"PassKey | {title}")
        self.configure(bg=styles.get_colors()["bg"])
        self.backdrop = Backdrop(self, styles, dial_width, dial_mode=dial_mode)
        self.card = GlassCard(self, styles, pad=22, accent_top=accent_top)
        margin = styles.px(16)
        self.card.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True,
                       padx=(dial_width or margin, margin), pady=margin)
        self.body = self.card.body
        if heading:
            ttk.Label(self.body, text=heading, style="Title.TLabel").pack(anchor=tk.W)
        if hint:
            ttk.Label(self.body, text=hint, style="Hint.TLabel", justify=tk.LEFT,
                      wraplength=styles.px(420)).pack(anchor=tk.W, pady=(styles.px(3), 0))
        self._notice: ttk.Label | None = None
        self.bind("<Escape>", lambda event: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self) -> None:
        """Dismiss the dialog. Subclasses set their result first."""
        self.destroy()

    def notify(self, message: str, tone: str = "accent", timer: Callable[[], float] | None = None) -> None:
        """Show feedback inside the dialog instead of stacking another window."""
        if self._notice is None:
            self._notice = ttk.Label(self.body, style="Field.TLabel", justify=tk.LEFT,
                                     wraplength=self.styles.px(420))
            self._notice.pack(side=tk.BOTTOM, anchor=tk.W, pady=(self.styles.px(10), 0))
        self._notice.configure(text=message, foreground=self.styles.get_colors()[tone])

    def present(self, focus: tk.Misc | None = None, width: int = 0, height: int = 0) -> None:
        """Show the finished dialog centered on its parent and inside the screen."""
        self.update_idletasks()
        margin = self.styles.px(60)
        wide = min(max(self.winfo_reqwidth(), width), self.winfo_screenwidth() - margin)
        tall = min(max(self.winfo_reqheight(), height), self.winfo_screenheight() - margin)
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - wide) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - tall) // 2
        if 0 <= parent.winfo_rootx() < self.winfo_screenwidth():
            x = min(max(x, margin // 2), self.winfo_screenwidth() - wide - margin // 2)
            y = min(max(y, margin // 4), self.winfo_screenheight() - tall - margin // 2)
        self.geometry(f"{wide}x{tall}+{x}+{y}")
        if parent.winfo_viewable():
            self.transient(parent)
        self.bind("<Map>", lambda event: dress_window(self, self.styles))
        self.deiconify()
        try:
            self.grab_set()
        except tk.TclError:
            pass  # A window that is not on screen yet cannot hold the grab.
        (focus or self).focus_set()
