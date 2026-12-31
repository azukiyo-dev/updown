// What orders waiting in the book would have earned on the recorded markets.

import { bars, profitChart, timeAxis } from "./charts.js";
import { clock, count, day, el, gain, money, plural, say, tabs } from "./dom.js";

const NAMES = {
  "buy-5": "Bid on both sides",
  "small-5": "Bid on both sides, small",
  "buy-15": "Bid on both sides",
  "double-15": "Bid on both sides, double",
  "sell-5": "Split and offer both",
  "sell-5-large": "Split and offer both, large",
  yours: "Your order",
};
const NUMBERS = [
  ["delay", "Seconds before our price follows the book"],
  ["share", "Part of each trade that reaches us, in %"],
  ["max_spread", "An order scores up to this many cents from the middle"],
  ["min_size", "Smallest order that scores, in shares"],
  ["pool_5", "Rewards a day for the 5 minute markets, in $"],
  ["pool_15", "Rewards a day for the 15 minute markets, in $"],
  ["from_5", "5 minutes: orders placed at second"],
  ["to_5", "5 minutes: taken back at second"],
  ["from_15", "15 minutes: orders placed at second"],
  ["to_15", "15 minutes: taken back at second"],
];

// Kept while the page is drawn again.
let chosen = "";
let opened = false;
let draft = {};
let wrong = "";

function about(order) {
  const where = !order.sell ? "at the best bid" : order.above ? `${order.above}¢ above the best offer` : "at the best offer";
  return `${order.minutes} min, ${count(order.size)} shares, ${where}`;
}

const facts = (rows, extra = "one") =>
  el("dl", { className: `facts ${extra}` }, rows.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))));

function summary(state, act) {
  const replayed = state.done - state.left_out;
  const notes = [];
  if (state.computing) notes.push(el("p", { className: "reason" }, `Replaying the recorded markets: ${count(state.done)} of ${count(state.total)}.`));
  if (replayed && state.no_trades === replayed) {
    notes.push(el("p", { className: "reason" }, "This recording has no trades: an order counts as filled only when the price went through it."));
  } else if (state.no_trades) {
    notes.push(el("p", { className: "reason" }, `${plural(state.no_trades, "market")} without recorded trades: there an order is filled only when the price went through it.`));
  }
  if (state.left_out) notes.push(el("p", { className: "muted about" }, `${plural(state.left_out, "market")} seen too little, left out.`));
  return el("section", { className: "panel" },
    state.coins.length > 1
      ? tabs(state.coins.map((coin) => [coin, coin.toUpperCase()]), state.coin, (coin) => { draft = {}; act({ action: "options", options: { coin } }); }, "Coin")
      : null,
    facts([
      ["Markets replayed", `${count(state.done)} of ${count(state.total)}`],
      ["The best of each kind together", gain(state.best)],
      ["Our price follows after", `${state.options.delay} s`],
      ["Part of each trade for us", state.no_trades && state.no_trades === replayed ? "Not used" : `${state.options.share}%`],
    ], "first"),
    el("p", { className: "muted about" }, "No money is used. To split is to turn a dollar into one Up and one Down, then offer both for sale. Two orders of the same kind would wait in the same place, so only the best of each is added up."),
    notes,
  );
}

function lanes(state, pick) {
  const ends = state.orders.flatMap((order) => (order.curve.length ? [order.curve[0][0], order.curve.at(-1)[0]] : []));
  const [from, to] = [Math.min(...ends), Math.max(...ends)];
  return el("div", { className: "lanes" },
    state.orders.map((order) =>
      el("button", { type: "button", className: order.name === chosen ? "lane on" : "lane", ariaPressed: String(order.name === chosen), onclick: () => pick(order.name) },
        el("span", { className: "who" }, el("b", {}, NAMES[order.name]), el("small", {}, about(order))),
        order.markets
          ? profitChart(order.curve, { from, to })
          : el("span", { className: "muted nothing" }, `No market of ${order.minutes} minutes replayed`),
        el("span", { className: "gain" }, el("b", {}, order.markets ? gain(order.net) : "--"), el("small", {}, plural(order.markets, "market"))),
      ),
    ),
    ends.length > 1 ? el("div", { className: "axis under" }, timeAxis(from, to).map((time) => el("span", {}, time))) : null,
  );
}

