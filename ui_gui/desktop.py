"""ttk styles for the desktop vault and the small dial in its header."""

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING

from .glass import art, box, drawing, rounded_box, stroke

if TYPE_CHECKING:
    from .styles import StyleManager


class VaultDial(tk.Canvas):
    """Show the vault mark, or its initials in the high-contrast theme."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager") -> None:
        self.styles = styles
        size = styles.px(58)
        super().__init__(parent, width=size, height=size, highlightthickness=0, bd=0,
                         takefocus=False)
        self.mark = art(self, "mark", styles.scale)
        self.bind("<Configure>", self.redraw)
        self.bind("<<ThemeChanged>>", self.redraw)

    def redraw(self, event: tk.Event | None = None) -> None:
        """Repaint on resize or when the theme changes."""
        colors, center = self.styles.get_colors(), self.winfo_width() / 2
        self.configure(bg=colors["surface"])
        self.delete("all")
        if self.mark and not self.styles.flat:
            self.create_image(center, center, image=self.mark)
            return
        radius = center * .8
        self.create_oval(center - radius, center - radius, center + radius, center + radius,
                         outline=colors["accent"], width=2)
        self.create_text(center, center, text="PK", fill=colors["fg"],
                         font=self.styles.get_font("heading"))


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

    def shape(fill: str, edge: str, line: float = 1.0, corner: int = radius) -> tk.PhotoImage:
        images.append(rounded_box(manager.root, corner, fill, edge, back, line))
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
    style.configure(".", background=surface, foreground=c["fg"], font=manager.get_font(),
                    troughcolor=c["bg_input"], bordercolor=c["edge"], focuscolor=c["accent"],
                    lightcolor=surface, darkcolor=surface, insertcolor=c["fg"],
                    selectbackground=c["selection_bg"], selectforeground=c["selection_fg"])
    style.configure("TSeparator", background=c["edge"])

    for name, font, ink in (
        ("TLabel", "default", "fg"), ("Heading.TLabel", "heading", "fg"),
        ("Title.TLabel", "title", "fg"), ("Display.TLabel", "display", "fg"),
        ("Eyebrow.TLabel", "small", "accent"), ("Field.TLabel", "button", "fg"),
        ("Hint.TLabel", "default", "fg_secondary"), ("Small.TLabel", "small", "fg_secondary"),
        ("Warning.TLabel", "small", "warning"), ("Error.TLabel", "button", "error"),
    ):
        style.configure(name, background=surface, foreground=c[ink], font=manager.get_font(font))

    for name, part, ink in (("Action.TButton", "action", "button_fg"), ("Quiet.TButton", "quiet", "fg"),
                            ("TButton", "quiet", "fg"), ("Danger.TButton", "quiet", "error"),
                            ("Small.TButton", "quiet", "fg")):
        style.layout(name, [(f"{prefix}.{part}", {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        pad = (px(9), px(1)) if name == "Small.TButton" else (px(13), px(6))
        style.configure(name, foreground=c[ink], padding=pad, width=0, anchor=tk.CENTER,
                        font=manager.get_font("button"), background=surface)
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
                    rowheight=px(manager.get_density()["row_height"]))
    style.map("Vault.Treeview", background=[("selected", c["treeview_selected"])],
              foreground=[("selected", c["selection_fg"])])
    style.configure("Vault.Treeview.Heading", font=manager.get_font("button"), relief="flat",
                    borderwidth=0, padding=(px(4), px(8)), foreground=c["accent"], background=c["quiet"])
    style.map("Vault.Treeview.Heading", background=[("active", c["quiet_hover"])])

    for orient, part, sticky in (("Vertical", "vertical.thumb", "ns"), ("Horizontal", "horizontal.thumb", "ew")):
        name = f"{orient}.TScrollbar"
        style.layout(name, [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
            (f"{prefix}.{part}", {"sticky": "nsew", "expand": 1})]})])
        style.configure(name, troughcolor=surface, background=surface, borderwidth=0,
                        troughborderwidth=0, bordercolor=surface)
