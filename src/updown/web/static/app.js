// The frame around the pages: menu, theme, and which page is shown.

import { ask, day, el, plural, say } from "./dom.js";
import { bots } from "./bots.js";
import { markets } from "./markets.js";
import { more } from "./more.js";
import { strategies } from "./strategies.js";
import { wallets } from "./wallets.js";

const PAGES = { markets, strategies, bots, wallets, more };
const page = document.getElementById("page");
const status = document.getElementById("status");
const themeButton = document.getElementById("theme");
let leave = null;
let about = null;

function setTheme(name) {
  document.documentElement.dataset.theme = name;
  themeButton.textContent = name === "dark" ? "Light" : "Dark";
}

const saved = localStorage.getItem("updown-theme");
setTheme(saved || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"));
themeButton.addEventListener("click", () => {
  const name = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("updown-theme", name);
  setTheme(name);
});

export function tellStatus(now) {
  if (!about) return;
  if (about.demo) status.textContent = `Demo, replay of ${day(now.time)}`;
  else status.textContent = now.recording ? `Recording ${plural(now.recording, "market")}` : "Not recording";
}

async function show() {
  const [name, ...rest] = decodeURIComponent(location.hash.slice(1) || "markets").split("/");
  const open = PAGES[name] || markets;
  for (const link of document.querySelectorAll("nav a")) {
    link.toggleAttribute("aria-current", link.hash === `#${PAGES[name] ? name : "markets"}`);
  }
  if (leave) leave();
  leave = null;
  page.replaceChildren();
  try {
    if (!about) {
      about = await ask("about");
      tellStatus(about);
    }
    leave = open(page, about, rest) || null;
  } catch (problem) {
    page.replaceChildren(el("section", { className: "panel" }, say(problem.message)));
  }
}

addEventListener("hashchange", show);
show();
