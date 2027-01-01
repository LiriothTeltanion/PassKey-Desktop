"""Password and passphrase generator with live strength feedback."""

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Callable, Optional

from core.generator import generate_passphrase, generate_password, passphrase_strength
from core.utils import validate_password_strength

from .glass import GlassDialog
from .icons import action_icon

if TYPE_CHECKING:
    from .styles import StyleManager

# Upper limits in bits of the bands used by validate_password_strength().
BANDS = (28, 36, 50, 60, 80)


class StrengthMeter(ttk.Frame):
    """Five segments plus the band name and the bits, so color is never the only cue."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager") -> None:
        super().__init__(parent)
        self.styles = styles
        self._level, self._tone = 0, "error"
        self.canvas = tk.Canvas(self, height=styles.px(8), width=styles.px(200),
                                highlightthickness=0, bd=0, takefocus=False)
        self.canvas.pack(fill=tk.X, pady=(0, styles.px(5)))
        self.canvas.bind("<Configure>", self._draw)
        self.bind("<<ThemeChanged>>", self._draw)
        info = ttk.Frame(self)
        info.pack(fill=tk.X)
        self.strength_label = ttk.Label(info, style="Field.TLabel")
        self.strength_label.pack(side=tk.LEFT)
        self.entropy_label = ttk.Label(info, style="Small.TLabel")
        self.entropy_label.pack(side=tk.RIGHT)
        self.feedback_label = ttk.Label(self, style="Small.TLabel", justify=tk.LEFT,
                                        wraplength=styles.px(330))
        self.update_strength("")

    def _draw(self, event: tk.Event | None = None) -> None:
        colors, canvas = self.styles.get_colors(), self.canvas
        width, height, gap = canvas.winfo_width(), canvas.winfo_height(), self.styles.px(5)
        canvas.configure(bg=colors["surface"])
        canvas.delete("all")
        step = (width + gap) / len(BANDS)
        for i in range(len(BANDS)):
            x0, x1 = i * step, (i + 1) * step - gap
            active = i < self._level
            fill = colors[self._tone] if active else colors["quiet"]
            outline = colors["edge"] if (self.styles.flat and not active) else ""
            canvas.create_rectangle(x0, 0, x1, height, outline=outline, fill=fill)

    def advise(self, text: str) -> None:
        """Show advice on its own line, and give the space back when there is none."""
        self.feedback_label.configure(text=text)
        self.feedback_label.pack(fill=tk.X) if text else self.feedback_label.pack_forget()

    def update_strength(self, password: str, rating: tuple[str, int, str] | None = None) -> None:
        """
        Rate a password.

        Args:
            password: The password to evaluate. Empty text resets the meter.
            rating: Label, bits and feedback, when the caller knows how it was made.
        """
        if not password:
            self._level = 0
            label, bits, feedback = "No password yet", None, ""
        else:
            label, bits, feedback = rating or validate_password_strength(password)
            self._level = max(1, sum(bits >= limit for limit in BANDS))
            self._tone = ("error", "error", "warning", "success", "success", "success")[self._level]
        ink = self.styles.get_colors()["fg_secondary" if bits is None else self._tone]
        self.strength_label.configure(text=label, foreground=ink)
        self.entropy_label.configure(text="" if bits is None else f"about {bits} bits")
        # "Excellent password strength!" under "Excellent" would say it twice.
        self.advise("" if feedback.startswith(label) else feedback)
        self._draw()


class GeneratorPanel(ttk.Frame):
    """Options, result and strength for random passwords and passphrases."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager",
                 on_generated: Optional[Callable[[str, tuple[str, int, str]], None]] = None) -> None:
        super().__init__(parent)
        self.styles, self.on_generated = styles, on_generated
        px = styles.px
        self.mode_var = tk.StringVar(self, "password")
        modes = ttk.Frame(self)
        modes.pack(fill=tk.X)
        for text, value in (("Password", "password"), ("Passphrase", "passphrase")):
            ttk.Radiobutton(modes, text=text, value=value, variable=self.mode_var,
                            style="Segment.TRadiobutton", command=self._switch).pack(
                side=tk.LEFT, padx=(0, px(6)))

        self.result_var = tk.StringVar(self)
        self.result_entry = ttk.Entry(self, textvariable=self.result_var, state="readonly",
                                      style="Value.TEntry", font=styles.get_font("monospace"), width=30)
        self.result_entry.pack(fill=tk.X, pady=(px(12), px(8)))
        self.strength_meter = StrengthMeter(self, styles)
        self.strength_meter.pack(fill=tk.X)

        self.options = ttk.Frame(self)
        self.options.pack(fill=tk.X, pady=(px(10), 0))
        self.length_var = tk.IntVar(self, 20)
        self.words_var = tk.IntVar(self, 8)
        self.password_options = ttk.Frame(self.options)
        self._slider(self.password_options, "Length", self.length_var, 8, 128)
        self.uppercase_var, self.lowercase_var, self.digits_var, self.symbols_var, self.ambiguous_var = (
            tk.BooleanVar(self, True) for _ in range(5))
        grid = ttk.Frame(self.password_options)
        grid.pack(fill=tk.X)
        for i, (text, variable) in enumerate((
            ("Uppercase A-Z", self.uppercase_var), ("Lowercase a-z", self.lowercase_var),
            ("Digits 0-9", self.digits_var), ("Symbols !@#$", self.symbols_var),
            ("Avoid look-alikes 0 O I l 1", self.ambiguous_var),
        )):
            ttk.Checkbutton(grid, text=text, variable=variable, command=self.generate).grid(
                row=i // 2, column=i % 2, columnspan=2 if i == 4 else 1, sticky=tk.W, padx=(0, px(18)))

        self.passphrase_options = ttk.Frame(self.options)
        self._slider(self.passphrase_options, "Words", self.words_var, 4, 10)
        self.capitalize_var = tk.BooleanVar(self, False)
        ttk.Checkbutton(self.passphrase_options, text="Capitalize each word",
                        variable=self.capitalize_var, command=self.generate).pack(anchor=tk.W)
        row = ttk.Frame(self.passphrase_options)
        row.pack(anchor=tk.W, pady=(px(4), 0))
        ttk.Label(row, text="Separator").pack(side=tk.LEFT, padx=(0, px(8)))
        self.delimiter_var = tk.StringVar(self, "-")
        separator = ttk.Entry(row, textvariable=self.delimiter_var, width=4)
        separator.pack(side=tk.LEFT)
        separator.bind("<KeyRelease>", lambda event: self.generate())

        self.generate_button = ttk.Button(
            self, text=" Generate", image=action_icon(styles, "generator", "accent", 14),
            compound=tk.LEFT, command=self.generate,
        )
        self.generate_button.pack(anchor=tk.W, pady=(px(12), 0))
        self._switch(generate=False)

    def _slider(self, parent: ttk.Frame, text: str, variable: tk.IntVar, low: int, high: int) -> None:
        """A labelled slider that moves in whole steps, also with the arrow keys."""
        px = self.styles.px
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, pady=(0, px(4)))
        ttk.Label(row, text=text, style="Field.TLabel").pack(side=tk.LEFT)
        value = ttk.Label(row, text=str(variable.get()), style="Field.TLabel", width=3, anchor=tk.E)
        value.pack(side=tk.RIGHT)

        def change(raw: str) -> None:
            number = round(float(raw))
            if str(number) != str(value.cget("text")):
                variable.set(number)
                value.configure(text=str(number))
                self.generate()

        scale = ttk.Scale(row, from_=low, to=high, value=variable.get(), command=change)
        scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=px(10))
        for keys, step in ((("<Left>", "<Down>"), -1), (("<Right>", "<Up>"), 1)):
            for key in keys:
                scale.bind(key, lambda event, step=step: (
                    scale.set(min(high, max(low, variable.get() + step))), "break")[1])

    def _switch(self, generate: bool = True) -> None:
        """Show the options of the selected mode."""
        for name, frame in (("password", self.password_options), ("passphrase", self.passphrase_options)):
            frame.pack_forget()
            if self.mode_var.get() == name:
                frame.pack(fill=tk.X)
        if generate:
            self.generate()

    def generate(self) -> None:
        """Create a new secret with the current options and rate it."""
        if self.mode_var.get() == "password":
            sets = (self.uppercase_var, self.lowercase_var, self.digits_var, self.symbols_var)
            if not any(variable.get() for variable in sets):
                self._show("", None, "Choose at least one kind of character.")
                return
            secret = generate_password(self.length_var.get(), *(v.get() for v in sets),
                                       exclude_ambiguous=self.ambiguous_var.get())
            rating = validate_password_strength(secret)
        else:
            secret, error = generate_passphrase(self.words_var.get(), self.delimiter_var.get(),
                                                self.capitalize_var.get())
            if error:
                self._show("", None, error)
                return
            rating = passphrase_strength(self.words_var.get())
        self._show(secret, rating)
        if self.on_generated:
            self.on_generated(secret, rating)

    def _show(self, secret: str, rating: tuple[str, int, str] | None, problem: str = "") -> None:
        self.result_var.set(secret)
        self.strength_meter.update_strength(secret, rating)
        if problem:
            self.strength_meter.advise(problem)


