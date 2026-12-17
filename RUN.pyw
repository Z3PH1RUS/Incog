"""Start Incog in the background tray. Click the icon to open the browser.

Does not install Git or packages. Right-click the tray icon for Launch and Close.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import incog

incog.GUI = True
incog.run_main()
