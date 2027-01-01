"""Vault health: one score, three numbers and the items worth changing first.

The analysis runs only when this dialog opens. It receives labels and counts and
never holds a password.
"""

import tkinter as tk
from tkinter import ttk
from typing import Any

from core.audit import generate_audit_report

from .glass import GlassDialog
from .icons import action_icon
from .styles import StyleManager, configure_tag_alternating_rows

STRENGTH_TONES = (("Very Weak", "error"), ("Weak", "error"), ("Fair", "warning"),
                  ("Good", "accent"), ("Strong", "success"), ("Excellent", "success"))


def score_band(score: int, pending: bool = False) -> tuple[str, str]:
    """Return a label and its theme color. Pending changes rule out Excellent."""
    if score >= 80 and not pending:
        return "Excellent", "success"
    if score >= 60:
        return "Good", "accent"
    if score >= 40:
        return "Fair", "warning"
    return "Needs work", "error"


def describe_issue(item: dict[str, Any]) -> str:
    """Say what is wrong in one line, naming services but never the password."""
    reasons = []
    if item["shared_with"]:
        names = item["shared_with"]
        listed = ", ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "")
        reasons.append(f"Same password as {listed}")
    if item["weak"]:
        reasons.append("Short or simple, so easier to guess")
    return ". ".join(reasons)


class ScoreRing(tk.Canvas):
    """Draw the score as an arc, with the number and its label as text."""

    def __init__(self, parent: tk.Misc, styles: StyleManager, score: int | None,
                 pending: bool = False) -> None:
        px, colors = styles.px, styles.get_colors()
        size, edge, line = px(172), px(14), px(13)
        super().__init__(parent, width=size, height=size, bd=0, highlightthickness=0,
                         bg=colors["surface"], takefocus=False)
        frame = (edge, edge, size - edge, size - edge)
        self.create_oval(*frame, outline=colors["quiet"], width=line)
        label, tone = ("No data", "fg_secondary") if score is None else score_band(score, pending)
        if score == 100:
            # Windows draws nothing when an arc starts and ends on the same pixel.
            self.create_oval(*frame, outline=colors[tone], width=line)
        elif score:
            self.create_arc(*frame, start=90, extent=-score * 3.6, style=tk.ARC,
                            outline=colors[tone], width=line)
        self.create_text(size / 2, size / 2 - px(9), text="–" if score is None else str(score),
                         fill=colors["fg"], font=("Segoe UI Semibold", 34))
        self.create_text(size / 2, size / 2 + px(27), text=label, fill=colors[tone],
                         font=styles.get_font("heading"))


class StrengthBar(tk.Canvas):
    """Show how many passwords fall in each band. Every segment has a label."""

    def __init__(self, parent: tk.Misc, styles: StyleManager, counts: dict[str, int]) -> None:
        self.styles = styles
        self.segments = [(name, counts[name], tone) for name, tone in STRENGTH_TONES if counts.get(name)]
        super().__init__(parent, height=styles.px(38), bd=0, highlightthickness=0,
                         bg=styles.get_colors()["surface"], takefocus=False)
        self.bind("<Configure>", self.redraw)

    def redraw(self, event: tk.Event | None = None) -> None:
        """Reserve room for each label first, then share the rest by count."""
        self.delete("all")
        px, colors = self.styles.px, self.styles.get_colors()
        total = sum(count for _, count, _ in self.segments)
        reserve, left = px(88), 0.0
        free = max(0, self.winfo_width() - reserve * len(self.segments))
        for name, count, tone in self.segments:
            width = reserve + free * count / total
            self.create_rectangle(left, 0, left + width - px(4), px(8), outline="", fill=colors[tone])
            self.create_text(left, px(25), anchor=tk.W, text=f"{name}  {count}",
                             fill=colors["fg_secondary"], font=self.styles.get_font("small"))
            left += width


