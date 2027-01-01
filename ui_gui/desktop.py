"""ttk styles for the desktop vault and the crafted vector dial in its header."""

import math
import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from .glass import box, drawing, mix, rounded_box, stroke

if TYPE_CHECKING:
    from .styles import StyleManager


class VaultDial(tk.Canvas):
    """Crafted vector vault dial that communicates unlocked, locked and read-only states."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager", size: int = 56,
                 locked: bool = False, readonly: bool = False) -> None:
        self.styles = styles
        self._locked = locked
        self._readonly = readonly
        px_size = styles.px(size)
        super().__init__(parent, width=px_size, height=px_size, highlightthickness=0, bd=0,
                         takefocus=False)
        self.bind("<Configure>", self.redraw)
        self.bind("<<ThemeChanged>>", self.redraw)

    def set_state(self, locked: bool = False, readonly: bool = False) -> None:
        """Update the lock visual hierarchy and repaint."""
        if locked != self._locked or readonly != self._readonly:
            self._locked = locked
            self._readonly = readonly
            self.redraw()

    def redraw(self, event: tk.Event | None = None) -> None:
        """Repaint the calibrated vector dial on resize or theme change."""
        colors = self.styles.get_colors()
        width = max(24, self.winfo_width() or self.winfo_reqwidth())
        center = width / 2
        radius = center * 0.88
        self.configure(bg=colors["surface"])
        self.delete("all")

        brass = colors.get("brass", colors["warning"])
        tone = brass if self._locked else (colors["border"] if self._readonly else colors["accent"])

        if self.styles.flat:
            self.create_oval(center - radius, center - radius, center + radius, center + radius,
                             outline=tone, width=2, fill=colors["bg_input"])
            for idx in range(8):
                ang = math.radians(idx * 45 - 90)
                r0, r1 = radius * 0.72, radius * 0.94
                self.create_line(center + r0 * math.cos(ang), center + r0 * math.sin(ang),
                                 center + r1 * math.cos(ang), center + r1 * math.sin(ang),
                                 fill=tone if idx % 2 == 0 else colors["fg"], width=2)
            self._draw_lock_glyph(center, center, radius * 0.42, colors, tone)
            return

        # Outer machined bezel ring with upper-left specular rim
        self.create_oval(center - radius, center - radius, center + radius, center + radius,
                         fill=colors["bg_input"], outline=colors["edge"], width=1.5)
        self.create_arc(center - radius, center - radius, center + radius, center + radius,
                        start=35, extent=150, style=tk.ARC, outline=colors["edge_hi"], width=1.2)

        # 12 calibrated bezel ticks
        for idx in range(12):
            ang = math.radians(idx * 30 - 90)
            cardinal = idx % 3 == 0
            r0 = radius * (0.72 if cardinal else 0.79)
            r1 = radius * 0.90
            self.create_line(center + r0 * math.cos(ang), center + r0 * math.sin(ang),
                             center + r1 * math.cos(ang), center + r1 * math.sin(ang),
                             fill=tone if cardinal else colors["muted"],
                             width=1.8 if cardinal else 1.0)

        # Recessed active sweep arc
        arc_r = radius * 0.65
        arc_w = max(2, round(width * 0.055))
        self.create_oval(center - arc_r, center - arc_r, center + arc_r, center + arc_r,
                         outline=colors["quiet"], width=arc_w)
        extent = -150 if self._locked else (-220 if self._readonly else -285)
        self.create_arc(center - arc_r, center - arc_r, center + arc_r, center + arc_r,
                        start=90, extent=extent, style=tk.ARC, outline=tone, width=arc_w)

        # Inner core chamber
        core_r = radius * 0.48
        self.create_oval(center - core_r, center - core_r, center + core_r, center + core_r,
                         fill=mix(colors["surface"], tone, 0.14),
                         outline=mix(colors["edge"], tone, 0.45), width=1)
        self._draw_lock_glyph(center, center, core_r * 0.76, colors, tone)

        # 12 o'clock detent dot
        dot_r = max(1.8, width * 0.042)
        dot_y = center - radius * 0.90
        self.create_oval(center - dot_r, dot_y - dot_r, center + dot_r, dot_y + dot_r,
                         fill=tone, outline="")

    def _draw_lock_glyph(self, cx: float, cy: float, r: float, colors: dict[str, str], tone: str) -> None:
        bw, bh = r * 0.56, r * 0.42
        sh_r = r * 0.34
        sh_w = max(1.5, r * 0.22)
        # Tk arcs stop at the midpoint of their bounding box. Join both posts
        # to the body when locked and leave only the right side open otherwise.
        sh_y = cy - r * (0.43 if self._locked else 0.51)
        start = 0 if self._locked else 25
        self.create_arc(cx - sh_r, sh_y - r * 0.35, cx + sh_r, sh_y + r * 0.35,
                        start=start, extent=180 - start, style=tk.ARC, outline=tone, width=sh_w)
        for x in ((cx - sh_r, cx + sh_r) if self._locked else (cx - sh_r,)):
            self.create_line(x, sh_y, x, cy, fill=tone, width=sh_w, capstyle=tk.ROUND)
        self.create_rectangle(cx - bw, cy - r * 0.12, cx + bw, cy + bh * 1.45,
                              fill=tone, outline="")
        kr = max(1.3, r * 0.14)
        self.create_oval(cx - kr, cy + r * 0.10, cx + kr, cy + r * 0.10 + 2 * kr,
                         fill=colors["bg_input"], outline="")


def _elements(manager: "StyleManager") -> str:
    """Create the image parts of one theme once per interpreter. Returns their prefix."""
    style, colors, px = manager.style, manager.get_colors(), manager.px
    prefix = f"PK-{manager.current_theme}"
    # Tk drops an image without a Python reference, so the root window keeps them.
    keep = manager.root.__dict__.setdefault("_passkey_images", {})
    if prefix in keep:
        return prefix
    images = keep.setdefault(prefix, [])
    back, radius = colors["surface"], px(8)
    inset_back = colors.get("inset", back)

    def shape(fill: str, edge: str, line: float = 1.0, corner: int = radius,
              canvas_bg: str = back) -> tk.PhotoImage:
        images.append(rounded_box(manager.root, corner, fill, edge, canvas_bg, line))
        return images[-1]

    def icon(size: int, layers: list, behind: str = back) -> tk.PhotoImage:
        images.append(drawing(manager.root, px(size), behind, layers))
        return images[-1]

    def element(name: str, *spec: object, **options: object) -> None:
        style.element_create(f"{prefix}.{name}", "image", *spec, **options)

    ring = 2 * manager.scale
    edges = dict(border=radius + 1, padding=px(3), sticky="nsew")
    for name, fill, hover, focus in (
        ("action", colors["button_bg"], colors["button_hover"], colors["fg"]),
        ("quiet", colors["quiet"], colors["quiet_hover"], colors["accent"]),
    ):
        outline = colors["edge"] if name == "quiet" else fill
        off = shape(back, colors["edge"])
        element(name, shape(fill, outline), ("disabled", off),
                ("focus", "active", shape(hover, focus, ring)), ("focus", shape(fill, focus, ring)),
                ("pressed", shape(hover, hover)), ("active", shape(hover, outline)), **edges)

    # Subtle crimson-tinted danger control that keeps WCAG AA error legibility
    danger_hover = colors.get("danger_hover", colors["quiet_hover"])
    danger_edge = colors["edge"] if manager.flat else mix(colors["edge"], colors["error"], 0.34)
    element("danger", shape(colors["quiet"], danger_edge),
            ("disabled", shape(back, colors["edge"])),
            ("focus", "active", shape(danger_hover, colors["error"], ring)),
            ("focus", shape(colors["quiet"], colors["error"], ring)),
            ("pressed", shape(danger_hover, colors["error"])),
            ("active", shape(danger_hover, danger_edge)), **edges)

    # Grouped toolbar buttons sitting cleanly inside a recessed inset tray
    tray_radius = px(7)
    tray_edges = dict(border=tray_radius + 1, padding=px(2), sticky="nsew")
    element("tray", shape(colors["quiet"], colors["edge"], 1.0, tray_radius, inset_back),
            ("disabled", shape(inset_back, colors["edge"], 1.0, tray_radius, inset_back)),
            ("focus", "active", shape(colors["quiet_hover"], colors["accent"], ring, tray_radius, inset_back)),
            ("focus", shape(colors["quiet"], colors["accent"], ring, tray_radius, inset_back)),
            ("pressed", shape(colors["quiet_hover"], colors["accent"], 1.0, tray_radius, inset_back)),
            ("active", shape(colors["quiet_hover"], colors["border"], 1.0, tray_radius, inset_back)),
            **tray_edges)

    element("segment", shape(back, back), ("selected", "focus", shape(colors["quiet_hover"], colors["accent"], ring)),
            ("selected", shape(colors["quiet_hover"], colors["border"])),
            ("focus", shape(back, colors["accent"], ring)),
            ("active", shape(colors["quiet"], colors["quiet"])), **edges)
    element("field", shape(colors["bg_input"], colors["border"]),
            ("focus", shape(colors["bg_input"], colors["accent"], ring)), **edges)
    element("value", shape(colors["bg_input"], colors["edge"]),
            ("focus", shape(colors["bg_input"], colors["accent"], ring)), **edges)

    edge = 1 / px(20)
    frame, inside = box(edge, .22), box(2.6 * edge, .16)
    check = stroke(((.29, .52), (.44, .67), (.72, .35)), .11)
    empty = [(frame, colors["border"]), (inside, colors["bg_input"])]
    full = [(frame, colors["button_bg"]), (check, colors["button_fg"])]
    focus_ring = (box(0, .25), colors["fg"])
    element("check", icon(20, empty), ("selected", "focus", icon(20, [focus_ring, (box(2.4 * edge, .16), colors["button_bg"]), (check, colors["button_fg"])])),
            ("selected", icon(20, full)),
            ("focus", icon(20, [(frame, colors["accent"]), (inside, colors["bg_input"])])), sticky="w")
    element("box.downarrow", icon(16, [(stroke(((.26, .4), (.5, .64), (.74, .4)), .12), colors["fg"])],
                                  colors["bg_input"]), sticky="")
    for name, points in (("spin.uparrow", ((.26, .62), (.5, .38), (.74, .62))), ("spin.downarrow", ((.26, .38), (.5, .62), (.74, .38)))):
        element(name, icon(14, [(stroke(points, .13), colors["fg"])], colors["bg_input"]), sticky="")

    images.append(drawing(manager.root, px(8), back, [(box(.12, .37), colors["border"])]))
    element("trough", images[-1], border=px(4) - 1, sticky="ew")
    knob = [(box(.06, .44), colors["accent"]), (box(.27, .23), colors["surface"])]
    element("slider", icon(20, knob), ("focus", icon(20, [(box(0, .5), colors["fg"])] + knob)), sticky="")
    # ttk recognises the moving parts by the last word of these names.
    for name in ("vertical.thumb", "horizontal.thumb"):
        thumb = shape(colors["border"], colors["border"], 1, px(4))
        element(name, thumb, ("active", shape(colors["accent"], colors["accent"], 1, px(4))),
                border=px(4) + 1, sticky="nsew", width=px(9), height=px(9))
    return prefix


def style_desktop(manager: "StyleManager") -> None:
    """Configure every ttk style. All of them sit on the opaque card surface."""
    style, c, px = manager.style, manager.get_colors(), manager.px
    style.theme_use("clam")
    prefix = _elements(manager)
    surface = c["surface"]
    inset = c.get("inset", c["bg_input"])
    brass = c.get("brass", c["warning"])
    style.configure(".", background=surface, foreground=c["fg"], font=manager.get_font(),
                    troughcolor=c["bg_input"], bordercolor=c["edge"], focuscolor=c["accent"],
                    lightcolor=surface, darkcolor=surface, insertcolor=c["fg"],
                    selectbackground=c["selection_bg"], selectforeground=c["selection_fg"])
    style.configure("TSeparator", background=c.get("hairline", c["edge"]))
    style.configure("Tray.TFrame", background=inset)
    style.configure("Tray.TLabel", background=inset, foreground=c["fg_secondary"], font=manager.get_font("small"))

    for name, font, ink in (
        ("TLabel", "default", "fg"), ("Heading.TLabel", "heading", "fg"),
        ("Title.TLabel", "title", "fg"), ("Display.TLabel", "display", "fg"),
        ("Eyebrow.TLabel", "small", "accent"), ("Field.TLabel", "button", "fg"),
        ("Hint.TLabel", "default", "fg_secondary"), ("Small.TLabel", "small", "fg_secondary"),
        ("Warning.TLabel", "small", "warning"), ("Error.TLabel", "button", "error"),
        ("Accent.TLabel", "small", "accent"),
    ):
        style.configure(name, background=surface, foreground=c[ink], font=manager.get_font(font))

    # Crisp state pills for locked / unlocked / read-only visual hierarchy
    pill_pad = (px(8), px(2))
    unlocked_pill_bg = c["surface"] if manager.flat else mix(surface, c["accent"], 0.14)
    locked_pill_bg = c["surface"] if manager.flat else mix(surface, brass, 0.16)
    style.configure("PillUnlocked.TLabel", background=unlocked_pill_bg, foreground=c["accent"],
                    font=manager.get_font("small"), padding=pill_pad)
    style.configure("PillLocked.TLabel", background=locked_pill_bg, foreground=brass,
                    font=manager.get_font("small"), padding=pill_pad)
    style.configure("PillReadOnly.TLabel", background=c["quiet"], foreground=c["fg_secondary"],
                    font=manager.get_font("small"), padding=pill_pad)

    for name, part, ink in (("Action.TButton", "action", "button_fg"), ("Quiet.TButton", "quiet", "fg"),
                            ("TButton", "quiet", "fg"), ("Danger.TButton", "danger", "error"),
                            ("Small.TButton", "quiet", "fg"), ("Tray.TButton", "tray", "fg"),
                            ("Compact.TButton", "quiet", "fg")):
        style.layout(name, [(f"{prefix}.{part}", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        if name == "Small.TButton":
            pad = (px(8), px(2))
        elif name == "Compact.TButton":
            pad = (px(9), px(5))
        elif name == "Tray.TButton":
            pad = (px(10), px(5))
        else:
            pad = (px(12), px(6))
        bg_token = inset if name == "Tray.TButton" else surface
        style.configure(name, foreground=c[ink], padding=pad, width=0, anchor=tk.CENTER,
                        font=manager.get_font("button"), background=bg_token)
        style.map(name, foreground=[("disabled", c["muted"])], background=[])

    style.layout("Segment.TRadiobutton", [(f"{prefix}.segment", {"sticky": "nsew", "children": [
        ("Radiobutton.padding", {"sticky": "nsew", "children": [("Radiobutton.label", {"sticky": ""})]})]})])
    style.configure("Segment.TRadiobutton", padding=(px(13), px(4)), font=manager.get_font("button"),
                    foreground=c["fg_secondary"], anchor=tk.CENTER)
    style.map("Segment.TRadiobutton", foreground=[("selected", c["fg"])], background=[])

    style.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
        (f"{prefix}.check", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "", "children": [
            ("Checkbutton.label", {"sticky": "nsew"})]})]})])
    style.configure("TCheckbutton", padding=(0, px(4)), focusthickness=px(4), focuscolor=surface, background=surface, foreground=c["fg"])
    style.map("TCheckbutton", background=[], foreground=[("disabled", c["muted"])],
              indicatorbackground=[])

    def field(name: str, part: str, before: list) -> None:
        style.layout(name, [(f"{prefix}.{part}", {"sticky": "nsew", "children": before + [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        style.configure(name, padding=(px(8), px(5)), foreground=c["fg"], background=surface,
                        fieldbackground=c["bg_input"], insertwidth=px(2), arrowsize=0)
        style.map(name, foreground=[("disabled", c["muted"])], fieldbackground=[], background=[],
                  selectbackground=[], selectforeground=[], bordercolor=[], lightcolor=[], darkcolor=[])

    field("TEntry", "field", [])
    field("Vault.TEntry", "field", [])
    field("Value.TEntry", "value", [])
    chevron = [(f"{prefix}.box.downarrow", {"side": "right", "sticky": "ns"})]
    field("TCombobox", "field", chevron)
    field("Vault.TCombobox", "field", chevron)
    field("TSpinbox", "field", [("null", {"side": "right", "sticky": "ns", "children": [
        (f"{prefix}.spin.uparrow", {"side": "top", "sticky": "e"}), (f"{prefix}.spin.downarrow", {"side": "bottom", "sticky": "e"})]})])
    for name in ("TCombobox", "Vault.TCombobox"):
        # The selected text of a closed list should not look highlighted.
        style.map(name, selectbackground=[("readonly", c["bg_input"])],
                  selectforeground=[("readonly", c["fg"])])
    for option, value in (("background", c["bg_input"]), ("foreground", c["fg"]),
                          ("selectBackground", c["selection_bg"]), ("selectForeground", c["selection_fg"]),
                          ("font", manager.get_font())):
        manager.root.option_add(f"*TCombobox*Listbox.{option}", value)

    style.layout("Horizontal.TScale", [("Horizontal.Scale.focus", {"sticky": "nsew", "expand": 1, "children": [
        (f"{prefix}.trough", {"sticky": "ew"}), (f"{prefix}.slider", {"side": "left", "sticky": ""})]})])

    style.layout("Vault.Treeview", [("Treeview.treearea", {"sticky": "nsew"})])
    style.configure("Vault.Treeview", background=c["bg_input"], fieldbackground=c["bg_input"],
                    foreground=c["fg"], borderwidth=0, font=manager.get_font(),
                    indent=px(4), rowheight=px(manager.get_density()["row_height"]))
    style.map("Vault.Treeview", background=[("selected", c["treeview_selected"])],
              foreground=[("selected", c["selection_fg"])])
    style.configure("Vault.Treeview.Heading", font=manager.get_font("button"), relief="flat",
                    borderwidth=0, padding=(px(6), px(9)), foreground=c["accent"], background=c["quiet"])
    style.map("Vault.Treeview.Heading", background=[("active", c["quiet_hover"])])

    for orient, part, sticky in (("Vertical", "vertical.thumb", "ns"), ("Horizontal", "horizontal.thumb", "ew")):
        name = f"{orient}.TScrollbar"
        style.layout(name, [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
            (f"{prefix}.{part}", {"sticky": "nsew", "expand": 1})]})])
        style.configure(name, troughcolor=surface, background=surface, borderwidth=0,
                        troughborderwidth=0, bordercolor=surface)
