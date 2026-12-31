// Test strategies on the recorded markets.

import { bars, coinChart, oddsChart, profitChart, timeAxis } from "./charts.js";
import { ask, cents, clock, clockSeconds, count, day, el, gain, money, percent, plural, say, tabs } from "./dom.js";
import { finder, verdict } from "./search.js";
import { sections } from "./sections.js";

const SHOWN = 12; // rows of the list of markets, and tests, before asking for more

// Kept while the page is open, so that coming back does not lose the tests.
const memory = { tests: [], chosen: null, picked: null, values: null, series: null, cash: 1000, group: null, all: false, tries: 500, open: {}, vary: {} };

export function strategies(page, about) {
  const controls = el("div", { className: "stack controls" });
  const results = el("div", { className: "stack" });
  const top = el("div", { className: "picks" });
  page.append(top, el("div", { className: "bench" }, controls, results));
  let recordings = [];
  let busy = false;
  let seen = memory.tests.length > 0; // the first test starts by itself
  let search = null; // the panel of the search
  let working = null; // the heavy job that runs, "search" or "check"
  const luck = el("div", { className: "luck" });

  const strategy = () => about.strategies.find((s) => s.id === memory.picked);
  const defaults = (s) => Object.fromEntries(s.settings.map((x) => [x.key, x.value]));

  function pick(id, values) {
    const other = id !== memory.picked;
    memory.picked = id;
    if (other) memory.group = strategy().group;
    memory.values = { ...defaults(strategy()), ...values };
    drawControls();
    search?.draw();
  }

  // The short text the server understands, with only what was changed.
  function text(id, values) {
    const base = defaults(about.strategies.find((s) => s.id === id));
    const changed = Object.entries(values).filter(([key, value]) => value !== base[key]);
    return [id, ...changed.map(([key, value]) => `${key}=${value}`)].join(",");
  }

  function drawTop() {
    if (!recordings.length) return;
    const options = recordings.map((r) => [`${r.asset}-${r.minutes}`, `${r.asset.toUpperCase()} ${r.minutes} min`]);
    const chosen = recordings.find((r) => `${r.asset}-${r.minutes}` === memory.series);
    top.replaceChildren(
      tabs(options, memory.series, (value) => {
        show(value);
        drawResults();
        search.draw();
      }, "Recorded markets"),
      el("p", { className: "muted aside" }, `${plural(chosen.markets, "recorded market")}, ${day(chosen.first)} to ${day(chosen.last)}`),
    );
  }

  // Tests made on other markets cannot be compared, so they are dropped.
  function show(series) {
    if (series === memory.series) return;
    memory.series = series;
    memory.tests = [];
    memory.chosen = null;
    drawTop();
  }

  // The strategies by group, the ones of the user last. One group is open at a time.
  function strategyList(chosen) {
    const names = [...about.groups, ...about.strategies.map((s) => s.group).filter((g) => g !== "Yours")];
    const groups = [...new Set([...names, "Yours"])].map((name) => [name, about.strategies.filter((s) => s.group === name)]).filter(([, found]) => found.length);
    const option = (s) =>
      el("button", { type: "button", className: s === chosen ? "option on" : "option", ariaPressed: String(s === chosen), onclick: () => pick(s.id, s.presets[0] && s.presets[0].values) }, s.name);
    return el(
      "section",
      { className: "panel list" },
      el("h2", {}, "Strategy"),
      groups.map(([name, found]) =>
        el("details", {
          className: "group",
          name: "group",
          open: name === memory.group,
          ontoggle: (e) => {
            if (e.currentTarget.open) memory.group = name;
            else if (memory.group === name) memory.group = null;
          },
        },
          el("summary", {}, name, el("small", {}, String(found.length))),
          el("div", { className: "options" }, found.map(option)),
        ),
      ),
    );
  }

  function drawControls() {
    const chosen = strategy();
    const list = strategyList(chosen);
    const same = (values) => Object.keys(values).every((key) => values[key] === memory.values[key]);
    const presets = el(
      "div",
      { className: "chips" },
      chosen.presets.length > 1
        ? chosen.presets.map((p) => el("button", { type: "button", className: same(p.values) ? "chip on" : "chip", onclick: () => pick(chosen.id, p.values) }, p.name))
        : null,
    );
    const sliders = sections(chosen.settings, slider, {
      count: (s) => memory.values[s.key] !== s.value,
      word: "changed",
      open: (memory.open[chosen.id] ??= new Set()),
    });
    const cash = el("input", { type: "number", min: 10, max: 1000000, value: memory.cash, onchange: (e) => (memory.cash = Number(e.target.value) || 1000) });
    controls.replaceChildren(
      list,
      el(
        "section",
        { className: "panel" },
        el("h2", {}, chosen.name),
        el("p", { className: "muted about" }, chosen.about),
        presets,
        el("form", { className: "settings", onsubmit: (e) => { e.preventDefault(); test([memory.picked]); }, onchange: () => search?.draw() },
          sliders,
          el("label", { className: "cash" }, el("span", {}, "Money to start with"), cash),
          el("button", { type: "submit", className: "main", id: "test", disabled: busy }, busy ? "Testing..." : "Test it"),
        ),
        el("button", { type: "button", className: "quiet", disabled: busy, onclick: () => test(about.strategies.map((s) => s.id)) }, "Compare all the strategies"),
      ),
    );
  }

  function slider(setting) {
    const digits = (String(setting.step).split(".")[1] || "").length;
    const value = memory.values[setting.key];
    const number = el("input", { type: "number", min: setting.low, max: setting.high, step: "any", value, ariaLabel: setting.label });
    const range = el("input", { type: "range", min: setting.low, max: setting.high, step: setting.step, value, tabIndex: -1, ariaHidden: "true" });
    const set = (raw) => {
      const next = Math.min(setting.high, Math.max(setting.low, Number(raw)));
      memory.values[setting.key] = Number(next.toFixed(Math.max(digits, 3)));
      number.value = range.value = memory.values[setting.key];
    };
    range.addEventListener("input", () => set(range.value));
    number.addEventListener("change", () => set(number.value));
    return el(
      "div",
      { className: "setting" },
      el("span", {}, setting.label),
      el("span", { className: "value" }, number, setting.unit ? el("small", {}, setting.unit) : null),
      range,
      setting.help ? el("small", { className: "help" }, setting.help) : null,
    );
  }

  async function test(ids) {
    if (busy || !memory.series) return;
    busy = true;
    drawControls();
    const [asset, minutes] = memory.series.split("-");
    const known = ids.filter((id) => about.strategies.find((s) => s.id === id).minutes.includes(Number(minutes)));
    const texts = known.map((id) => (ids.length === 1 ? text(id, memory.values) : id));
    results.classList.add("busy");
    try {
      const found = await ask("backtest", { asset, minutes: Number(minutes), strategies: texts, cash: memory.cash });
      found.forEach((result, i) => {
        result.text = texts[i];
        result.changes = changes(result);
        memory.tests = memory.tests.filter((t) => t.text !== result.text || t.cash !== memory.cash);
        memory.tests.unshift({ ...result, cash: memory.cash });
      });
      memory.tests = memory.tests.slice(0, Math.max(40, found.length));
      if (found.length > 1) {
        memory.tests.sort((a, b) => b.profit - a.profit);
        memory.all = false;
      }
      choose(found.length > 1 ? memory.tests[0] : memory.tests.find((t) => t.text === texts[0]));
    } catch (problem) {
      results.prepend(el("section", { className: "panel" }, say(problem.message)));
    }
    results.classList.remove("busy");
    if (innerWidth < 720 && ids.length && seen) results.scrollIntoView({ block: "start" });
    seen = true;
    busy = false;
    drawControls();
  }

  // Show a test, and put its settings back in the form.
  function choose(t) {
    memory.chosen = t;
    pick(t.strategy, t.settings);
    drawResults();
  }

  // "Five orders", or the settings that were changed.
  function changes(result) {
    const s = about.strategies.find((x) => x.id === result.strategy);
    const preset = s.presets.find((p) => Object.keys(p.values).every((key) => p.values[key] === result.settings[key]));
    if (preset) return s.presets.length > 1 ? preset.name : "";
    const base = defaults(s);
    const changed = s.settings.filter((x) => result.settings[x.key] !== base[x.key]);
    return changed.slice(0, 3).map((x) => `${x.label.toLowerCase()} ${result.settings[x.key]}`).join(", ") + (changed.length > 3 ? "..." : "");
  }

  function drawResults() {
    if (!memory.tests.length) {
      results.replaceChildren(el("section", { className: "panel" }, say("Pick a strategy and test it. The results appear here, one line per test, so you can compare them.")), search.node);
      return;
    }
    const from = Math.min(...memory.tests.map((t) => t.curve[0]?.[0] ?? Infinity));
    const to = Math.max(...memory.tests.map((t) => t.curve.at(-1)?.[0] ?? 0));
    const shown = memory.all ? memory.tests : memory.tests.slice(0, SHOWN);
    if (!shown.includes(memory.chosen)) shown.push(memory.chosen);
    const lanes = shown.map((t) =>
      el(
        "button",
        { type: "button", className: t === memory.chosen ? "lane on" : "lane", ariaPressed: String(t === memory.chosen), onclick: () => choose(t) },
        el("span", { className: "who" }, el("b", {}, t.name), el("small", {}, t.changes)),
        t.curve.length ? profitChart(t.curve, { from, to, height: 58 }) : el("span", { className: "muted" }, "No order"),
        el("span", { className: "gain" }, el("b", {}, gain(t.profit)), el("small", {}, t.played ? `${t.played} markets, ${percent(t.win_rate)} won` : "never played")),
      ),
    );
    const t = memory.chosen;
    const more = memory.tests.length > shown.length &&
      el("button", { type: "button", className: "quiet", onclick: () => { memory.all = true; drawResults(); } }, `Show all ${memory.tests.length} tests`);
    results.replaceChildren(
      detail(t),
      memory.tests.length > 1 ? el("div", { className: "lanes" }, el("h2", {}, "Your tests"), lanes, more || "") : "",
      sweepPanel(t),
      search.node,
      t.markets.length ? marketList(t) : "",
    );
  }

  // The button that asks whether the test shown is luck, and what was answered.
  function drawLuck() {
    const t = memory.chosen;
    if (!t) return;
    const waits = working === "search" && !t.luck;
    luck.replaceChildren(
      el("div", { className: "buttons" },
        el("button", { type: "button", disabled: t.checking || working !== null, onclick: () => check(t) }, t.checking ? "Checking..." : "Is it luck?")),
      waits ? el("p", { className: "muted" }, "A search is running: the check can start when it ends.") : "",
      t.problem ? el("p", { className: "reason" }, t.problem) : "",
      t.luck ? el("div", { className: "verdict" }, verdict(t.luck)) : "",
    );
  }

  async function check(t) {
    t.checking = true;
    t.problem = null;
    drawLuck();
    const [asset, minutes] = memory.series.split("-");
    try {
      t.luck = await ask("check", { asset, minutes: Number(minutes), strategy: t.text, cash: t.cash });
    } catch (problem) {
      t.problem = problem.message;
    }
    t.checking = false;
    drawLuck();
  }

  // What the search can start from, or nothing when this strategy cannot play these markets.
  function wanted() {
    if (!memory.series) return null;
    const [asset, minutes] = memory.series.split("-");
    if (!strategy().minutes.includes(Number(minutes))) return null;
    return { asset, minutes: Number(minutes), strategy: text(memory.picked, memory.values), cash: memory.cash };
  }

  // Put a result of the search in the form, and test it.
  function open(found, row) {
    show(`${found.asset}-${found.minutes}`);
    memory.cash = found.cash;
    pick(found.strategy, row.values);
    test([found.strategy]);
    results.scrollIntoView({ block: "start" });
  }

  function detail(t) {
    drawLuck();
    const facts = [
      ["Markets played", `${count(t.played)} of ${count(t.seen)}`],
      ["Won", t.played ? percent(t.win_rate) : "--"],
      ["Spent in total", money(t.spent, 0)],
      ["Gain per dollar", t.per_dollar === null ? "--" : cents(Math.round(t.per_dollar * 1000) / 1000)],
      ["Worst fall", money(t.worst_fall)],
      ["Fees", money(t.fees)],
      ["Last 30% of the markets", gain(t.checked)],
    ];
    const axis = t.curve.length ? timeAxis(t.curve[0][0], t.curve.at(-1)[0]) : [];
    return el("section", { className: "panel detail" },
      el("div", { className: "head" },
        el("div", {}, el("div", { className: "big" }, gain(t.profit)), el("p", { className: "muted" }, `starting with ${money(t.cash, 0)}`)),
        el("div", { className: "end" }, el("h1", {}, t.name), el("p", { className: "muted" }, t.changes)),
      ),
      t.curve.length ? profitChart(t.curve, { height: 220 }) : say("It never found a price it liked. Try other settings."),
      el("div", { className: "axis" }, axis.map((x) => el("span", {}, x))),
      el("dl", { className: "facts" }, facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value)))),
      luck,
    );
  }

  function sweepPanel(t) {
    const s = about.strategies.find((x) => x.id === t.strategy);
    const place = el("div", { className: "sweep" });
    const option = (x) => el("option", { value: x.key }, x.label);
    const names = [...new Set(s.settings.map((x) => x.section || ""))];
    const options = names.map((name) => {
      const inside = s.settings.filter((x) => (x.section || "") === name).map(option);
      return name ? el("optgroup", { label: name }, inside) : inside;
    });
    const choice = el("select", { ariaLabel: "Setting", onchange: () => run() }, el("option", { value: "" }, "Choose a setting"), options.flat());
    const run = async () => {
      const key = choice.value;
      if (!key) return;
      const [asset, minutes] = memory.series.split("-");
      place.replaceChildren(say("Testing other values..."));
      try {
        const rows = await ask("sweep", { asset, minutes: Number(minutes), strategy: t.text, setting: key, cash: t.cash });
        const setting = s.settings.find((x) => x.key === key);
        const items = rows.map((r) => ({
          label: String(r.value),
          value: r.profit,
          tip: [`${setting.label} ${r.value}`, `${gain(r.profit)}, ${r.played} markets`, `Last 30%: ${gain(r.checked)}`],
        }));
        const chosen = rows.findIndex((r) => r.value === t.settings[key]);
        place.replaceChildren(
          bars(items, { width: 980, chosen, onPick: (i) => { pick(t.strategy, { ...t.settings, [key]: rows[i].value }); test([t.strategy]); } }),
          el("p", { className: "muted" }, "Click a value to test it alone. A good setting has good neighbors too."),
        );
      } catch (problem) {
        place.replaceChildren(say(problem.message));
      }
    };
    return el("section", { className: "panel" }, el("div", { className: "row flush" }, el("h2", {}, "Try other values of one setting"), choice), place);
  }

  function marketList(t) {
    const replay = el("div", { className: "replay" });
    const rows = el("tbody", {});
    const all = el("button", { type: "button", className: "quiet", onclick: () => { limit = Infinity; draw(); } }, `Show the ${count(t.markets.length)} markets`);
    let limit = SHOWN;
    let order = "time";
    const draw = () => {
      const sorted = [...t.markets].sort((a, b) => (order === "time" ? b.start - a.start : order === "best" ? b.profit - a.profit : a.profit - b.profit));
      rows.replaceChildren(
        ...sorted.slice(0, limit).map((m) =>
          el("tr", { tabIndex: 0, onclick: () => open(m), onkeydown: (e) => { if (e.key === "Enter") open(m); } },
            el("td", { className: "muted" }, `${day(m.start)}, ${clock(m.start)}`),
            el("td", {}, side(m.side), `${m.price === null ? "" : ` at ${cents(Math.round(m.price * 1000) / 1000)}`}${m.sold ? ", sold early" : ""}`),
            el("td", { className: "muted hide" }, plural(m.orders, "order")),
            el("td", { className: "hide" }, side(m.winner), " won"),
            el("td", { className: "number" }, gain(m.profit)),
          ),
        ),
      );
      all.hidden = limit >= t.markets.length;
    };
    const open = async (m) => {
      replay.replaceChildren(say("Loading this market..."));
      replay.scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
      const [asset, minutes] = memory.series.split("-");
      // The orders depend on the money it had at that time.
      const cash = t.markets.filter((x) => x.start < m.start).reduce((sum, x) => sum + x.profit, t.cash);
      try {
        const told = await ask(`replay?asset=${asset}&minutes=${minutes}&start=${m.start}&cash=${cash.toFixed(2)}&strategy=${encodeURIComponent(t.text)}`);
        replay.replaceChildren(...drawReplay(told));
      } catch (problem) {
        replay.replaceChildren(say(problem.message));
      }
    };
    draw();
    const sorter = el("select", { ariaLabel: "Order", onchange: (e) => { order = e.target.value; draw(); } },
      el("option", { value: "time" }, "Latest first"), el("option", { value: "best" }, "Best first"), el("option", { value: "worst" }, "Worst first"));
    return el("section", { className: "panel" },
      el("div", { className: "row" }, el("h2", {}, "Markets it played"), sorter),
      replay,
      el("table", { className: "click" }, rows),
      all,
    );
  }

  if (memory.picked) drawControls();
  else pick(about.strategies[0].id, about.strategies[0].presets[0]?.values);
  search = finder({
    about,
    memory,
    picked: strategy,
    request: wanted,
    onPick: open,
    onState: (state) => {
      if (state.busy === working) return;
      working = state.busy;
      drawLuck();
    },
  });
  drawResults();
  ask("recordings").then(
    (found) => {
      recordings = found;
      if (!found.length) {
        top.replaceChildren(el("p", { className: "muted" }, "Nothing is recorded yet. Leave updown running and the first market will be here in a few minutes, or try the demo: updown demo."));
        return;
      }
      if (!found.some((r) => `${r.asset}-${r.minutes}` === memory.series)) memory.series = `${found[0].asset}-${found[0].minutes}`;
      drawTop();
      search.draw();
      if (!memory.tests.length) test([memory.picked]);
    },
    (problem) => results.replaceChildren(say(problem.message)),
  );
  return search.leave;
}

