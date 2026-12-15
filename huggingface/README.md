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

This Space runs the full Incog Node process (UI + Ultraviolet + Scramjet + Wisp) in Docker. It is not a static GitHub Pages site.

**Open the app at the direct Space URL** (`https://<user>-<space>.hf.space`), not the huggingface.co embed. Incog sends COOP/COEP headers that the Hub iframe cannot host.

Free CPU Spaces sleep after idle time; the first request after that can take a minute.

Health check: `/health`
