"""Update this Incog folder from GitHub. Does not install Git.

Uses the folder this file is in, even if Command Prompt is in your user directory.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import incog

incog.GUI = True
incog.update_main()