class GeneratorDialog(GlassDialog):
    """The generator on its own, for a password that does not go in the vault."""

    def __init__(self, parent: tk.Misc, styles: "StyleManager",
                 on_copy: Callable[[str, tk.Misc], None]) -> None:
        super().__init__(parent, styles, "Generator", "Password generator",
                         "Made on this computer with the system's secure random source.",
                         accent_top="accent")
        px = styles.px
        self.panel = GeneratorPanel(self.body, styles)
        self.panel.pack(fill=tk.BOTH, expand=True, pady=(px(16), 0))
        row = ttk.Frame(self.body)
        row.pack(fill=tk.X, pady=(px(16), 0))
        self.panel.generate_button.pack_forget()
        self.copy_button = ttk.Button(
            row, text=" Copy", style="Action.TButton",
            image=action_icon(styles, "copy", "button_fg", 14), compound=tk.LEFT,
            command=lambda: on_copy(self.panel.result_var.get(), self))
        self.copy_button.pack(side=tk.RIGHT)
        again = ttk.Button(
            row, text=" Generate another",
            image=action_icon(styles, "generator", "accent", 14), compound=tk.LEFT,
            command=self.panel.generate,
        )
        again.pack(side=tk.RIGHT, padx=px(8))
        ttk.Button(row, text="Close", command=self.close).pack(side=tk.LEFT)
        self.panel.generate()
        self.present(focus=again, width=px(600))
