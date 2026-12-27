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
        "bg": "#0b1321",
        "fg": "#eef6ff",
        "bg_secondary": "#162639",
        "bg_input": "#101d2e",
        "fg_secondary": "#acbfd4",
        "accent": "#70e8d7",
        "accent_hover": "#254459",
        "success": "#89ecd4",
        "warning": "#fdd593",
        "error": "#fda297",
        "border": "#64829c",
        "selection_bg": "#285975",
        "selection_fg": "#ffffff",
        "button_bg": "#70e8d7",
        "button_fg": "#09212d",
        "button_hover": "#9ff8e4",
        "treeview_even": "#182c41",
        "treeview_odd": "#122236",
        "treeview_selected": "#245676",
        # Glass layers: card, lit upper edge, border, backdrop glows, quiet buttons
        "surface": "#14253a",
        "sheen": "#28505f",
        "edge": "#29455c",
        "edge_hi": "#7cc4cf",
        "glow_a": "#17505a",
        "glow_b": "#22397a",
        "quiet": "#213a53",
        "quiet_hover": "#2d4e6c",
        "muted": "#8ba2b8",
    },
    "light": {
        "bg": "#f0f5fb",
        "fg": "#132b43",
        "bg_secondary": "#e0ebf6",
        "bg_input": "#ffffff",
        "fg_secondary": "#425974",
        "accent": "#056453",
        "accent_hover": "#d1e4ef",
        "success": "#016457",
        "warning": "#96530d",
        "error": "#b02236",
        "border": "#677e91",
        "selection_bg": "#15587b",
        "selection_fg": "#ffffff",
        "button_bg": "#096755",
        "button_fg": "#ffffff",
        "button_hover": "#035543",
        "treeview_even": "#ffffff",
        "treeview_odd": "#f3f8fd",
        "treeview_selected": "#18577a",
        # Glass layers: card, lit upper edge, border, backdrop glows, quiet buttons
        "surface": "#fafcff",
        "sheen": "#ffffff",
        "edge": "#bccfdf",
        "edge_hi": "#ffffff",
        "glow_a": "#bfe5e4",
        "glow_b": "#cdd8f7",
        "quiet": "#e2ecf5",
        "quiet_hover": "#cfdfed",
        "muted": "#5f7489",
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
        # Glass layers: card, lit upper edge, border, backdrop glows, quiet buttons
        "surface": "#000000",
        "sheen": "#000000",
        "edge": "#ffffff",
        "edge_hi": "#ffffff",
        "glow_a": "#000000",
        "glow_b": "#000000",
        "quiet": "#1f1f1f",
        "quiet_hover": "#4d3d00",
        "muted": "#c0c0c0",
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
