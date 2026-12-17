"""Start Incog and open the browser. Does not install Git or packages."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import incog

incog.GUI = True
incog.run_main()
