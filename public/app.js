import { normalizeInput, usableDestination } from "./lib/url.js";

const SETTINGS_KEY = "incog.settings.v1";
const HISTORY_KEY = "incog.history.v1";
const CLOAK_KEY = "incog.cloak.v1";
const MAX_HISTORY = 200;
const RECENT_LIMIT = 8;
const DEFAULT_TITLE = "Incog — private proxy";
const DEFAULT_ICON = "/favicon.png";

const DEFAULTS = {
  engine: "ultraviolet",
  theme: "dark",
  openLinks: "same",
  privacyMode: false,
  forceHttps: false,
  userAgent: "desktop",
  userAgentCustom: "",
  homepage: "",
  forgetMe: false,
  searchEngine: "duckduckgo",
  autoAboutBlank: false,
  autoCloak: false,
  cloakUrl: "",
};

const urlInput = document.getElementById("url-input");
const navForm = document.getElementById("nav-form");
const emptyState = document.getElementById("empty-state");
const browse = document.getElementById("browse");
const framesEl = document.getElementById("frames");
const progress = document.getElementById("progress");
const historyWrap = document.getElementById("history-wrap");
const historyList = document.getElementById("history");
const historyPage = document.getElementById("history-page");
const historyPageList = document.getElementById("history-page-list");
const historySearch = document.getElementById("history-search");
const historyCount = document.getElementById("history-count");
const historyEmpty = document.getElementById("history-empty");
let historyOpen = false;
const settingsPanel = document.getElementById("settings-panel");
const enginePill = document.getElementById("engine-pill");
const toast = document.getElementById("toast");
const uaCustomWrap = document.getElementById("ua-custom-wrap");
const tabStrip = document.getElementById("tab-strip");
const navBack = document.getElementById("nav-back");
const navReload = document.getElementById("nav-reload");
const cloakUrl = document.getElementById("setting-cloak-url");
const cloakStatus = document.getElementById("setting-cloak-status");
const blankGate = document.getElementById("blank-gate");
const tabIcon = document.getElementById("tab-icon");

let settings = loadSettings();
let memoryHistory = [];
let enginesReady = null;
let connection = null;
let scramjet = null;
const tabs = [];
let activeId = "";

function loadSettings() {
  try {
    const parsed = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
    const merged = { ...DEFAULTS, ...parsed };
    if (!parsed.searchPinned) merged.searchEngine = "duckduckgo";
    if (!("autoCloak" in parsed)) {
      try {
        if (JSON.parse(localStorage.getItem(CLOAK_KEY) || "null")?.title) merged.autoCloak = true;
      } catch {}
    }
    return merged;
  } catch {
    return { ...DEFAULTS };
  }
}

function saveSettings() {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
}

function resolvedTheme(pref = settings.theme) {
  if (pref === "system") {
    return matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  return pref === "light" ? "light" : "dark";
}

function applyTheme() {
  document.documentElement.dataset.theme = resolvedTheme();
  document.documentElement.dataset.themePref = settings.theme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute(
    "content",
    resolvedTheme() === "light" ? "#f3f3f3" : "#000000",
  );
}

function toastMsg(message) {
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastMsg._t);
  toastMsg._t = setTimeout(() => {
    toast.hidden = true;
  }, 2400);
}

function wispUrl() {
  return `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/wisp/`;
}

async function registerSW() {
  if (!navigator.serviceWorker) {
    throw new Error("This browser cannot register a service worker.");
  }
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  await navigator.serviceWorker.ready;
}

async function ensureTransport() {
  if (!connection) {
    connection = new window.BareMux.BareMuxConnection("/baremux/worker.js");
  }
  if ((await connection.getTransport()) !== "/epoxy/index.mjs") {
    await connection.setTransport("/epoxy/index.mjs", [{ wisp: wispUrl() }]);
  }
}

function openIdb(name, version) {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(name, version);
    request.onerror = () => reject(request.error);
    request.onsuccess = () => resolve(request.result);
    request.onupgradeneeded = () => {};
  });
}

function deleteIdb(name) {
  return new Promise((resolve) => {
    const request = indexedDB.deleteDatabase(name);
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      resolve();
    };
    request.onsuccess = finish;
    request.onerror = finish;
    request.onblocked = () => setTimeout(finish, 400);
    setTimeout(finish, 1500);
  });
}

