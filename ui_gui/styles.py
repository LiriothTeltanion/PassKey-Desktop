"""
Theme and styling system for the GUI.

Provides:
- Dark/Light/High-Contrast themes
- Density tokens (compact/comfortable)
- Font scaling and sizing
- Color tokens and palettes
- TTK style configuration

All UI components use these centralized styles for consistency.
Theme changes apply live without restart.
"""

import tkinter as tk
from tkinter import ttk
from typing import Dict, Any

from .desktop import style_desktop


# ============================================================================
# THEME DEFINITIONS
# ============================================================================

THEMES: Dict[str, Dict[str, Any]] = {
    "dark": {
        "bg": "#070e12",
        "fg": "#edf7f5",
        "bg_secondary": "#102028",
        "bg_input": "#09141a",
        "fg_secondary": "#9dbec2",
        "accent": "#5eead4",
        "accent_hover": "#183d46",
        "success": "#6ee7b7",
        "warning": "#f7cb75",
        "error": "#fca5a5",
        "border": "#527e88",
        "selection_bg": "#154d59",
        "selection_fg": "#ffffff",
        "button_bg": "#4fdcc4",
        "button_fg": "#061c1d",
        "button_hover": "#7ef0dd",
        "treeview_even": "#0d1a21",
        "treeview_odd": "#11212a",
        "treeview_selected": "#154c58",
        # Glass layers: deep jade ink cards, lit edge, atmospheric glows, quiet controls
        "surface": "#0e1b22",
        "sheen": "#1e3e45",
        "edge": "#203d47",
        "edge_hi": "#6ee5cf",
        "glow_a": "#0e4f4b",
        "glow_b": "#15344f",
        "quiet": "#152933",
        "quiet_hover": "#1e3a47",
        "muted": "#7d9da4",
        # Precision instrument accents: brass dial trim, recessed trays, inner bevels
        "brass": "#e6be72",
        "inset": "#0a151c",
        "hairline": "#274b56",
        "danger_hover": "#3a1d26",
    },
    "light": {
        "bg": "#edf4f3",
        "fg": "#0f272e",
        "bg_secondary": "#dceae8",
        "bg_input": "#ffffff",
        "fg_secondary": "#3b5962",
        "accent": "#046152",
        "accent_hover": "#cde4e0",
        "success": "#036353",
        "warning": "#915009",
        "error": "#b02236",
        "border": "#5e7e84",
        "selection_bg": "#0f5662",
        "selection_fg": "#ffffff",
        "button_bg": "#066656",
        "button_fg": "#ffffff",
        "button_hover": "#035244",
        "treeview_even": "#ffffff",
        "treeview_odd": "#f2f8f7",
        "treeview_selected": "#0f5662",
        # Glass layers: porcelain jade card, bright upper edge, mineral glows
        "surface": "#f9fcfc",
        "sheen": "#ffffff",
        "edge": "#b7d0ce",
        "edge_hi": "#ffffff",
        "glow_a": "#b7e3dd",
        "glow_b": "#c9dff0",
        "quiet": "#e0eeec",
        "quiet_hover": "#cce2df",
        "muted": "#587279",
        # Precision instrument accents
        "brass": "#945b0b",
        "inset": "#e6f1ef",
        "hairline": "#cde0de",
        "danger_hover": "#f6dce0",
    },
    "high-contrast": {
        "bg": "#000000",
        "fg": "#ffffff",
        "bg_secondary": "#1f1f1f",
        "bg_input": "#000000",
        "fg_secondary": "#ffffff",
        "accent": "#ffff00",
        "accent_hover": "#614500",
        "success": "#00ff00",
        "warning": "#ffff00",
        "error": "#ffb4b4",
        "border": "#ffffff",
        "selection_bg": "#ffff00",
        "selection_fg": "#000000",
        "button_bg": "#ffff00",
        "button_fg": "#000000",
        "button_hover": "#ffcc00",
        "treeview_even": "#000000",
        "treeview_odd": "#1f1f1f",
        "treeview_selected": "#ffff00",
        # Flat solid surfaces for maximum legibility
        "surface": "#000000",
        "sheen": "#000000",
        "edge": "#ffffff",
        "edge_hi": "#ffffff",
        "glow_a": "#000000",
        "glow_b": "#000000",
        "quiet": "#1f1f1f",
        "quiet_hover": "#4d3d00",
        "muted": "#c0c0c0",
        "brass": "#ffff00",
        "inset": "#000000",
        "hairline": "#ffffff",
        "danger_hover": "#4d3d00",
    },
}


