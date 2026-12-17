"""Install Git with winget. Does not open a browser or a command window."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tray

tray.setup_main()
