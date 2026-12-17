"""Put Incog in the notification area. The command window stays hidden.

Left-click or right-click the icon for Options and Launch.
Options is where you choose the browser, show the command window, update,
stop the proxy, or remove the tray icon.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tray

tray.run_main()