# ============================================================================
# DENSITY SETTINGS
# ============================================================================

DENSITY: Dict[str, Dict[str, Any]] = {
    "compact": {
        "padding": 4,
        "row_height": 30,
        "button_padding_x": 8,
        "button_padding_y": 4,
        "frame_padding": 8,
        "dialog_padding": 12,
    },
    "comfortable": {
        "padding": 8,
        "row_height": 44,
        "button_padding_x": 12,
        "button_padding_y": 6,
        "frame_padding": 12,
        "dialog_padding": 16,
    },
}


# ============================================================================
# FONT DEFINITIONS
# ============================================================================

FONTS = {
    "default": ("Segoe UI", 10),
    "heading": ("Segoe UI Semibold", 11),
    "title": ("Segoe UI Semibold", 16),
    "display": ("Segoe UI Semibold", 20),
    "small": ("Segoe UI", 9),
    "monospace": ("Consolas", 12),
    "button": ("Segoe UI Semibold", 10),
}


# ============================================================================
# STYLE MANAGER CLASS
# ============================================================================

class StyleManager:
    """
    Manages theme application and style updates.
    
    Usage:
        style_mgr = StyleManager(root)
        style_mgr.apply_theme("dark", "comfortable")
        colors = style_mgr.get_colors()
        density = style_mgr.get_density()
    """
    
    def __init__(self, root: tk.Tk):
        """
        Initializes the style manager.
        
        Args:
            root: The root Tkinter window.
        """
        self.root = root
        self.style = ttk.Style(root)
        self.current_theme = "dark"
        self.current_density = "comfortable"
        self._colors = THEMES["dark"].copy()
        self._density_vals = DENSITY["comfortable"].copy()
        # Fonts are in points and follow the screen. Pixel sizes use this factor.
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
    
    def px(self, value: float) -> int:
        """Converts a size designed for 100 % scaling to pixels on this screen."""
        return round(value * self.scale)
    
    @property
    def flat(self) -> bool:
        """High contrast drops glows, gradients and decorative images."""
        return self.current_theme == "high-contrast"
    
    def apply_theme(self, theme_name: str, density: str = "comfortable") -> None:
        """
        Applies a theme and density setting to every window.
        
        Args:
            theme_name: Theme name ("dark", "light", "high-contrast").
            density: Density setting ("compact", "comfortable").
        """
        if theme_name not in THEMES:
            theme_name = "dark"
        if density not in DENSITY:
            density = "comfortable"
        
        self.current_theme = theme_name
        self.current_density = density
        self._colors = THEMES[theme_name].copy()
        self._density_vals = DENSITY[density].copy()
        
        self.root.configure(bg=self._colors["bg"])
        style_desktop(self)

    def get_colors(self) -> Dict[str, str]:
        """
        Returns the current theme colors.
        
        Returns:
            Dict mapping color names to hex values.
        """
        return self._colors.copy()
    
    def get_density(self) -> Dict[str, Any]:
        """
        Returns the current density settings.
        
        Returns:
            Dict mapping density keys to values.
        """
        return self._density_vals.copy()
    
    def get_font(self, font_name: str = "default") -> tuple:
        """
        Returns a font definition.
        
        Args:
            font_name: Font name (default, heading, title, small, display, monospace, button).
        
        Returns:
            Font tuple (family, size).
        """
        return FONTS.get(font_name, FONTS["default"])


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def configure_tag_alternating_rows(tree: ttk.Treeview, colors: Dict[str, str]) -> None:
    """
    Configures alternating row colors for a Treeview.
    
    Args:
        tree: The Treeview widget.
        colors: Color dictionary from StyleManager.
    """
    tree.tag_configure("even", background=colors["treeview_even"])
    tree.tag_configure("odd", background=colors["treeview_odd"])
