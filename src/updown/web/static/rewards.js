// The markets that pay for orders left in their book.

import { cents, count, el, money, plural, say } from "./dom.js";

const KINDS = [
  ["", "All"], ["sport-pre", "Before a game"], ["favorite", "Favorite near the end"],
  ["weather", "Weather"], ["crypto", "Crypto"], ["calm", "Quiet"], ["news", "News risk"],
  ["sport-live", "Game being played"],
];
const SORTS = [
  ["exp_200", "Earnings a day"], ["part_200_pct", "Share"], ["pool", "Pool"], ["mid", "Price"],
  ["spread_c", "Spread"], ["min_size", "Smallest order"], ["game", "Game start"], ["end", "End"],
];
const SOON = 3 * 3600;

// Kept while the page is drawn again.
let kind = "";
let text = "";
let sort = "exp_200";
let rising = false;

const name = (value) => KINDS.find(([key]) => key === value)[1];
const badge = (row) => el("span", { className: row.kind === "sport-live" ? "mode real" : "mode" }, name(row.kind));
const smallDollars = (value) => money(value, value < 10 ? 1 : 0);

function span(seconds) {
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days) return `${days}d ${hours}h`;
  return hours ? `${hours}h${String(minutes).padStart(2, "0")}` : `${minutes}min`;
}

function times(row, now) {
  const lines = [];
  if (row.game) {
    const left = row.game - now;
    const what = row.kind.startsWith("sport") ? ["Game in", "Game began"] : ["Starts in", "Started"];
    lines.push([left > 0 ? `${what[0]} ${span(left)}` : `${what[1]} ${span(-left)} ago`, left > 0 && left < SOON]);
  }
  if (row.end) {
    const left = row.end - now;
    lines.push([left > 0 ? `Ends in ${span(left)}` : "Ended", left > 0 && left < SOON]);
  }
  if (!lines.length) return el("small", {}, "No date");
  return lines.map(([words, soon]) => el("div", { className: soon ? "soon" : "" }, words));
}

function place(row) {
  if (row.book_empty) return el("small", { className: "nobody" }, "No order in the book yet: you would open it.");
  const copy = el("button", { type: "button", className: "chip", ariaLabel: `Copy the prices of ${row.title}` }, "Copy");
  const prices = `${row.ask_yes.toFixed(2)} / ${row.ask_no.toFixed(2)}`;
  copy.addEventListener("click", () => {
    const told = (words) => () => (copy.textContent = words);
    navigator.clipboard?.writeText(prices).then(told("Copied"), told("Not copied"));
  });
  return el("span", { className: "place" }, el("span", {}, `Yes ${cents(row.ask_yes)}, No ${cents(row.ask_no)}`), copy);
}

function summary(state) {
  const facts = [
    ["Markets that pay", count(state.markets)],
    ["Paid out a day", money(state.pool, 0)],
    ["Markets looked at", count(state.rows.length)],
    ["Best ten together", `${money(state.top10, 0)} a day`],
  ];
  const told = state.progress
    ? `Reading the books: ${state.progress[0]} of ${state.progress[1]}.`
    : state.missed ? `${plural(state.missed, "market")} could not be read.` : "";
  return el("section", { className: "panel" },
    el("dl", { className: "facts first" }, facts.map(([title, value]) => el("div", {}, el("dt", {}, title), el("dd", {}, value)))),
    el("p", { className: "muted about" }, "Pools are shared out at midnight UTC. A share is an estimate from the orders already in the book. To sell at the prices shown, first turn dollars into Yes and No. updown places no order, and an order that is filled can lose more than it earns."),
    told ? el("p", { className: "reason" }, told) : null,
  );
}

function best(rows, now) {
  const chosen = rows.filter((row) => !row.book_empty && row.kind !== "sport-live").slice(0, 3);
  return el("div", { className: "best" }, chosen.map((row) =>
    el("section", { className: "panel" },
      el("h2", {}, row.title),
      el("p", { className: "big mid" }, smallDollars(row.exp_200)),
      el("p", { className: "muted" }, "a day with 200 shares"),
      el("dl", { className: "facts one" },
        [["Pool a day", money(row.pool, 0)], ["Share", `${row.part_200_pct}%`], ["Sell at", `Yes ${cents(row.ask_yes)}, No ${cents(row.ask_no)}`]]
          .map(([title, value]) => el("div", {}, el("dt", {}, title), el("dd", {}, value))),
      ),
      el("div", { className: "foot" }, badge(row), el("div", {}, times(row, now))),
    ),
  ));
}

