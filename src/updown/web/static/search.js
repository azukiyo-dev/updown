// Search many settings at once, and show whether a result is luck.

import { bars } from "./charts.js";
import { ask, count, el, gain, plural, say } from "./dom.js";
import { sections } from "./sections.js";

const SIZES = ["stake", "shares", "money"]; // the same as in search/space.py
const POLL = 1000; // milliseconds between two looks at a running search
const SHOWN = 8; // results, before asking for more

// The panel of the search. `picked` gives the strategy chosen on the page, `request` what
// to search, `onPick` receives a result that was clicked and `onState` what is running.
export function finder({ about, memory, picked, request, onPick, onState }) {
  let state = { running: false, search: null };
  let timer = null;
  let gone = false;
  let shown = "";
  let limit = SHOWN;

  const tries = el("input", { type: "number", min: 1, max: 200000, value: memory.tries, ariaLabel: "Combinations to try", onchange: (e) => (memory.tries = Number(e.target.value) || 500) });
  const button = el("button", { type: "submit" }, "Search");
  const form = el("form", { className: "tries", noValidate: true, onsubmit: (e) => { e.preventDefault(); start(); } },
    el("label", {}, el("span", {}, "Tries"), tries), button);
  const intro = el("p", { className: "muted about" });
  const problem = el("p", { className: "reason" });
  const status = el("div", { className: "progress" });
  const results = el("div", {});
  const chooser = el("details", { className: "vary" });
  let chosenShown = "";
  const node = el("section", { className: "panel finder" }, el("div", { className: "row flush" }, el("h2", {}, "Search good settings"), form), intro, chooser, problem, status, results);

  // Which settings the search varies. Without a choice of the user: every one but the size
  // of the orders, and of those in a section only the ones that are turned on.
  function drawChooser() {
    const strategy = picked();
    const every = strategy.settings.filter((s) => !SIZES.includes(s.key));
    const main = every.filter((s) => !s.section || memory.values[s.key] !== s.value);
    const custom = memory.vary[strategy.id];
    const chosen = custom ?? new Set((main.length ? main : every).map((s) => s.key));
    const now = () => JSON.stringify([strategy.id, [...chosen], Boolean(memory.vary[strategy.id])]);
    if (now() === chosenShown) return;
    const title = el("summary", {});
    const tell = () => (title.textContent = `Settings to vary: ${chosen.size} of ${strategy.settings.length}`);
    const reset = el("button", { type: "button", className: "quiet", hidden: !custom, onclick: () => { delete memory.vary[strategy.id]; drawChooser(); } }, "Back to the usual ones");
    const tick = (s) =>
      el("label", { className: "tick" },
        el("input", {
          type: "checkbox",
          checked: chosen.has(s.key),
          onchange: (e) => {
            if (e.target.checked) chosen.add(s.key);
            else chosen.delete(s.key);
            memory.vary[strategy.id] = chosen;
            reset.hidden = false;
            chosenShown = now();
            tell();
          },
        }),
        s.label);
    tell();
    chooser.replaceChildren(title, el("div", { className: "ticks" }, sections(strategy.settings, tick, {
      count: (s) => chosen.has(s.key),
      word: "chosen",
      open: (memory.open[`vary/${strategy.id}`] ??= new Set()),
    })), reset);
    chosenShown = now();
  }

  async function refresh(body) {
    clearTimeout(timer);
    try {
      state = await ask("search", body);
      problem.textContent = state.search?.problem || "";
    } catch (error) {
      problem.textContent = error.message;
    }
    if (gone) return;
    draw();
    onState(state);
    if (state.running) timer = setTimeout(refresh, POLL);
  }

  function start() {
    const wanted = request();
    if (!wanted) return;
    limit = SHOWN;
    button.disabled = true;
    const vary = memory.vary[picked().id];
    refresh({ action: "start", ...wanted, tries: memory.tries, vary: vary && [...vary] });
  }

  function draw() {
    const can = request();
    intro.textContent = !can && memory.series
      ? `${picked().name} does not play these markets.`
      : `Tries many settings of ${picked().name} around the ones in the form. The last 30% of the markets are kept apart to check what was found.`;
    button.disabled = state.running || !can;
    drawChooser();
    const found = state.search;
    if (!found) return;
    status.replaceChildren(...progress(found));
    const now = JSON.stringify([found.rows, limit]);
    if (now !== shown) results.replaceChildren(...table(found));
    shown = now;
  }

  function progress(found) {
    const market = `${found.name} on ${found.asset.toUpperCase()} ${found.minutes} min`;
    const tried = [`${count(found.done)} of ${count(found.total)} tried`];
    if (found.dropped) tried.push(`${count(found.dropped)} dropped early`);
    if (state.running) {
      if (found.left) tried.push(`about ${duration(found.left)} left`);
      return [
        el("meter", { max: found.total, value: found.done, ariaLabel: "Progress" }),
        el("p", { className: "row flush" }, el("span", {}, `${market}: ${tried.join(", ")}`),
          el("button", { type: "button", onclick: () => refresh({ action: "stop" }) }, "Stop")),
      ];
    }
    const end = found.stopped ? "Stopped. " : "";
    const file = found.file ? ` Every result is in searches/${found.file}.` : "";
    return [el("p", { className: "muted" }, `${end}${market}: ${tried.join(", ")}.${file}`)];
  }

  function table(found) {
    if (!found.rows.length) return state.running ? [] : [say("Nothing was finished.")];
    const strategy = about.strategies.find((s) => s.id === found.strategy);
    const label = (key) => strategy.settings.find((x) => x.key === key).label.toLowerCase();
    const words = (row) => Object.entries(row.changes).map(([key, value]) => `${label(key)} ${value}`).join(", ") || "The settings you started from";
    const first = Math.round((100 * found.searched) / (found.searched + found.checked));
    const rows = found.rows.slice(0, limit).map((row) =>
      el("tr", { tabIndex: 0, onclick: () => onPick(found, row), onkeydown: (e) => { if (e.key === "Enter") onPick(found, row); } },
        el("td", {}, el("span", {}, words(row)), found.checked ? el("small", { className: row.holds === "yes" ? "held" : "" }, row.holds === "yes" ? "Holds on the last part" : sentence(row.holds)) : null),
        el("td", { className: "number", "data-label": found.checked ? `First ${first}%` : "Profit" }, gain(row.search.profit)),
        found.checked ? el("td", { className: "number", "data-label": `Last ${100 - first}%` }, gain(row.check.profit)) : null,
        el("td", { className: "number muted hide" }, found.checked ? `${row.search.played} + ${row.check.played}` : count(row.search.played)),
      ),
    );
    const head = el("tr", {},
      el("th", {}, "Settings"),
      el("th", { className: "number" }, found.checked ? `First ${first}%` : "Profit"),
      found.checked ? el("th", { className: "number" }, `Last ${100 - first}%`) : null,
      el("th", { className: "number hide" }, "Markets"));
    const more = found.rows.length > limit && el("button", { type: "button", className: "quiet", onclick: () => { limit = Infinity; draw(); } }, `Show the ${found.rows.length} best`);
    const note = found.checked
      ? `Ordered by the first ${first}% only. Click a line to put its settings in the form and test them. The more you try, the more one looks good by luck.`
      : "Too few markets to keep some apart, so these results were not checked. Click a line to test its settings.";
    return [el("table", { className: "click found" }, el("thead", {}, head), el("tbody", {}, rows)), ...(more ? [more] : []), el("p", { className: "muted" }, note)];
  }

  refresh();
  return {
    node,
    draw,
    leave: () => {
      gone = true;
      clearTimeout(timer);
    },
  };
}

