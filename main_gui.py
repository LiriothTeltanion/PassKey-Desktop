"""
PassKey - Offline Password Manager
GUI Entry Point

Launches the full Tkinter GUI application.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from core.utils import setup_logging
from ui_gui.gui_app import main


if __name__ == "__main__":
    setup_logging()
    main()