function line(row, now) {
  const cell = (label, ...content) => el("td", { "data-label": label }, ...content);
  return el("tr", {},
    el("td", {},
      el("div", { className: "title" }, el("b", {}, row.title)),
      el("div", { className: "what" }, badge(row), row.advice ? el("small", {}, row.advice) : null),
    ),
    cell("Pool a day", money(row.pool, 0), el("small", {}, `from ${count(row.min_size)} shares`), el("small", {}, `within ${row.max_spread_c}¢`)),
    cell("Price", row.mid === null ? "--" : cents(row.mid), el("small", {}, row.spread_c === null ? "" : `spread ${row.spread_c}¢`)),
    cell("Sell at", place(row)),
    cell("Share", `${row.part_200_pct}%`, el("meter", { min: 0, max: 100, value: row.part_200_pct }), el("small", {}, `smallest: ${row.part_min_pct}%`)),
    cell("A day", el("b", {}, smallDollars(row.exp_200)), el("small", {}, `smallest: ${smallDollars(row.exp_min)}`)),
    cell("Time", times(row, now)),
  );
}

function list(state) {
  const body = el("tbody", {});
  const chips = el("div", { className: "chips" });
  const heads = [["Market"], ["Pool a day", "pool"], ["Price", "mid"], ["Sell at"], ["Share", "part_200_pct"], ["A day", "exp_200"], ["Time", "end"]];
  const head = el("tr", {});
  const none = say("No market like this now.");

  function fill() {
    const wanted = text.trim().toLowerCase();
    const rows = state.rows.filter((row) => (!kind || row.kind === kind) && row.title.toLowerCase().includes(wanted));
    // A market without the value goes last, whichever way the list is turned.
    rows.sort((a, b) => {
      if (a[sort] === null || b[sort] === null) return (a[sort] === null) - (b[sort] === null);
      return rising ? a[sort] - b[sort] : b[sort] - a[sort];
    });
    body.replaceChildren(...rows.map((row) => line(row, state.now)));
    none.hidden = rows.length > 0;
    chips.replaceChildren(...KINDS.map(([key, words]) => {
      const many = key ? state.rows.filter((row) => row.kind === key).length : state.rows.length;
      return el("button", { type: "button", className: key === kind ? "chip on" : "chip", ariaPressed: String(key === kind), onclick: () => { kind = key; fill(); } }, `${words} ${many}`);
    }));
    head.replaceChildren(...heads.map(([words, key]) => {
      if (!key) return el("th", { scope: "col" }, words);
      const on = sort === key;
      return el("th", { scope: "col", ariaSort: on ? (rising ? "ascending" : "descending") : "none" },
        el("button", { type: "button", className: "quiet", onclick: () => order(key, on ? !rising : false) }, words, on ? (rising ? " ↑" : " ↓") : ""));
    }));
    picker.value = sort;
    turn.textContent = rising ? "Smallest first" : "Biggest first";
  }

  function order(key, up) {
    sort = key;
    rising = up;
    fill();
  }

  const search = el("input", { type: "search", placeholder: "Find a market", ariaLabel: "Find a market", value: text, oninput: (e) => { text = e.target.value; fill(); } });
  const picker = el("select", { ariaLabel: "Sort by" }, SORTS.map(([value, words]) => el("option", { value }, words)));
  picker.addEventListener("change", () => {
    order(picker.value, rising);
    picker.blur();
  });
  const turn = el("button", { type: "button", onclick: () => order(sort, !rising) });
  fill();
  return el("section", { className: "panel" },
    el("div", { className: "tools" }, search, el("label", {}, "Sort by ", picker), turn),
    chips,
    el("div", { className: "wide" }, el("table", {}, el("thead", {}, head), body)),
    none,
  );
}

const page = (...content) => el("div", { className: "stack rewards-page" }, ...content);

export const rewards = {
  draw(state) {
    if (!state.rows.length) {
      const words = !state.running
        ? "Press Start: updown reads the markets that pay and their books, again every five minutes. It takes about a minute."
        : state.progress ? `Reading the books: ${state.progress[0]} of ${state.progress[1]}.` : "Looking for the markets that pay.";
      return page(el("section", { className: "panel" }, say(words)));
    }
    return page(summary(state), best(state.rows, state.now), list(state));
  },
};
