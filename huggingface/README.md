---
title: Incog
emoji: 🕶️
colorFrom: gray
colorTo: black
sdk: docker
app_port: 3000
pinned: false
license: mit
short_description: Private Ultraviolet + Scramjet web proxy
fullWidth: true
---

# Incog on Hugging Face

**Docker Spaces require a paid Hugging Face plan (PRO / Team).** A free account cannot create this Space. For $0 hosting use [Render](https://dashboard.render.com/) with a native Node web service instead (see the GitHub README).

This Space, on a paid plan, runs the full Incog Node process (UI + Ultraviolet + Scramjet + Wisp) in Docker. It is not a static GitHub Pages site.

**Open the app at the direct Space URL** (`https://<user>-<space>.hf.space`), not the huggingface.co embed. Incog sends COOP/COEP headers that the Hub iframe cannot host.

Free CPU Spaces sleep after idle time; the first request after that can take a minute.

Health check: `/health`