function detail(order) {
  const rows = [
    ["From the trades", gain(order.trading)],
    ["Rewards", money(order.rewards)],
    ["Together", gain(order.net)],
    ["Markets", count(order.markets)],
    ["Markets that lost", count(order.below)],
    ["Worst market", gain(order.worst)],
    ["Shares filled", count(order.filled)],
    ["Filled on both sides", count(order.paired)],
  ];
  const days = order.days.map(([time, total, markets]) => ({ label: day(time), value: total, tip: [day(time), gain(total), plural(markets, "market")] }));
  return el("section", { className: "panel" },
    el("h2", {}, NAMES[order.name]),
    el("p", { className: "muted about" }, about(order)),
    facts(rows),
    days.length > 1 ? [el("h2", { className: "by-day" }, "By day"), bars(days, { height: 150, width: 330 })] : null,
  );
}

function table(order) {
  if (!order.recent.length) return el("section", { className: "panel" }, say("No market replayed for this order yet."));
  const names = ["Market ended", "Winner", "Trades", "Rewards", "Together"];
  return el("section", { className: "panel" },
    el("h2", {}, "Last markets"),
    el("table", {},
      el("thead", {}, el("tr", {}, names.map((name, i) => el("th", { scope: "col", className: i > 1 ? "number" : "" }, name)))),
      el("tbody", {}, order.recent.map(([end, winner, trading, rewards]) =>
        el("tr", {},
          el("td", {}, `${day(end)}, ${clock(end)}`),
          el("td", { className: winner }, winner === "up" ? "Up" : "Down"),
          el("td", { className: "number" }, gain(trading)),
          el("td", { className: "number" }, money(rewards)),
          el("td", { className: "number strong" }, gain(trading + rewards)),
        ),
      )),
    ),
  );
}

function numbers(state, act) {
  const note = el("p", { className: "reason", role: "alert" }, wrong);
  const field = (key, label, input) => {
    input.value = draft[key] ?? state.options[key] ?? state.yours[key];
    input.addEventListener("input", () => (draft[key] = input.value));
    return el("label", {}, el("span", {}, label), input);
  };
  const box = (key, label) => field(key, label, el("input", { type: "number", step: "any", min: 0, required: true }));
  const pick = (key, label, options) => field(key, label, el("select", {}, options.map(([value, words]) => el("option", { value }, words))));

  async function send(data) {
    try {
      await act(data);
      draft = {};
      wrong = "";
    } catch (problem) {
      wrong = problem.message;
    }
    note.textContent = wrong;
  }

  function submit(event) {
    event.preventDefault();
    document.activeElement?.blur();
    const values = { ...draft };
    for (const key in values) if (key !== "yours_sell") values[key] = values[key] === "" ? "" : Number(values[key]);
    draft = {};
    send({ action: "options", options: values });
  }

  const details = el("details", { open: opened },
    el("summary", {}, state.changed ? "Change the numbers (some are changed)" : "Change the numbers"),
    el("form", { onsubmit: submit, className: "form" },
      el("div", { className: "numbers" }, NUMBERS.map(([key, label]) => box(key, label))),
      el("h2", {}, "An order of your own"),
      el("div", { className: "numbers" },
        box("yours_size", "Shares on each side, 0 for none"),
        pick("yours_minutes", "Markets of", [[5, "5 minutes"], [15, "15 minutes"]]),
        pick("yours_sell", "What it does", [["buy", "Bid on both sides"], ["sell", "Split and offer both"]]),
        box("yours_above", "Offers: cents above the best one"),
      ),
      note,
      el("div", { className: "buttons" },
        el("button", { type: "submit", className: "main" }, "Replay with these"),
        state.changed ? el("button", { type: "button", className: "quiet", onclick: () => { draft = {}; send({ action: "reset" }); } }, "Back to the starting numbers") : null,
      ),
    ),
  );
  details.addEventListener("toggle", () => (opened = details.open));
  return el("section", { className: "panel" }, details);
}

const page = (...content) => el("div", { className: "stack queue-page" }, ...content);

export const queue = {
  draw(state, path, act) {
    if (!state.done) {
      const words = state.computing
        ? `Replaying the recorded markets, ${count(state.total)} of them.`
        : state.demo ? "Replaying the recorded markets."
        : state.running ? "The first market is replayed a moment after it ends."
        : state.total ? "Press Start to replay the recorded markets."
        : "Press Start. updown records every market while it runs, and they are replayed here.";
      return page(el("section", { className: "panel" }, say(words)), state.total || state.changed ? numbers(state, act) : null);
    }
    if (!state.orders.some((order) => order.name === chosen)) chosen = state.orders[0].name;
    const side = el("aside", { className: "stack" });
    const left = el("div", { className: "stack" });
    const under = el("div", {});
    const fill = () => {
      const order = state.orders.find((one) => one.name === chosen);
      left.replaceChildren(lanes(state, (value) => { chosen = value; fill(); }));
      side.replaceChildren(detail(order));
      under.replaceChildren(table(order));
    };
    fill();
    return page(summary(state, act), el("div", { className: "split" }, left, side), under, numbers(state, act));
  },
};
