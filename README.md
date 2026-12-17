# Incog

Incog is a local privacy web proxy. You type a URL, and Incog opens it through this computer so the destination sees this machine instead of your browser.

The usual engine is [Ultraviolet](https://github.com/titaniumnetwork-dev/Ultraviolet). [Scramjet](https://github.com/MercuryWorkshop/scramjet) is the other choice in Settings. Both use the Wisp tunnel in `IncogLauncher.py`. This is not Tor.

## Run it

On Windows, double-click `Incog.lnk` (the hat icon) or `IncogLauncher.py`. The launcher opens on Launch, and Incog stays in the notification area. Left-click or right-click the icon for Options and Launch. Quick launch is off. Turn it on under Launch and a right-click opens the browser. Left-click still opens the menu.

The first time, open Setup and Update and choose Install Git. That runs `winget install microsoft.git`. Until setup finishes, Launch stays gray and says “To launch please go to the setup tab.”

Launch starts the proxy and opens the browser you pick. The command window stays off unless you turn it on under Proxy. Stop proxy leaves the tray icon. Remove from tray stops Incog; run `IncogLauncher.py` again to bring it back. Update replaces this folder with the latest copy of this branch, then relaunches.

From a terminal:

```bash
python IncogLauncher.py
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The first run downloads the Ultraviolet, Scramjet, Epoxy, and BareMux browser files into `engines/`. Node is not used.

The hat icon in the corner returns to the homepage.
