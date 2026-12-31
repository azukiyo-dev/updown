// What the pages about ranges share: their prices, the paper bots and what those did.

import { cents, clock, count, day, el, gain, money, percent, say } from "./dom.js";

const STATES = { dead: "Dead", certain: "Certain", likely: "Almost certain" };
const sideName = (side) => (side === "yes" ? "Yes" : "No");
const price = (value) => cents(value === null ? null : Math.round(value * 1000) / 1000);
const moment = (time) => `${day(time)}, ${clock(time)}`;

// A page that can draw itself again after a choice. `build(paint)` gives its parts.
// The keyboard stays where it was, also when new data comes every few seconds.
export function live(build) {
  const root = el("div", { className: "stack" });
  const paint = () => {
    const key = document.activeElement?.dataset?.key;
    root.replaceChildren(...build(paint).filter(Boolean));
    if (key) requestAnimationFrame(() => root.querySelector(`[data-key="${key}"]`)?.focus({ preventScroll: true }));
  };
  paint();
  return root;
}

// Keeps "72-73" on one line.
const whole = (text) => text.replace(/(\d)-(\d)/g, "$1\u2060-\u2060$2");

// A table with the names of its columns. A column is [name, class].
function table(columns, rows, body = {}) {
  const head = columns.map(([name, className]) => el("th", { className, scope: "col" }, name));
  return el("table", { className: "ranges" }, el("thead", {}, el("tr", {}, head)), el("tbody", body, rows));
}

// One line per range: what is known about it, and what each side costs now.
export function rangeTable(ranges, { holds = "", chance = false } = {}) {
  const columns = [["Range"], [""], ...(chance ? [["Estimate", "number"]] : []), ["Buy Yes", "number"], ["Buy No", "number"], ["Left to win", "number hide"]];
  const rows = ranges.map((range) =>
    el("tr", { className: range.state === "dead" ? "muted" : "" },
      el("td", {}, range.label),
      el("td", { className: range.state === "dead" ? "" : "strong" }, STATES[range.state] || (range.state === "holds" ? holds : "")),
      chance ? el("td", { className: "number" }, range.chance === null ? "--" : percent(range.chance)) : null,
      el("td", { className: "number" }, price(range.yes)),
      el("td", { className: "number" }, price(range.no)),
      el("td", { className: "number hide" }, range.left === null ? "" : price(range.left)),
    ),
  );
  return table(columns, rows);
}

function holdings(bot) {
  if (!bot.holds.length) return say(`${bot.name} holds nothing now.`);
  const columns = [["What it holds"], ["Side"], ["Paid", "number"], ["Shares", "number hide"], ["Cost", "number"]];
  const rows = bot.holds.map((held) =>
    el("tr", {},
      el("td", { className: "wrap" }, whole(held.what)),
      el("td", {}, sideName(held.side)),
      el("td", { className: "number" }, price(held.price)),
      el("td", { className: "number hide" }, count(Math.round(held.shares))),
      el("td", { className: "number" }, money(held.cost)),
    ),
  );
  return table(columns, rows);
}

export function botsPanel(state, chosen, onPick) {
  const total = (key) => state.bots.reduce((sum, bot) => sum + bot[key], 0);
  const facts = [
    ["Result of all the bots", gain(total("profit"))],
    ["Open buys", count(total("open"))],
    ["One buy", `${money(state.clip, 0)} at most`],
  ];
  if (state.requests) facts.push(["Rounds done", count(state.rounds)], ["Requests sent", count(state.requests)]);
  const columns = [["Bot"], ["What it does", "hide"], ["Money", "number hide"], ["Result", "number"], ["Won / lost", "number hide"], ["Open", "number"]];
  const rows = state.bots.map((bot) =>
    el("tr", { className: bot.id === chosen ? "chosen" : "", onclick: () => onPick(bot.id === chosen ? null : bot.id) },
      el("td", {}, el("button", { type: "button", className: "name", "data-key": `bot-${bot.id}`, ariaExpanded: String(bot.id === chosen) }, bot.name)),
      el("td", { className: "muted hide" }, bot.note),
      el("td", { className: "number hide" }, money(bot.money)),
      el("td", { className: "number strong" }, gain(bot.profit)),
      el("td", { className: "number hide" }, `${count(bot.won)} / ${count(bot.lost)}`),
      el("td", { className: "number" }, count(bot.open)),
    ),
  );
  const picked = state.bots.find((bot) => bot.id === chosen);
  return el("section", { className: "panel" },
    el("h2", {}, "Paper bots"),
    el("p", { className: "muted about" }, `Each one started with ${money(1000, 0)} of pretend money. No order is sent. Choose a bot to see what it holds.`),
    el("dl", { className: "facts spaced short" }, facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value)))),
    table(columns, rows, { className: "click" }),
    picked ? el("div", { className: "held" }, holdings(picked)) : null,
  );
}

export function journalPanel(lines) {
  const told = (line) => {
    const what = `${sideName(line.side)} on ${whole(line.what)}`;
    if (line.action === "buy") return ` bought ${what} at ${price(line.price)}`;
    const source = line.source === "usgs" ? ", on the count of USGS" : "";
    return `: ${what} ${line.won ? "won" : "lost"}${source}`;
  };
  const rows = lines.map((line) =>
    el("tr", {},
      el("td", { className: "muted" }, moment(line.time)),
      el("td", { className: "wrap" }, el("b", {}, line.bot), told(line)),
      el("td", { className: "number" }, line.action === "buy" ? `-${money(line.cost)}` : gain(line.profit)),
    ),
  );
  return el("section", { className: "panel" },
    el("h2", {}, "What the bots did"),
    rows.length ? el("table", { className: "lines" }, el("tbody", {}, rows)) : say("Nothing yet."),
  );
}

export function problemsPanel(problems) {
  if (!problems.length) return null;
  return el("section", { className: "panel" },
    el("h2", {}, "Problems"),
    problems.map((problem) => el("p", { className: "muted" }, `${clock(problem.time)}, ${problem.text}`)),
  );
}
