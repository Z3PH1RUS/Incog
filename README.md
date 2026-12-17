# Incog

Incog is a local privacy web proxy. You type a URL, and Incog opens it through this computer so the destination sees this machine instead of your browser.

The usual engine is [Ultraviolet](https://github.com/titaniumnetwork-dev/Ultraviolet). [Scramjet](https://github.com/MercuryWorkshop/scramjet) is the other choice in Settings. Both use the Wisp tunnel in `launch.py`. This is not Tor.

## Run it

On Windows, double-click `SETUP.pyw` once, then `RUN.pyw`. SETUP installs Git. RUN keeps Incog in the notification area. Left-click or right-click the icon for Options and Launch. Options opens full screen: launch Incog, choose the browser, show the command window, update this folder, stop the proxy, or remove the tray icon. The command window is off unless you turn it on. After removing the icon, run `RUN.pyw` again to bring Incog back.

From a terminal:

```bash
python launch.py
```

Open [http://127.0.0.1:3000](http://127.0.0.1:3000). The first run downloads the Ultraviolet, Scramjet, Epoxy, and BareMux browser files into `engines/`. Node is not used.

The hat icon in the corner returns to the homepage.
