"""Start Incog. Double-click this after SETUP.pyw."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import incog

incog.GUI = True
incog.run_main()
