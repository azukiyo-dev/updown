// The bots that play now: on paper, with real money, or as market makers.

import { profitChart, timeAxis } from "./charts.js";
import { ask, cents, count, el, gain, money, percent, plural, say, tabs } from "./dom.js";
import { follow } from "./follow.js";
import { eventCells } from "./strategies.js";

const LOOK = 2000;
const FIRST = 20; // strategies of the simulator shown before "Show all"
const FILTERS = [["all", "All"], ["paper", "Paper"], ["real", "Real money"], ["making", "Market making"]];
const STATUS = { running: "", paused: "Paused", stopped: "Stopped", halted: "Stopped by a limit", lost: "No news" };

let filter = "all";
let whole = false; // every strategy of the simulator is shown

export function bots(page, about, rest) {
  // "#bots/follow/<id>" opens one bot in full, "#bots/<id>" selects it in the list.
  if (rest[0] === "follow") return follow(page, about, rest.slice(1).join("/"));
  const top = el("div", { className: "picks" });
  const lanes = el("div", { className: "lanes" });
  const side = el("aside", { className: "stack" });
  page.append(top, el("div", { className: "split" }, lanes, side));
  let list = [];
  let chosen = rest.join("/") || null;
  let timer = 0;
  let gone = false;

  function drawTop() {
    top.replaceChildren(
      tabs(FILTERS, filter, (value) => { filter = value; drawTop(); drawLanes(); }, "Kind of bot"),
      el("button", { type: "button", className: "main aside", onclick: add }, "Add a bot"),
    );
  }

  const kept = (bot) => filter === "all" || (filter === "making" ? bot.strategy.kind === "making" : bot.mode === filter);

  function drawLanes() {
    const shown = list.filter(kept);
    if (!shown.length) {
      const words = {
        all: "No bot yet. Add one: it plays the live markets with pretend money.",
        paper: "No paper bot yet.",
        real: "No bot plays with real money. It is started from the terminal, see docs/real-money.md.",
        making: "No market making bot yet.",
      };
      lanes.replaceChildren(el("section", { className: "panel" }, say(words[filter])));
      side.replaceChildren();
      return;
    }
    if (!shown.some((bot) => bot.id === chosen)) chosen = shown[0].id;
    const times = shown.flatMap((bot) => [bot.strategy.curve[0]?.[0], bot.strategy.curve.at(-1)?.[0]]).filter(Boolean);
    const [from, to] = [Math.min(...times), Math.max(...times)];
    const group = (title, some) => (some.length ? [el("h2", {}, title), ...some.map((bot) => lane(bot, from, to))] : []);
    // The simulator can run hundreds of strategies: the best ones first, the others on demand.
    const tried = shown.filter((bot) => bot.id.startsWith("maker-sim/"));
    const hidden = tried.length - FIRST;
    if (hidden > 0) tried.sort((a, b) => b.strategy.profit - a.strategy.profit);
    const away = new Set(whole || hidden <= 0 ? [] : tried.slice(FIRST).filter((bot) => bot.id !== chosen));
    const seen = [...shown.filter((bot) => !tried.includes(bot)), ...tried].filter((bot) => !away.has(bot));
    lanes.replaceChildren(
      ...group("Follow the price", seen.filter((bot) => bot.strategy.kind !== "making")),
      ...group("Market making", seen.filter((bot) => bot.strategy.kind === "making")),
      hidden > 0
        ? el("button", { type: "button", className: "quiet", onclick: () => { whole = !whole; drawLanes(); } }, whole ? `Show the best ${FIRST} of the simulator` : `Show all ${count(FIRST + hidden)} of the simulator`)
        : "",
      times.length > 1 ? el("div", { className: "axis under" }, timeAxis(from, to).map((x) => el("span", {}, x))) : "",
    );
  }

  function lane(bot, from, to) {
    const s = bot.strategy;
    const place = bot.asset ? `${bot.asset.toUpperCase()} ${bot.minutes} min` : "";
    return el(
      "button",
      { type: "button", className: bot.id === chosen ? "lane on" : "lane", ariaPressed: String(bot.id === chosen), onclick: () => { chosen = bot.id; drawLanes(); drawSide(); } },
      el("span", { className: "who" },
        el("b", {}, s.name),
        el("small", {}, [place, s.preset === "Original" ? "" : s.preset].filter(Boolean).join(", ")),
        el("span", { className: bot.mode === "real" ? "mode real" : "mode" }, bot.mode === "real" ? "Real money" : "Paper"),
        STATUS[bot.status] ? el("small", { className: "state" }, STATUS[bot.status]) : null,
      ),
      s.curve.length ? profitChart(s.curve, { from, to }) : el("span", { className: "muted" }, "Waiting for its first result"),
      el("span", { className: "gain" }, el("b", {}, gain(s.profit)), el("small", {}, record(s))),
    );
  }

  function record(s) {
    const played = (s.won || 0) + (s.lost || 0);
    if (!played) return plural(s.trades || 0, "trade");
    return `${plural(played, "market")}, ${percent(s.won / played)} won`;
  }

  async function drawSide() {
    const bot = list.find((b) => b.id === chosen);
    if (!bot) return side.replaceChildren();
    const s = bot.strategy;
    const events = await ask(`bots/events?id=${encodeURIComponent(bot.id)}`).catch(() => []);
    if (gone || bot.id !== chosen) return;
    const mine = bot.id.startsWith("paper-");
    const running = bot.status === "running";
    const change = (action) => async () => {
      await ask("bots/change", { id: bot.id, action }).catch(() => {});
      if (action === "remove") chosen = null;
      refresh();
    };
    const facts = [
      ["Money left", money(s.cash ?? 0)],
      ["Fees", money(s.fees ?? 0)],
      ["Orders filled", count(s.trades ?? 0)],
    ];
    const open = (s.open || []).map((o) => `${Math.round(o.shares)} ${o.side === "up" ? "Up" : "Down"} at ${cents(Math.round(o.price * 1000) / 1000)}`);
    facts.push(["Holds", open.join(", ") || "Nothing"]);
    if (s.orders?.length) facts.push(["In the book", plural(s.orders.length, "order")]);
    const shown = events.filter((e) => e.kind !== "order").slice(-12).reverse();
    side.replaceChildren(
      el("section", { className: "panel" },
        el("h2", {}, s.name),
        el("p", { className: "muted about" }, s.about),
        el("p", { className: "about" }, el("a", { className: "back", href: `#bots/follow/${encodeURIComponent(bot.id)}` }, "Follow in detail")),
        bot.reason ? el("p", { className: "reason" }, bot.reason) : null,
        (bot.limits || []).map(limit),
        el("dl", { className: "facts one" }, facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value)))),
        el("details", {}, el("summary", {}, "Settings"), el("dl", { className: "facts one small" }, settings(s).map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))))),
        el("div", { className: "buttons" },
          mine
            ? [
                el("button", { type: "button", onclick: change(bot.status === "paused" ? "resume" : "pause") }, bot.status === "paused" ? "Resume" : "Pause"),
                el("button", { type: "button", className: "quiet", onclick: sure(change("remove")) }, "Remove"),
              ]
            : running
              ? el("button", { type: "button", className: "stop", onclick: change("stop") }, "Stop this bot")
              : null,
        ),
      ),
      el("section", { className: "panel" },
        el("h2", {}, "Last orders"),
        shown.length ? el("table", {}, el("tbody", {}, shown.map((e) => el("tr", {}, eventCells(e))))) : say("Nothing yet."),
      ),
    );
  }

  function settings(s) {
    const told = about.strategies.find((x) => x.id === s.id);
    return Object.entries(s.settings || {}).map(([key, value]) => {
      const known = told?.settings.find((x) => x.key === key);
      return [known ? known.label : key.replaceAll("_", " "), String(value)];
    });
  }

  // A first click asks, the second one does it.
  const sure = (action) => (event) => {
    const button = event.currentTarget;
    if (button.dataset.asked) return action();
    button.dataset.asked = "1";
    button.textContent = "Remove for good?";
  };

  async function refresh() {
    clearTimeout(timer);
    try {
      const fresh = await ask("bots");
      if (gone) return;
      const before = JSON.stringify(list);
      list = fresh;
      if (before !== JSON.stringify(list) || !lanes.children.length) {
        const opened = side.querySelector("details")?.open;
        drawLanes();
        await drawSide();
        if (opened && side.querySelector("details")) side.querySelector("details").open = true;
      }
    } catch (problem) {
      lanes.replaceChildren(el("section", { className: "panel" }, say(problem.message)));
    }
    if (!gone) timer = setTimeout(refresh, LOOK);
  }

  function add() {
    const inGroup = (name) => about.strategies.filter((s) => s.group === name || (name === "Yours" && !about.groups.includes(s.group)));
    const groups = [...about.groups, "Yours"].map((name) => [name, inGroup(name)]).filter(([, some]) => some.length);
    const names = groups.map(([label, some]) => el("optgroup", { label }, some.map((s) => el("option", { value: s.id }, s.name))));
    const strategy = el("select", {}, names, el("optgroup", { label: "Market making" }, el("option", { value: "making" }, "The market making simulator")));
    const preset = el("select", {});
    const market = el("select", {}, about.series.map((x) => el("option", { value: `${x.asset}-${x.minutes}` }, `${x.asset.toUpperCase()} ${x.minutes} min`)));
    const words = (name) => name.replaceAll("-", " ").replace(/^./, (letter) => letter.toUpperCase());
    const total = Object.values(about.families).reduce((sum, some) => sum + some, 0);
    const family = el("select", {}, Object.entries(about.families).map(([name, some]) => el("option", { value: name }, `${words(name)}, ${some}`)), el("option", { value: "all" }, `All, ${total}`));
    const tries = el("label", {}, el("span", {}, "Strategies to try"), family);
    const cash = el("input", { type: "number", min: 10, max: 1000000, value: 1000 });
    const note = el("p", { className: "muted about" });
    const wrong = el("p", { className: "reason", role: "alert" });
    const rows = [["Settings", preset], ["Money to start with", cash]].map(([name, input]) => el("label", {}, el("span", {}, name), input));
    const update = () => {
      const making = strategy.value === "making";
      const s = about.strategies.find((x) => x.id === strategy.value);
      rows.forEach((row) => (row.hidden = making));
      tries.hidden = !making || !about.simulator;
      if (making) {
        note.textContent = about.simulator
          ? "Starts a group of market making strategies at once, each with its own pretend money."
          : `This part is written in Rust and is not built yet. Run this first: ${about.build}`;
      } else {
        note.textContent = s.about;
        preset.replaceChildren(...s.presets.map((p) => el("option", { value: p.name }, p.name)));
        if (!s.presets.length) preset.append(el("option", { value: "" }, "Default"));
      }
    };
    strategy.addEventListener("change", update);
    update();
    const dialog = el("dialog", { onclose: () => dialog.remove() });
    const send = async (event) => {
      event.preventDefault();
      const [asset, minutes] = market.value.split("-");
      const body = { asset, minutes: Number(minutes), cash: Number(cash.value) };
      if (strategy.value === "making") Object.assign(body, { kind: "making", family: family.value });
      else body.strategy = preset.value ? `${strategy.value}:${preset.value}` : strategy.value;
      try {
        const bot = await ask("bots", body);
        if (bot.id) chosen = bot.id;
        dialog.close();
        filter = "all";
        drawTop();
        refresh();
      } catch (problem) {
        wrong.textContent = problem.message;
      }
    };
    dialog.append(
      el("form", { onsubmit: send, className: "form" },
        el("h2", {}, "Add a bot"),
        el("label", {}, el("span", {}, "Strategy"), strategy),
        note,
        el("label", {}, el("span", {}, "Market"), market),
        rows,
        tries,
        wrong,
        el("div", { className: "buttons" }, el("button", { type: "submit", className: "main" }, "Start"), el("button", { type: "button", className: "quiet", onclick: () => dialog.close() }, "Cancel")),
      ),
    );
    document.body.append(dialog);
    dialog.showModal();
  }

  drawTop();
  refresh();
  return () => {
    gone = true;
    clearTimeout(timer);
    document.querySelector("dialog")?.close();
  };
}

function limit({ name, used, max }) {
  const meter = el("meter", { min: 0, max, value: used });
  return el("div", { className: "limit" }, el("span", {}, name), el("b", {}, `${money(used)} of ${money(max, 0)}`), meter);
}