const side = (name) => (!name ? "" : name === "both" ? "Both sides" : el("span", { className: name }, name === "up" ? "Up" : "Down"));

export function drawReplay(told) {
  const m = told.market;
  const fills = told.events.filter((e) => e.kind === "fill" && e.side !== "both");
  const steps = told.events.filter((e) => e.kind !== "order").map((e) => el("tr", {}, eventCells(e)));
  return [
    el("p", { className: "row" }, el("b", {}, `${day(m.start)}, ${clock(m.start)} to ${clock(m.end)}`), el("b", {}, told.profit === null ? "" : gain(told.profit))),
    coinChart(m, told.lines),
    oddsChart(m, told.lines, fills),
    el("table", {}, el("tbody", {}, steps)),
  ];
}

// What happened, in three cells: time, what, money.
export function eventCells(event) {
  const cells = [el("td", { className: "muted" }, clockSeconds(event.time))];
  if (event.kind === "fill" && event.side === "both") {
    const split = event.action === "split";
    cells.push(
      el("td", {}, `${split ? "Split" : "Merged"} ${count(Math.round(event.shares))} pairs`),
      el("td", { className: "number" }, split ? `-${money(event.shares)}` : gain(event.profit ?? 0)),
    );
  } else if (event.kind === "fill") {
    const verb = event.action === "buy" ? "Bought" : "Sold";
    const shares = event.shares.toFixed(event.shares < 10 ? 1 : 0);
    cells.push(
      el("td", {}, `${verb} ${shares} `, side(event.side), ` at ${cents(Math.round(event.price * 1000) / 1000)}`),
      el("td", { className: "number" }, event.profit === undefined || event.profit === null ? `-${money(event.price * event.shares)}` : gain(event.profit)),
    );
  } else if (event.kind === "settled") {
    cells.push(el("td", {}, side(event.side), " won"), el("td", { className: "number strong" }, gain(event.profit ?? 0)));
  } else {
    const words = { refused: "Refused", cancel: "Canceled", stopped: "Stopped", note: "", order: "Asked" };
    cells.push(el("td", { colSpan: 2, className: "muted" }, [words[event.kind], event.text].filter(Boolean).join(". ")));
  }
  return cells;
}
