"""One-time setup: install Git if needed, then npm packages. Does not start the browser."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import incog

incog.GUI = True
incog.setup_main()