const sentence = (text) => text.charAt(0).toUpperCase() + text.slice(1);

function duration(seconds) {
  if (seconds < 90) return plural(Math.max(1, Math.round(seconds)), "second");
  if (seconds < 5400) return plural(Math.round(seconds / 60), "minute");
  return plural(Math.round(seconds / 3600), "hour");
}

// The server writes money like the terminal does: "+12.50 $".
const dollars = (text) => text.replace(/[+-]?\d+\.\d\d \$/g, (found) => gain(parseFloat(found)));

// What the server says after a check.
export function verdict(report) {
  const word = (passed) => (passed === null ? "--" : passed ? "passes" : "fails");
  const chart = (title, items) =>
    el("div", {}, el("h3", {}, title), bars(items.map(([label, value]) => ({ label, value, tip: [`${title}: ${label}`, gain(value)] })), { width: 430, height: 150 }));
  const notes = (name, list) => (list.length ? el("p", {}, el("b", {}, `${name}: `), `${list.join(", ")}.`) : null);
  return [
    el("h2", {}, report.title),
    el("p", { className: "muted" }, report.advice),
    el("table", { className: "tests" }, el("tbody", {}, report.tests.map((t) =>
      el("tr", {},
        el("td", {}, el("b", {}, t.name), el("small", {}, sentence(dollars(t.text)))),
        el("td", { className: t.passed === false ? "number strong" : "number muted" }, word(t.passed)),
      )))),
    el("div", { className: "graphs" },
      chart("Slices of time", report.slices.map((value, i) => [String(i + 1), value])),
      chart("Days", report.days.map((d) => [d.day, d.profit])),
      chart("Hours (UTC)", report.hours.map((h) => [h.hours, h.profit])),
      report.coins.length ? chart("Other coins", report.coins.map((c) => [c.asset.toUpperCase(), c.profit])) : null,
    ),
    notes("Strong", report.strong),
    notes("Weak", report.weak),
    el("p", { className: "muted" }, `For these tests every market starts with the same money and gains are not put back in, so the total is ${gain(report.profit)}, not the one above.`),
  ];
}