class HealthDialog(GlassDialog):
    """Explain the vault score and lead to the first item that needs a change."""

    def __init__(self, parent: tk.Misc, styles: StyleManager, editable: bool = True,
                 report: dict[str, Any] | None = None) -> None:
        report = report if report is not None else generate_audit_report()
        health = report["health_score"]
        self.result: int | None = None
        self.editable = editable
        self.issues: list[dict[str, Any]] = health["issues"]
        self.analyzed: int = health["analyzed"]
        self.metrics = {
            "Checked": self.analyzed,
            "Weak": sum(1 for item in self.issues if item["weak"]),
            "Reused": sum(1 for item in self.issues if item["shared_with"]),
        }
        super().__init__(parent, styles, "Vault health", accent_top="accent")
        px = styles.px
        self._build_actions()
        self._build_summary(health["score"])
        StrengthBar(self.body, styles, report["strength_analysis"]["strength_distribution"]
                    ).pack(fill=tk.X, pady=(px(16), px(8)))
        self._build_issues()
        self.present(self.table if self.issues else self.close_button, width=px(740))

    def headline(self) -> str:
        """Sum up the result in a few words."""
        if not self.analyzed:
            return "Nothing to check yet"
        if not self.issues:
            return "Every password looks good"
        count = len(self.issues)
        return f"{count} password{'' if count == 1 else 's'} to change"

    def _build_summary(self, score: int) -> None:
        px, colors = self.styles.px, self.styles.get_colors()
        row = ttk.Frame(self.body)
        row.pack(fill=tk.X)
        ScoreRing(row, self.styles, score if self.analyzed else None,
                  bool(self.issues)).pack(side=tk.LEFT)
        text = ttk.Frame(row)
        text.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(px(22), 0))
        ttk.Label(text, text="VAULT HEALTH", style="Eyebrow.TLabel").pack(anchor=tk.W)
        ttk.Label(text, text=self.headline(), style="Display.TLabel").pack(anchor=tk.W)
        ttk.Label(text, text="Checked on this computer. Nothing leaves the app.",
                  style="Hint.TLabel").pack(anchor=tk.W, pady=(px(2), px(12)))
        tiles = ttk.Frame(text)
        tiles.pack(fill=tk.X)
        tile_bg = colors.get("inset", colors["quiet"]) if not self.styles.flat else colors["quiet"]
        for column, (name, value) in enumerate(self.metrics.items()):
            tiles.columnconfigure(column, weight=1, uniform="metric")
            tile = tk.Frame(tiles, bg=tile_bg, highlightthickness=1,
                            highlightbackground=colors["edge"], padx=px(12), pady=px(7))
            tile.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else px(10), 0))
            accent_bar_color = colors["accent"]
            if name == "Weak":
                accent_bar_color = colors["error"] if value else colors["edge"]
            elif name == "Reused":
                accent_bar_color = colors["warning"] if value else colors["edge"]
            if not self.styles.flat:
                tk.Frame(tile, bg=accent_bar_color, height=max(2, px(2))).pack(fill=tk.X, pady=(0, px(5)))
            for label, font, ink in ((str(value), "title", "fg"), (name, "small", "fg_secondary")):
                tk.Label(tile, text=label, font=self.styles.get_font(font), bg=tile_bg,
                         fg=colors[ink]).pack(anchor=tk.W)

    def _build_issues(self) -> None:
        px, colors = self.styles.px, self.styles.get_colors()
        ttk.Label(self.body, text="Change these first" if self.issues else "Next step",
                  style="Heading.TLabel").pack(anchor=tk.W, pady=(0, px(6)))
        if not self.issues:
            hint = ("Come back after you add or change a password." if self.analyzed else
                    "Add a credential, then open this view again.")
            ttk.Label(self.body, text=hint, style="Hint.TLabel").pack(anchor=tk.W)
            return
        # The frame border doubles as the focus ring, as in the main list.
        frame = tk.Frame(self.body, bd=0, highlightthickness=max(1, px(1)), bg=colors["bg_input"],
                         highlightbackground=colors["edge"], highlightcolor=colors["accent"])
        frame.pack(fill=tk.BOTH, expand=True)
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.table = ttk.Treeview(frame, columns=("service", "why"), show="headings", style="Vault.Treeview",
                                  selectmode="browse", height=min(5, max(3, len(self.issues))))
        for key, title, width in (("service", "Service", 200), ("why", "Why", 440)):
            self.table.heading(key, text=title, anchor=tk.W)
            self.table.column(key, width=px(width), minwidth=px(120), stretch=key == "why")
        configure_tag_alternating_rows(self.table, colors)
        for index, item in enumerate(self.issues):
            self.table.insert("", tk.END, iid=str(item["id"]), tags=("odd" if index % 2 else "even",),
                              values=(item["service_name"], describe_issue(item)))
        bar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.table.yview)
        self.table.grid(row=0, column=0, sticky="nsew")
        if len(self.issues) > 5:
            bar.grid(row=0, column=1, sticky="ns")
            self.table.configure(yscrollcommand=bar.set)
        first = self.table.get_children()[0]
        self.table.selection_set(first)
        self.table.focus(first)
        self.table.bind("<Return>", lambda event: self.choose())
        self.table.bind("<Double-Button-1>",
                        lambda event: self.table.identify_row(event.y) and self.choose())

    def _build_actions(self) -> None:
        px = self.styles.px
        row = ttk.Frame(self.body)
        row.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(16), 0))
        self.close_button = ttk.Button(row, text="Close", command=self.close)
        self.edit_button = ttk.Button(
            row, text=" Change password", style="Action.TButton",
            image=action_icon(self.styles, "edit", "button_fg", 14),
            compound=tk.LEFT, command=self.choose,
        )
        if self.issues and self.editable:
            self.edit_button.pack(side=tk.RIGHT, padx=(px(8), 0))
        self.close_button.pack(side=tk.RIGHT)
        if self.issues and not self.editable:
            ttk.Label(row, text="Read-only mode is on.", style="Hint.TLabel").pack(side=tk.LEFT)

    def choose(self) -> None:
        """Hand the selected ID back to the application, which rechecks access."""
        if self.editable and self.issues and self.table.selection():
            self.result = int(self.table.selection()[0])
            self.close()