async function resetScramjetDbIfBroken() {
  let stale = true;
  try {
    const db = await openIdb("$scramjet", 1);
    stale = !db.objectStoreNames.contains("config");
    db.close();
  } catch {
    stale = true;
  }
  if (!stale) return;
  await deleteIdb("$scramjet");
}

async function bootShared() {
  if (!enginesReady) {
    enginesReady = (async () => {
      await registerSW();
      await ensureTransport();
    })();
  }
  return enginesReady;
}

async function ensureScramjet() {
  await bootShared();
  if (scramjet) return;
  await resetScramjetDbIfBroken();
  const { ScramjetController } = window.$scramjetLoadController();
  scramjet = new ScramjetController({
    prefix: "/scramjet/",
    files: {
      wasm: "/scram/scramjet.wasm.wasm",
      all: "/scram/scramjet.all.js",
      sync: "/scram/scramjet.sync.js",
    },
  });
  await scramjet.init();
}

function historyEntry(item) {
  if (typeof item === "string") return { url: item, title: tabTitle(item), at: 0 };
  if (!item || typeof item.url !== "string") return null;
  return { url: item.url, title: item.title || tabTitle(item.url), at: Number(item.at) || 0 };
}

function readHistory() {
  if (settings.forgetMe) return memoryHistory;
  try {
    const parsed = JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed.map(historyEntry).filter(Boolean);
  } catch {
    return [];
  }
}

function writeHistory(items) {
  memoryHistory = items.slice(0, MAX_HISTORY);
  if (!settings.forgetMe) {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(memoryHistory));
  }
}

function remember(url) {
  const title = tabTitle(url);
  writeHistory([{ url, title, at: Date.now() }, ...readHistory().filter((item) => item.url !== url)]);
  renderHistory();
  if (historyOpen) renderHistoryPage();
}

function renderHistory() {
  const items = readHistory().slice(0, RECENT_LIMIT);
  historyList.replaceChildren();
  historyWrap.hidden = items.length === 0;
  for (const item of items) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = item.title && item.title !== item.url ? `${item.title} — ${item.url}` : item.url;
    button.addEventListener("click", () => openUrl(item.url, { fromChrome: true }));
    li.append(button);
    historyList.append(li);
  }
}

