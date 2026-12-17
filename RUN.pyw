"""Put Incog in the notification area. No command window.

Left-click the icon, or right-click and choose Launch, to open the browser.
Right-click Update to bring this folder in line with GitHub.
Right-click Close to stop Incog and remove the icon.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tray

tray.run_main()
