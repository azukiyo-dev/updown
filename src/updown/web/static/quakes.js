// The earthquake markets: the count of the week, the ranges and the paper bots.

import { clock, day, el, plural, say } from "./dom.js";
import { botsPanel, journalPanel, live, problemsPanel, rangeTable } from "./ranges.js";

const STALE = 5 * 60; // seconds without a count

let bot = null;

export const quakes = {
  draw(state) {
    return live((paint) => parts(state, paint));
  },
};

function parts(state, paint) {
  return [
    el("div", { className: "duo" }, state.weeks.map((week) => weekPanel(week, state))),
    listed(state.quakes),
    botsPanel(state, bot, (id) => {
      bot = id;
      paint();
    }),
    journalPanel(state.journal),
    problemsPanel(state.problems),
  ];
}

function left(seconds) {
  const hours = Math.floor(seconds / 3600);
  if (hours >= 24) return `${plural(Math.floor(hours / 24), "day")} ${plural(hours % 24, "hour")}`;
  return hours ? plural(hours, "hour") : plural(Math.floor(seconds / 60), "minute");
}

function weekPanel(week, state) {
  const stale = week.age !== null && week.age > STALE;
  let news = `A usual week has ${week.average}.`;
  if (stale) news = `No new count for ${Math.round(week.age / 60)} minutes.`;
  if (week.count === null && !state.running) news = "Press Start to count them and follow the market.";
  return el("section", { className: "panel" },
    el("div", { className: "row" }, el("h2", {}, `Magnitude ${week.mag} and above`), el("span", { className: "muted" }, `${week.from} to ${week.to}, New York time`)),
    el("div", { className: "head" },
      el("div", {}, el("div", { className: "big" }, week.count === null ? "--" : week.count), el("p", { className: "muted" }, week.count === 1 ? "earthquake so far" : "earthquakes so far")),
      el("div", { className: "end" }, el("h1", {}, left(week.seconds_left)), el("p", { className: "muted" }, "left in the week")),
    ),
    el("p", { className: stale ? "reason" : "muted" }, news),
    week.ranges.length ? rangeTable(week.ranges, { chance: true }) : say("No market found for this week."),
    week.ranges.length
      ? el("p", { className: "muted about" }, "Estimate: a simple Poisson model, as if earthquakes came one by one. It says nothing about the open ranges at both ends, where it is too wrong.")
      : null,
  );
}

function listed(found) {
  const rows = found.map((quake) =>
    el("tr", {},
      el("td", { className: "muted" }, `${day(quake.time)}, ${clock(quake.time)}`),
      el("td", { className: "strong" }, `M${quake.mag.toFixed(1)}`),
      el("td", { className: "wrap" }, quake.place),
    ),
  );
  return el("section", { className: "panel" },
    el("h2", {}, "The earthquakes of the week"),
    rows.length ? el("table", { className: "lines" }, el("tbody", {}, rows)) : say("None counted yet."),
  );
}
