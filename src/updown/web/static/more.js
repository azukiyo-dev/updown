// The extra pages. Each one is a service that works in the background once it is started.

import { ask, clock, el, say, tabs } from "./dom.js";
import { quakes } from "./quakes.js";
import { queue } from "./queue.js";
import { rewards } from "./rewards.js";
import { smart } from "./smart.js";
import { weather } from "./weather.js";

// Each view gives `draw(state, path, act)`, the content of the page. `query(path)` is optional:
// what to add to the address when it asks for its data.
const VIEWS = { weather, quakes, rewards, smart, queue };
const LOOK = 5000;

let last = "weather";

export function more(page, about, [name = last, ...path]) {
  if (!VIEWS[name]) name = last;
  last = name;
  const view = VIEWS[name];
  const top = el("div", { className: "picks" });
  const place = el("div", { className: "stack" });
  const head = el("section", { className: "panel intro" });
  page.append(top, head, place);
  let timer = 0;
  let gone = false;

  function drawTop(state) {
    top.replaceChildren(
      tabs(about.more.map((s) => [s.name, s.title]), name, (value) => (location.hash = `#more/${value}`), "Extra pages"),
      el("p", { className: "muted aside" }, state.demo === "recording" ? "Recorded markets of the demo" : state.demo ? "Example data, invented for the demo" : state.updated ? `Updated at ${clock(state.updated)}` : ""),
    );
    head.replaceChildren(
      el("div", {}, el("h1", {}, state.title), el("p", { className: "muted about" }, state.about), el("p", { className: "reason", role: "status" }, state.problem)),
      state.demo ? "" : el("button", { type: "button", className: state.running ? "" : "main", onclick: () => act({ action: state.running ? "stop" : "start" }) }, state.running ? "Stop" : "Start"),
    );
  }

  async function act(data) {
    const told = await ask(`more/${name}`, data);
    await look();
    return told;
  }

  async function look() {
    clearTimeout(timer);
    try {
      const query = view.query ? view.query(path) : "";
      const state = await ask(`more/${name}${query && `?${query}`}`);
      if (gone) return;
      drawTop(state);
      // Do not take a field away from someone who is typing in it.
      const typing = document.activeElement?.matches("input, select") && place.contains(document.activeElement);
      if (!typing) place.replaceChildren(...[view.draw(state, path, act)].flat().filter(Boolean));
    } catch (problem) {
      if (!gone) place.replaceChildren(el("section", { className: "panel" }, say(problem.message)));
    }
    if (!gone) timer = setTimeout(look, LOOK);
  }

  look();
  return () => {
    gone = true;
    clearTimeout(timer);
  };
}
