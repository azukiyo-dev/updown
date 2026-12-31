// The temperature markets: the stations, the ranges of each city and the paper bots.

import { el, say } from "./dom.js";
import { botsPanel, journalPanel, live, problemsPanel, rangeTable } from "./ranges.js";

const STALE = 40 * 60; // seconds without a new report
const TITLES = { highest: "Highest temperature", lowest: "Lowest temperature" };
const HOLDS = { highest: "High so far", lowest: "Low so far" };
const FROM = { highest: "17:00", lowest: "12:00" };

let city = "nyc";
let asked = null; // the city of the address, taken once
let bot = null;

const degrees = (value, unit) => (value === null ? "--" : `${Math.round(value * 10) / 10}°${unit}`);

export const weather = {
  draw(state, path) {
    if (path[0] && path[0] !== asked) city = asked = path[0];
    return live((paint) => parts(state, paint));
  },
};

function parts(state, paint) {
  const chosen = state.cities.find((c) => c.id === city) || state.cities[0];
  const pick = (id) => {
    city = id;
    paint();
  };
  const list = el("section", { className: "panel list places" },
    el("h2", {}, "High so far"),
    state.cities.map((c) =>
      el("button", { type: "button", className: c === chosen ? "option on" : "option", ariaPressed: String(c === chosen), "data-key": `city-${c.id}`, onclick: () => pick(c.id) },
        el("span", {}, c.name),
        el("b", {}, degrees(c.high, c.unit)),
      ),
    ),
  );
  return [
    el("div", { className: "bench" }, list, el("div", { className: "stack" }, station(chosen, state), markets(chosen))),
    botsPanel(state, bot, (id) => {
      bot = id;
      paint();
    }),
    journalPanel(state.journal),
    problemsPanel(state.problems),
  ];
}

function station(c, state) {
  const figure = (value, text) => el("div", {}, el("div", { className: "big mid" }, degrees(value, c.unit)), el("p", { className: "muted" }, text));
  const low = c.markets.some((m) => m.kind === "lowest");
  const stale = c.age !== null && c.age > STALE;
  let news = c.reports ? `${c.reports} reports today` : "No report yet today";
  if (stale) news = `No new report for ${Math.round(c.age / 60)} minutes`;
  if (!c.reports && !state.running && !state.demo) news = "Press Start to follow the stations and the markets.";
  return el("section", { className: "panel" },
    el("div", { className: "row" }, el("h2", {}, c.name), el("span", { className: "muted" }, `${c.day}, ${c.time} there`)),
    el("div", { className: "head" },
      figure(c.high, "highest so far"),
      low ? figure(c.low, "lowest so far") : null,
      el("div", { className: "end" }, el("h1", {}, degrees(c.now, c.unit)), el("p", { className: "muted" }, c.last ? `at ${c.last}, station ${c.station}` : `station ${c.station}`)),
    ),
    el("p", { className: stale ? "reason" : "muted" }, news),
  );
}

function markets(c) {
  if (!c.markets.length) return el("section", { className: "panel" }, say(c.reports ? "No market found for today." : "No market yet."));
  return c.markets.map((m) => market(m, c));
}

function market(m, c) {
  const way = m.kind === "highest" ? "above" : "below";
  return el("section", { className: "panel" },
    el("h2", {}, TITLES[m.kind]),
    rangeTable(m.ranges, { holds: HOLDS[m.kind] }),
    el("p", { className: "muted about" },
      `Dead: the station is already ${way} it, with ${c.margin}°${c.unit} to spare after rounding. ` +
        `Almost certain: the range of today's ${m.kind === "highest" ? "high" : "low"}, from ${FROM[m.kind]} there.`,
    ),
  );
}