function historyDay(at) {
  if (!at) return "Earlier";
  const date = new Date(at);
  const start = (value) => new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime();
  const days = Math.round((start(new Date()) - start(date)) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return date.toLocaleDateString([], { weekday: "long" });
  return date.toLocaleDateString([], { month: "long", day: "numeric", year: "numeric" });
}

function historyHost(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function historyTime(at) {
  if (!at) return "";
  return new Date(at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function showHistoryPage() {
  historyOpen = true;
  historyPage.hidden = false;
  document.body.classList.add("is-browse", "is-history");
  document.body.classList.remove("is-welcome", "is-ntp");
  emptyState.hidden = true;
  browse.hidden = true;
  urlInput.value = "";
  renderHistoryPage();
  historySearch.focus();
}

function renderHistoryPage() {
  const query = historySearch.value.trim().toLowerCase();
  const items = readHistory().filter((item) => {
    if (!query) return true;
    return item.title.toLowerCase().includes(query) || item.url.toLowerCase().includes(query);
  });
  historyCount.textContent = items.length === 1 ? "1 page" : `${items.length} pages`;
  historyEmpty.hidden = items.length !== 0;
  historyPageList.replaceChildren();
  let day = "";
  for (const item of items) {
    const label = historyDay(item.at);
    if (label !== day) {
      day = label;
      const heading = document.createElement("h2");
      heading.className = "history-day";
      heading.textContent = label;
      historyPageList.append(heading);
    }
    const row = document.createElement("div");
    row.className = "history-row";
    const open = document.createElement("button");
    open.type = "button";
    open.className = "history-open";
    const mark = document.createElement("span");
    mark.className = "history-mark";
    mark.textContent = historyHost(item.url).slice(0, 1).toUpperCase() || "•";
    const copy = document.createElement("span");
    copy.className = "history-copy";
    const title = document.createElement("strong");
    title.textContent = item.title || historyHost(item.url);
    const address = document.createElement("span");
    address.textContent = item.url;
    copy.append(title, address);
    open.append(mark, copy);
    open.addEventListener("click", () => openUrl(item.url, { fromChrome: true }));
    const time = document.createElement("time");
    time.textContent = historyTime(item.at);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "history-remove";
    remove.setAttribute("aria-label", `Remove ${item.title || item.url}`);
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      writeHistory(readHistory().filter((entry) => entry.url !== item.url));
      renderHistory();
      renderHistoryPage();
    });
    row.append(open, time, remove);
    historyPageList.append(row);
  }
}

function activeTab() {
  return tabs.find((tab) => tab.id === activeId) || tabs[0];
}

function tabTitle(url) {
  if (!url) return "New tab";
  try {
    const parsed = new URL(url);
    if (parsed.hostname.includes("google.") && parsed.pathname === "/search") {
      return parsed.searchParams.get("q") || "Google";
    }
    if (parsed.hostname.includes("bing.") && parsed.pathname === "/search") {
      return parsed.searchParams.get("q") || "Edge";
    }
    if (parsed.hostname.includes("duckduckgo.")) {
      return parsed.searchParams.get("q") || "DuckDuckGo";
    }
    return parsed.hostname.replace(/^www\./, "") || parsed.href;
  } catch {
    return url;
  }
}

function renderTabs() {
  const existing = [...tabStrip.querySelectorAll("[data-tab-id]")];
  const addBtn = tabStrip.querySelector(".tab-new");
  if (existing.length === tabs.length && addBtn) {
    tabs.forEach((tab, index) => {
      const wrap = existing[index];
      wrap.dataset.tabId = tab.id;
      wrap.classList.toggle("is-active", tab.id === activeId);
      wrap.setAttribute("aria-selected", tab.id === activeId ? "true" : "false");
      wrap.title = tab.title;
      const label = wrap.querySelector(".tab-label");
      if (label) label.textContent = tab.title;
    });
    syncNavButtons();
    return;
  }

  tabStrip.replaceChildren();
  tabStrip.setAttribute("role", "tablist");
  for (const tab of tabs) {
    const wrap = document.createElement("div");
    wrap.className = `tab${tab.id === activeId ? " is-active" : ""}`;
    wrap.dataset.tabId = tab.id;
    wrap.setAttribute("role", "tab");
    wrap.setAttribute("aria-selected", tab.id === activeId ? "true" : "false");
    wrap.title = tab.title;
    const label = document.createElement("span");
    label.className = "tab-label";
    label.textContent = tab.title;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "tab-close";
    close.setAttribute("aria-label", `Close ${tab.title}`);
    close.textContent = "×";
    wrap.append(label, close);
    tabStrip.append(wrap);
  }
  const add = document.createElement("button");
  add.type = "button";
  add.className = "tab-new";
  add.title = "New tab";
  add.setAttribute("aria-label", "New tab");
  add.textContent = "+";
  tabStrip.append(add);
  syncNavButtons();
}

tabStrip.addEventListener("pointerdown", (event) => {
  if (event.button != null && event.button !== 0) return;
  const close = event.target.closest(".tab-close");
  if (close) {
    event.preventDefault();
    event.stopPropagation();
    const id = close.closest("[data-tab-id]")?.dataset.tabId;
    if (id) closeTab(id);
    return;
  }
  if (event.target.closest(".tab-new")) {
    event.preventDefault();
    openFreshTab();
    return;
  }
  const tabEl = event.target.closest("[data-tab-id]");
  if (tabEl?.dataset.tabId) selectTab(tabEl.dataset.tabId);
});

function syncNavButtons() {
  const tab = activeTab();
  navBack.disabled = !tab || !canGoBack(tab);
}

function canGoBack(tab) {
  if (tab.index > 0) return true;
  try {
    return Boolean(tab.url && tab.iframe.contentWindow?.history.length > 1);
  } catch {
    return false;
  }
}

function pageUrl(value) {
  return usableDestination(value, location.origin);
}

function isChromeTitle(value) {
  return String(value ?? "").trim() === DEFAULT_TITLE;
}

function keepChrome() {
  return tabs.some((tab) => tab.url) || tabs.length > 1;
}

function hasEntered() {
  try {
    return sessionStorage.getItem("incog.entered") === "1";
  } catch {
    return false;
  }
}

function markEntered() {
  try {
    sessionStorage.setItem("incog.entered", "1");
  } catch {}
}

function setBrowseMode(on) {
  historyOpen = false;
  historyPage.hidden = true;
  document.body.classList.remove("is-history");
  const ntp = !activeTab()?.url;
  const welcome = ntp && !hasEntered() && !tabs.some((tab) => tab.url);
  const chrome = !welcome && (Boolean(on) || ntp);
  document.body.classList.toggle("is-welcome", welcome);
  document.body.classList.toggle("is-browse", chrome);
  document.body.classList.toggle("is-ntp", Boolean(ntp) && !welcome);
  emptyState.hidden = chrome && !ntp;
  browse.hidden = !on || ntp;
  for (const tab of tabs) {
    tab.iframe.hidden = ntp || !on || tab.id !== activeId;
  }
}

function showActiveTab() {
  const tab = activeTab();
  if (!tab) return;
  urlInput.value = tab.url || "";
  setBrowseMode(keepChrome());
  const href = pageUrl(tab.url);
  if (href) {
    history.replaceState({ url: href }, "", `/?url=${encodeURIComponent(href)}`);
  } else {
    history.replaceState({}, "", "/");
  }
  syncNavButtons();
}

function makeIframe() {
  const iframe = document.createElement("iframe");
  iframe.title = "Proxied page";
  iframe.referrerPolicy = "no-referrer";
  iframe.allow = "fullscreen";
  iframe.allowFullscreen = true;
  iframe.hidden = true;
  iframe.src = "about:blank";
  iframe.addEventListener("load", () => onFrameLoad(iframe));
  framesEl.append(iframe);
  return iframe;
}

function openFreshTab() {
  createTab();
  showActiveTab();
}

function createTab({ focus = true } = {}) {
  const tab = {
    id: crypto.randomUUID(),
    title: "New tab",
    url: "",
    stack: [],
    index: -1,
    iframe: makeIframe(),
    scramjetFrame: null,
  };
  tabs.push(tab);
  if (focus) {
    activeId = tab.id;
    urlInput.value = "";
    setBrowseMode(keepChrome());
    urlInput.focus();
  }
  renderTabs();
  return tab;
}

function selectTab(id) {
  const tab = tabs.find((item) => item.id === id);
  if (!tab) return;
  activeId = tab.id;
  showActiveTab();
  renderTabs();
}

function closeTab(id) {
  const index = tabs.findIndex((tab) => tab.id === id);
  if (index < 0) return;
  const [removed] = tabs.splice(index, 1);
  removed.iframe.remove();
  if (!tabs.length) createTab();
  if (activeId === id) {
    const next = tabs[Math.max(0, index - 1)];
    activeId = next.id;
  }
  showActiveTab();
  renderTabs();
}

function decodeFrameUrl(iframe, tab) {
  try {
    const fromFrame = pageUrl(tab?.scramjetFrame?.url?.href || tab?.scramjetFrame?.url);
    if (fromFrame) return fromFrame;
    const loc = iframe.contentWindow.location;
    const path = `${loc.pathname}${loc.search}`;
    const uvPrefix = window.__uv$config?.prefix;
    if (uvPrefix && path.startsWith(uvPrefix)) {
      return pageUrl(window.__uv$config.decodeUrl(path.slice(uvPrefix.length)));
    }
  } catch {}
  return "";
}

function onFrameLoad(iframe) {
  const tab = tabs.find((item) => item.iframe === iframe);
  if (!tab) return;
  progress.hidden = true;
  const decoded = decodeFrameUrl(iframe, tab);
  if (decoded) {
    tab.url = decoded;
    tab.title = tabTitle(decoded);
    if (tab.id === activeId) urlInput.value = decoded;
  } else if (pageUrl(tab.url)) {
    tab.title = tabTitle(tab.url);
  }
  try {
    const pageTitle = iframe.contentDocument?.title?.trim();
    if (pageTitle && !isChromeTitle(pageTitle)) tab.title = pageTitle.slice(0, 48);
  } catch {}
  if (tab.id === activeId) renderTabs();
}

function encodeUv(url) {
  return `${window.__uv$config.prefix}${window.__uv$config.encodeUrl(url)}`;
}

async function navigateTab(tab, url, { record = true } = {}) {
  tab.url = url;
  tab.title = tabTitle(url);
  markEntered();
  setBrowseMode(true);
  progress.hidden = false;
  if (record) {
    tab.stack = tab.stack.slice(0, tab.index + 1);
    tab.stack.push(url);
    tab.index = tab.stack.length - 1;
  }
  renderTabs();
  if (settings.engine === "scramjet") {
    await ensureScramjet();
    if (!tab.scramjetFrame) {
      tab.scramjetFrame = scramjet.createFrame(tab.iframe);
      tab.scramjetFrame.addEventListener("urlchange", (event) => {
        const href = pageUrl(event.url?.href || event.url);
        if (!href) return;
        tab.url = href;
        tab.title = tabTitle(href);
        if (tab.id !== activeId) return;
        urlInput.value = href;
        history.replaceState({ url: href }, "", `/?url=${encodeURIComponent(href)}`);
        renderTabs();
      });
    }
    tab.scramjetFrame.go(url);
    return;
  }
  await bootShared();
  tab.iframe.src = encodeUv(url);
}

async function openUrl(raw, { push = true, fromChrome = false } = {}) {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed || isChromeTitle(trimmed)) return;
  let url;
  try {
    url = normalizeInput(trimmed, {
      forceHttps: settings.forceHttps,
      privacy: settings.privacyMode,
      searchEngine: settings.searchEngine,
    });
  } catch (error) {
    toastMsg(error.message);
    return;
  }
  if (!url) {
    navForm.classList.remove("shake");
    void navForm.offsetWidth;
    navForm.classList.add("shake");
    return;
  }
  try {
    const parsed = new URL(url);
    if (
      parsed.origin === location.origin &&
      (parsed.pathname === "/" || parsed.searchParams.has("url"))
    ) {
      return;
    }
  } catch {
    return;
  }

  if (fromChrome && settings.openLinks === "new") {
    createTab();
  }

  const tab = activeTab();
  urlInput.value = url;
  remember(url);
  const next = `/?url=${encodeURIComponent(url)}`;
  if (push) history.pushState({ url }, "", next);
  else history.replaceState({ url }, "", next);

  try {
    await navigateTab(tab, url);
  } catch (error) {
    progress.hidden = true;
    toastMsg(error.message || "Could not start the proxy engine.");
  }
}

function goHome({ push = true } = {}) {
  const tab = activeTab();
  if (tab) {
    tab.url = "";
    tab.title = "New tab";
    tab.stack = [];
    tab.index = -1;
    tab.iframe.src = "about:blank";
  }
  progress.hidden = true;
  urlInput.value = "";
  setBrowseMode(keepChrome());
  renderTabs();
  if (push) history.pushState({}, "", "/");
  urlInput.focus();
}

async function goBack() {
  const tab = activeTab();
  if (!tab) return;
  try {
    if (tab.iframe.contentWindow?.history.length > 1) {
      tab.iframe.contentWindow.history.back();
      if (tab.index > 0) {
        tab.index -= 1;
        tab.url = tab.stack[tab.index] || tab.url;
        tab.title = tabTitle(tab.url);
        urlInput.value = tab.url;
      }
      renderTabs();
      return;
    }
  } catch {}
  if (tab.index > 0) {
    tab.index -= 1;
    const url = tab.stack[tab.index];
    urlInput.value = url;
    await navigateTab(tab, url, { record: false });
  }
}

async function reloadTab() {
  const tab = activeTab();
  if (!tab?.url) return;
  progress.hidden = false;
  try {
    tab.iframe.contentWindow.location.reload();
  } catch {
    await navigateTab(tab, tab.url, { record: false });
  }
}

function syncSettingsUi() {
  document.querySelector(`input[name="engine"][value="${settings.engine}"]`).checked = true;
  document.getElementById("setting-search").value = SEARCH_OR_DEFAULT(settings.searchEngine);
  document.getElementById("setting-theme").value = settings.theme;
  document.getElementById("setting-links").value = settings.openLinks;
  document.getElementById("setting-https").checked = settings.forceHttps;
  document.getElementById("setting-privacy").checked = settings.privacyMode;
  document.getElementById("setting-ua").value = settings.userAgent;
  document.getElementById("setting-ua-custom").value = settings.userAgentCustom;
  document.getElementById("setting-home").value = settings.homepage;
  document.getElementById("setting-forget").checked = settings.forgetMe;
  document.getElementById("setting-auto-blank").checked = settings.autoAboutBlank;
  document.getElementById("setting-auto-cloak").checked = settings.autoCloak;
  cloakUrl.value = settings.cloakUrl;
  uaCustomWrap.hidden = settings.userAgent !== "custom";
  enginePill.textContent = settings.engine === "scramjet" ? "Scramjet" : "Ultraviolet";
}

function SEARCH_OR_DEFAULT(value) {
  return ["google", "edge", "duckduckgo"].includes(value) ? value : "duckduckgo";
}

function setSettingsOpen(open) {
  settingsPanel.hidden = !open;
  document.body.classList.toggle("settings-open", open);
  if (open) {
    setMenuOpen(false);
    document.getElementById("setting-search").focus();
  }
}

function applyCloakTo(doc, { title, icon }) {
  if (!doc) return;
  doc.title = title;
  let link = doc.querySelector("link[rel='icon'], link[rel='shortcut icon']");
  if (!link) {
    link = doc.createElement("link");
    link.rel = "icon";
    doc.head?.append(link);
  }
  link.href = icon;
}

function applyCloak(meta) {
  const payload = {
    title: meta.title || DEFAULT_TITLE,
    icon: meta.icon || DEFAULT_ICON,
  };
  applyCloakTo(document, payload);
  if (tabIcon) {
    tabIcon.href = payload.icon;
    tabIcon.type = payload.icon.startsWith("data:")
      ? ""
      : payload.icon.includes(".png")
        ? "image/png"
        : "image/svg+xml";
  }
  try {
    if (window.parent !== window) applyCloakTo(window.parent.document, payload);
  } catch {}
}

function loadCloak() {
  try {
    const stored = JSON.parse(localStorage.getItem(CLOAK_KEY) || "null");
    if (stored?.title) applyCloak(stored);
    return stored;
  } catch {
    return null;
  }
}

function saveCloak(meta) {
  localStorage.setItem(CLOAK_KEY, JSON.stringify(meta));
  applyCloak(meta);
}

function resetCloak() {
  localStorage.removeItem(CLOAK_KEY);
  settings.cloakUrl = "";
  saveSettings();
  cloakUrl.value = "";
  if (cloakStatus) cloakStatus.textContent = "";
  applyCloak({ title: DEFAULT_TITLE, icon: DEFAULT_ICON });
}

async function cloakFromUrl(raw, { quiet = false } = {}) {
  const value = String(raw || "").trim();
  if (!value) {
    if (cloakStatus) cloakStatus.textContent = "Enter a site to copy.";
    return false;
  }
  if (cloakStatus) cloakStatus.textContent = "Copying name and icon…";
  try {
    const res = await fetch(`/api/cloak?url=${encodeURIComponent(value)}`);
    const body = await res.json();
    if (!res.ok || !body.ok) throw new Error(body.error || "Could not copy that site.");
    settings.cloakUrl = value;
    saveSettings();
    saveCloak({ title: body.title, icon: body.icon || DEFAULT_ICON });
    if (cloakStatus) cloakStatus.textContent = `Tab is now ${body.title}`;
    if (!quiet) toastMsg(`Tab is now ${body.title}`);
    return true;
  } catch (error) {
    if (cloakStatus) cloakStatus.textContent = error.message;
    if (!quiet) toastMsg(error.message);
    return false;
  }
}

async function maybeAutoCloak() {
  if (!settings.autoCloak) return;
  loadCloak();
  if (settings.cloakUrl) await cloakFromUrl(settings.cloakUrl, { quiet: true });
}

function inEmbeddedFrame() {
  try {
    return window !== window.top;
  } catch {
    return true;
  }
}

function setBlankGate(open) {
  if (!blankGate) return;
  blankGate.hidden = !open;
}

function paintAboutBlank(win, { title, icon, src }) {
  const doc = win.document;
  doc.open();
  doc.write(
    `<!DOCTYPE html><html><head><meta charset="utf-8"><title>${escapeHtml(title)}</title><link rel="icon" href="${escapeAttr(icon)}"><style>html,body,iframe{margin:0;height:100%;width:100%;border:0;background:#000}</style></head><body></body></html>`,
  );
  doc.close();
  const frame = doc.createElement("iframe");
  frame.src = src;
  frame.setAttribute("allow", "fullscreen");
  frame.style.cssText = "border:0;width:100%;height:100%";
  doc.body.append(frame);
}

function openAboutBlank({ quiet = false } = {}) {
  if (inEmbeddedFrame()) {
    if (!quiet) toastMsg("Already inside about:blank.");
    return null;
  }
  const popup = window.open("about:blank", "_blank");
  if (!popup) {
    if (!quiet) toastMsg("Allow popups to open about:blank.");
    return null;
  }
  setBlankGate(false);
  const cloak = (() => {
    try {
      return JSON.parse(localStorage.getItem(CLOAK_KEY) || "null");
    } catch {
      return null;
    }
  })();
  const payload = {
    title: cloak?.title || "about:blank",
    icon: cloak?.icon || DEFAULT_ICON,
    src: location.href,
  };
  const fill = () => {
    try {
      if (!popup.document.querySelector("iframe")) paintAboutBlank(popup, payload);
    } catch {}
  };
  fill();
  popup.addEventListener("load", fill);
  setTimeout(fill, 50);
  setTimeout(fill, 250);
  return popup;
}

function maybeAutoAboutBlank() {
  if (!settings.autoAboutBlank || inEmbeddedFrame()) return;
  if (!openAboutBlank({ quiet: true })) setBlankGate(true);
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/'/g, "&#39;");
}

async function clearSession({ keepSettings = true } = {}) {
  writeHistory([]);
  renderHistory();
  sessionStorage.clear();
  if (caches?.keys) {
    const keys = await caches.keys();
    await Promise.all(keys.map((key) => caches.delete(key)));
  }
  for (const tab of [...tabs]) tab.iframe.remove();
  tabs.length = 0;
  createTab();
  goHome({ push: false });
  if (!keepSettings) localStorage.removeItem(SETTINGS_KEY);
  toastMsg("Session cleared");
}

navForm.addEventListener("submit", (event) => {
  event.preventDefault();
  openUrl(urlInput.value);
});

document.getElementById("brand").addEventListener("click", (event) => {
  event.preventDefault();
  goHome();
});

document.getElementById("new-tab").addEventListener("click", () => {
  openFreshTab();
});

document.getElementById("clear-session").addEventListener("click", () => {
  clearSession();
});

document.getElementById("shortcuts").addEventListener("click", (event) => {
  const shortcut = event.target.closest("[data-url]");
  if (!shortcut) return;
  openUrl(shortcut.dataset.url);
});

document.getElementById("discord-link").addEventListener("click", () => {
  openUrl("https://discord.gg/wsy7neGY2");
});

const menuButton = document.getElementById("browser-menu");
const menuPanel = document.getElementById("browser-menu-panel");
const zoomLabel = document.getElementById("zoom-label");
let pageZoom = 1;

function setMenuOpen(open) {
  menuPanel.hidden = !open;
  menuButton.setAttribute("aria-expanded", String(open));
}

function applyPageZoom() {
  document.documentElement.style.setProperty("--page-zoom", String(pageZoom));
  zoomLabel.textContent = `${Math.round(pageZoom * 100)}%`;
}

function setPageZoom(next) {
  pageZoom = Math.min(2, Math.max(0.5, Math.round(next * 10) / 10));
  applyPageZoom();
}

function toggleFullscreen() {
  if (document.fullscreenElement) {
    document.exitFullscreen();
    return;
  }
  const frame = activeTab()?.url ? activeTab().iframe : null;
  if (!frame) {
    toastMsg("Open a page to show it full screen.");
    return;
  }
  frame.requestFullscreen().catch(() => {
    toastMsg("Full screen was blocked.");
  });
}

function openNewWindow() {
  window.open("/", "_blank", "noopener");
}

menuButton.addEventListener("click", () => {
  setMenuOpen(menuPanel.hidden);
});

menuPanel.addEventListener("click", (event) => {
  const action = event.target.closest("[data-action]")?.dataset.action;
  if (!action) return;
  if (action === "new-tab") openFreshTab();
  else if (action === "new-window") openNewWindow();
  else if (action === "zoom-out") setPageZoom(pageZoom - 0.1);
  else if (action === "zoom-in") setPageZoom(pageZoom + 0.1);
  else if (action === "zoom-reset") setPageZoom(1);
  else if (action === "fullscreen") toggleFullscreen();
  else if (action === "history") showHistoryPage();
  else if (action === "clear-data") clearSession();
  else if (action === "settings") setSettingsOpen(true);
  if (!action.startsWith("zoom")) setMenuOpen(false);
});

document.addEventListener("click", (event) => {
  if (!menuPanel.hidden && !event.target.closest(".menu-wrap")) setMenuOpen(false);
});

function clearHistory() {
  writeHistory([]);
  renderHistory();
  if (historyOpen) renderHistoryPage();
}

document.getElementById("clear-history").addEventListener("click", clearHistory);
document.getElementById("history-clear").addEventListener("click", clearHistory);
historySearch.addEventListener("input", () => {
  if (historyOpen) renderHistoryPage();
});

document.getElementById("clear-cache").addEventListener("click", () => {
  clearSession();
});

document.getElementById("settings-close").addEventListener("click", () => setSettingsOpen(false));
document.getElementById("setting-about-blank").addEventListener("click", () => openAboutBlank());
document.getElementById("setting-cloak-apply").addEventListener("click", () => cloakFromUrl(cloakUrl.value));
document.getElementById("setting-cloak-reset").addEventListener("click", () => {
  resetCloak();
  toastMsg("Tab name and icon restored");
});
document.getElementById("blank-gate-go").addEventListener("click", () => {
  if (!openAboutBlank()) toastMsg("Allow popups to open about:blank.");
});
document.getElementById("blank-gate-dismiss").addEventListener("click", () => setBlankGate(false));
navBack.addEventListener("click", () => {
  goBack();
});
navReload.addEventListener("click", () => {
  reloadTab();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    setMenuOpen(false);
    setSettingsOpen(false);
    setBlankGate(false);
    if (!document.fullscreenElement && historyOpen) showActiveTab();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "h") {
    event.preventDefault();
    setMenuOpen(false);
    showHistoryPage();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "n") {
    event.preventDefault();
    openNewWindow();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "t") {
    event.preventDefault();
    openFreshTab();
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "w" && tabs.length) {
    event.preventDefault();
    closeTab(activeId);
  }
});

document.getElementById("theme-toggle").addEventListener("click", () => {
  const order = ["dark", "light", "system"];
  settings.theme = order[(order.indexOf(settings.theme) + 1) % order.length];
  saveSettings();
  applyTheme();
  syncSettingsUi();
});

for (const radio of document.querySelectorAll('input[name="engine"]')) {
  radio.addEventListener("change", async () => {
    settings.engine = radio.value;
    saveSettings();
    syncSettingsUi();
    const tab = activeTab();
    if (tab?.url) await navigateTab(tab, tab.url, { record: false });
  });
}

document.getElementById("setting-search").addEventListener("change", (event) => {
  settings.searchEngine = event.target.value;
  settings.searchPinned = true;
  saveSettings();
});
document.getElementById("setting-theme").addEventListener("change", (event) => {
  settings.theme = event.target.value;
  saveSettings();
  applyTheme();
});
document.getElementById("setting-links").addEventListener("change", (event) => {
  settings.openLinks = event.target.value;
  saveSettings();
});
document.getElementById("setting-https").addEventListener("change", (event) => {
  settings.forceHttps = event.target.checked;
  saveSettings();
});
document.getElementById("setting-privacy").addEventListener("change", (event) => {
  settings.privacyMode = event.target.checked;
  saveSettings();
});
document.getElementById("setting-ua").addEventListener("change", (event) => {
  settings.userAgent = event.target.value;
  uaCustomWrap.hidden = settings.userAgent !== "custom";
  saveSettings();
});
document.getElementById("setting-ua-custom").addEventListener("input", (event) => {
  settings.userAgentCustom = event.target.value;
  saveSettings();
});
document.getElementById("setting-home").addEventListener("change", (event) => {
  settings.homepage = event.target.value.trim();
  saveSettings();
});
document.getElementById("setting-forget").addEventListener("change", (event) => {
  settings.forgetMe = event.target.checked;
  if (settings.forgetMe) localStorage.removeItem(HISTORY_KEY);
  saveSettings();
  renderHistory();
  if (historyOpen) renderHistoryPage();
});
document.getElementById("setting-auto-blank").addEventListener("change", (event) => {
  settings.autoAboutBlank = event.target.checked;
  saveSettings();
});
document.getElementById("setting-auto-cloak").addEventListener("change", (event) => {
  settings.autoCloak = event.target.checked;
  saveSettings();
  if (settings.autoCloak) maybeAutoCloak();
  else applyCloak({ title: DEFAULT_TITLE, icon: DEFAULT_ICON });
});
document.getElementById("setting-cloak-url").addEventListener("change", (event) => {
  settings.cloakUrl = event.target.value.trim();
  saveSettings();
});
document.getElementById("setting-cloak-url").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    cloakFromUrl(cloakUrl.value);
  }
});

window.addEventListener("popstate", (event) => {
  const url = event.state?.url || new URLSearchParams(location.search).get("url");
  if (url) openUrl(url, { push: false });
  else goHome({ push: false });
});

window.addEventListener("pagehide", () => {
  if (settings.forgetMe) localStorage.removeItem(HISTORY_KEY);
});

matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
  if (settings.theme === "system") applyTheme();
});

applyTheme();
syncSettingsUi();
renderHistory();
createTab();

const bootUrl = new URLSearchParams(location.search).get("url") || settings.homepage;
if (bootUrl && !isChromeTitle(bootUrl)) {
  openUrl(bootUrl, { push: false });
} else {
  urlInput.focus();
}

maybeAutoCloak().finally(() => {
  maybeAutoAboutBlank();
});
