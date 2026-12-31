// Smart money: who wins on Polymarket, found in all its public trades.

import { ask, cents, clock, count, day, el, gain, money, plural, say, tabs } from "./dom.js";

const SORTS = [["score", "Score"], ["pnl", "Profit"], ["copy_pnl", "If copied"], ["n_trades", "Trades"]];
const COPY_SORTS = [["lag15", "15 s later"], ["lag1", "1 s later"], ["lag0", "At once"], ["kept", "Share kept"]];
const SHOWN = 120; // trades of the live list

let sortBy = "score";
let copySort = "lag15";
let feedTop = 0;
const analyzed = new Set(); // the wallets of the Wallets page

const none = (value) => value === null || value === undefined;
const short = (address) => `${address.slice(0, 6)}...${address.slice(-4)}`;
const signed = (value) => (none(value) ? "--" : gain(Math.round(value) || 0, 0));
const dollars = (value) => (none(value) ? "--" : money(value, 0));
const price = (value) => (none(value) ? "--" : cents(Math.round(value * 1000) / 1000));
const percent = (value) => (none(value) ? "--" : `${Math.round(value)}%`);
const when = (time) => `${day(time)}, ${clock(time)}`;
const bytes = (value) =>
  value < 1e6 ? `${Math.round(value / 1e3)} KB` : value < 1e9 ? `${(value / 1e6).toFixed(1)} MB` : `${(value / 1e9).toFixed(2)} GB`;

const panel = (...content) => el("section", { className: "panel smart" }, ...content);
const note = (text) => el("p", { className: "muted about" }, text);
const title = (text, ...beside) => el("div", { className: "row" }, el("h2", {}, text), ...beside);
const link = (address) => el("a", { href: `#more/smart/${address}`, title: address }, short(address));
const mark = (text, strong, why) => el("span", { className: strong ? "mode real" : "mode", title: why || "" }, text);
const td = (content, kind = "") => el("td", { className: kind }, content);
const number = (content, kind = "") => td(content, `number ${kind}`);
// A market, with what is said about it on a second line.
const market = (name, below, ...more) => td([name || "Unknown market", el("small", {}, below), ...more], "wrap");

// `heads` are [text, class, help].
function table(heads, rows, props = {}) {
  const head = heads.map(([text, kind = "", help]) => el("th", { className: kind, title: help || "" }, text));
  return el("div", { className: "wide" }, el("table", props, el("thead", {}, el("tr", {}, head)), el("tbody", {}, rows)));
}

// A line that opens the wallet.
const line = (address, ...cells) =>
  el("tr", { onclick: (event) => !event.target.closest("a, button") && (location.hash = `#more/smart/${address}`) }, cells);

function copyButton(address) {
  const button = el("button", {
    type: "button",
    className: "quiet copy",
    title: "Copy the address",
    onclick: async () => {
      await navigator.clipboard.writeText(address);
      button.textContent = "Copied";
      setTimeout(() => (button.textContent = "Copy"), 1200);
    },
  }, "Copy");
  return button;
}

function figures(state) {
  const { counts, wallets, copy } = state;
  const confirmed = wallets.filter((w) => w.score > 0).length;
  const copied = copy.length ? copy.reduce((sum, c) => sum + (c.lag15 || 0), 0) : null;
  const items = [
    ["Wallets seen", count(counts.wallets), `${count(wallets.length)} ranked, ${state.least_trades} trades or more`],
    ["Trades seen", count(counts.trades), `${count(state.new)} new since updown started`],
    ["Markets covered", count(counts.markets), `${count(counts.resolved)} with a result`],
    ["Confirmed wallets", count(confirmed), "they won in both periods"],
    ["Profit if copied", signed(copied), "15 s late, fees included"],
  ];
  return panel(el("dl", { className: "facts figures" }, items.map(([name, value, below]) => el("div", {}, el("dt", {}, name), el("dd", {}, value, el("small", {}, below))))));
}

function collection(state) {
  const { counts, disk } = state;
  const done = counts.markets ? (100 * counts.resolved) / counts.markets : 0;
  return panel(
    title("Collection", el("span", { className: "muted" }, state.phase)),
    el("meter", { min: 0, max: 100, value: done, ariaLabel: "Markets with a result" }),
    el("p", {}, `${count(counts.resolved)} of ${plural(counts.markets, "market")} have a result`),
    note(
      "Trades are followed as they happen, at most 12 requests a second. Nothing is read from before the start: the public pages keep only the end of the history of a busy wallet, so it would show sales without their buys. A profit is final once the market has its result: minutes for Up or Down markets, days for sport and politics.",
    ),
    note(
      `${bytes(disk.bytes)} on this disk. Trades older than 24 hours are compressed (${count(counts.archived)} so far). Past ${disk.limit / 1e9} GB of them, the oldest are dropped.`,
    ),
    state.refused ? note(`${plural(state.refused, "trade")} left out: Polymarket did not say which side.`) : null,
    state.notes.map((text) => el("p", { className: "reason" }, text)),
  );
}

function candidates(state) {
  const place = panel();
  const fill = () => {
    const rows = [...state.wallets].sort((a, b) => (b[sortBy] ?? -1e18) - (a[sortBy] ?? -1e18));
    const most = Math.max(1, ...rows.map((w) => w.score));
    const heads = [
      ["Wallet"],
      ["Trades", "number hide"],
      ["Profit seen", "number", "From the trades seen here, markets with a missing buy left out"],
      ["Portfolio", "number hide", "The whole wallet, as Polymarket gives it"],
      ["Open gain", "number hide", "Gain of all its open positions, as Polymarket gives it"],
      ["Won", "number", "Share of its markets that made money"],
      ["Score", "number", "Profit of the last period, lowered when one market makes most of it"],
    ];
    const lines = rows.map((w) =>
      line(
        w.address,
        td([link(w.address), copyButton(w.address), w.tag ? el("div", {}, mark(w.tag, w.tag === "confirmed", w.why)) : ""]),
        number(count(w.n_trades), "hide"),
        number(signed(w.pnl)),
        number(dollars(w.pm_value), "hide"),
        number(signed(w.pm_latent), "hide"),
        number(percent(w.winrate)),
        number([w.score.toFixed(2), el("meter", { min: 0, max: most, value: w.score })]),
      ),
    );
    place.replaceChildren(
      title("Candidate wallets", tabs(SORTS, sortBy, (value) => { sortBy = value; fill(); }, "Sort the wallets")),
      rows.length
        ? table(heads, lines, { className: "click" })
        : say("No wallet to rank yet. They show up once updown has seen enough of their trades."),
      note(
        "A wallet is confirmed only if it also made money in a period that did not serve to pick it: the last 40% of the time followed. Among thousands of wallets, the best by profit alone are mostly lucky ones.",
      ),
    );
  };
  fill();
  return place;
}

function latest(trades) {
  const list = el(
    "div",
    { className: "feed", onscroll: () => (feedTop = list.scrollTop) },
    trades.slice(0, SHOWN).map((t) =>
      el("div", { className: "trade" },
        el("b", {}, t.side === "BUY" ? "Buy" : "Sell"),
        el("div", {},
          el("div", {}, t.market || "Unknown market"),
          el("small", {}, link(t.address), t.outcome ? `, ${t.outcome}` : ""),
        ),
        el("div", { className: "number" }, money(t.usd, 0), el("small", {}, price(t.price))),
      ),
    ),
  );
  // Stay where the reader was, the page is drawn again every few seconds.
  queueMicrotask(() => (list.scrollTop = feedTop));
  return panel(
    title("Latest trades", el("span", { className: "muted" }, `${count(Math.min(trades.length, SHOWN))} shown`)),
    trades.length ? list : say("Waiting for the first trades."),
  );
}

function copies(state) {
  const place = panel();
  const share = (c) => (c.lag0 > 0 ? (c.lag15 || 0) / c.lag0 : null);
  const key = (c) => (copySort === "kept" ? share(c) : c[copySort]) ?? -1e18;
  const fill = () => {
    const rows = [...state.copy].sort((a, b) => key(b) - key(a));
    const heads = [
      ["Wallet"],
      ["At once", "number"],
      ["1 s later", "number"],
      ["5 s later", "number hide"],
      ["15 s later", "number"],
      ["30 s later", "number hide"],
      ["Share kept", "number hide", "What is left after 15 seconds"],
      ["Copy?", "number"],
    ];
    const lines = rows.map((c) =>
      line(
        c.address,
        td(link(c.address)),
        number(signed(c.lag0)),
        number(signed(c.lag1)),
        number(signed(c.lag5), "hide"),
        number(signed(c.lag15)),
        number(signed(c.lag30), "hide"),
        number(share(c) === null || none(c.lag15) ? "--" : percent(100 * share(c)), "hide"),
        number(mark(c.ok ? "yes" : "no", c.ok)),
      ),
    );
    place.replaceChildren(
      title("Could they be copied?", tabs(COPY_SORTS, copySort, (value) => { copySort = value; fill(); }, "Sort by delay")),
      rows.length ? table(heads, lines, { className: "click" }) : say("Nothing to measure while no wallet is confirmed."),
      note(
        "A trade is seen after it is done. Each confirmed wallet is played again 1, 5, 15 and 30 seconds later, at the first price then traded, with the taker fee of 0.07 x p x (1 - p) on Up or Down markets. A gain gone after one second cannot be copied by anyone. A gain still there after 15 seconds leaves time to a person.",
      ),
    );
  };
  fill();
  return place;
}

function agreement(rows) {
  const heads = [
    ["Market"],
    ["Wallets", "number", "Confirmed wallets on this side"],
    ["Against", "number", "Confirmed wallets on the other side"],
    ["Value", "number"],
  ];
  const lines = rows.map((a) =>
    el("tr", {},
      market(a.market, `${a.outcome || "One side"}, ${count(Math.round(a.shares))} shares, paid ${price(a.avg)}, now ${price(a.cur)}`),
      number(count(a.wallets)),
      number(count(a.against)),
      number(dollars(a.value)),
    ),
  );
  return panel(
    title("Where the best wallets agree"),
    rows.length ? table(heads, lines) : say("No market is held by two confirmed wallets now."),
  );
}

const holding = (p) => `${count(Math.round(p.shares))} ${p.outcome || "shares"} at ${price(p.avg)}, now ${price(p.cur)}`;
// On a phone the column of the wallet is hidden, so its name goes under the market.

function held(rows) {
  const heads = [["Wallet", "hide"], ["Market"], ["Value", "number"], ["Open gain", "number"]];
  const lines = rows.map((p) =>
    line(
      p.address,
      td(link(p.address), "hide"),
      market(p.title, holding(p), el("small", { className: "narrow" }, link(p.address))),
      number(dollars(p.value)),
      number(signed(p.latent)),
    ),
  );
  return panel(
    title("What the best wallets hold"),
    rows.length ? table(heads, lines, { className: "click" }) : say("No open position of a confirmed wallet is known yet."),
  );
}

function dropped(rows) {
  const heads = [["Wallet"], ["Best score", "number"], ["Confirmed", "number"]];
  const lines = rows.map((d) =>
    line(d.address, td([link(d.address), copyButton(d.address)]), number(d.best_score.toFixed(2)), number(`${d.hours} h ago`)),
  );
  return panel(
    title("Dropped lately"),
    table(heads, lines, { className: "click" }),
    note("Confirmed in the last 12 hours and not any more. The two periods move with time, so a wallet can leave without trading differently."),
  );
}

// The full analysis of a wallet is on the Wallets page.
function analysis(state, address) {
  if (state.demo) return el("span", { className: "muted" }, "The full analysis reads Polymarket, so it is not in the demo.");
  const place = el("span", {});
  const start = async () => {
    await ask("wallets", { address });
    location.hash = "#wallets";
  };
  const show = () =>
    place.replaceChildren(
      analyzed.has(address)
        ? el("a", { href: `#wallets/${address}`, className: "back" }, "Full analysis on the Wallets page")
        : el("button", { type: "button", className: "main", onclick: start }, "Analyze this wallet"),
    );
  show();
  ask("wallets").then(({ wallets }) => {
    analyzed.clear();
    for (const w of wallets) analyzed.add(w.address);
    show();
  }, () => {});
  return place;
}

function wallet(state) {
  const w = state.wallet;
  const back = el("div", { className: "picks" }, el("a", { href: "#more/smart", className: "back" }, "All of Smart money"));
  if (w.error) return [back, panel(el("h2", {}, short(w.address)), say(w.error), analysis(state, w.address))];
  const s = w.stats;
  const facts = [
    ["Traded", money(s.volume, 0)],
    ["Trades", count(s.n_trades)],
    ["Markets", count(s.n_markets)],
    ["With a result", count(s.n_settled)],
    ["Won", percent(s.winrate)],
    ["Best market", signed(s.best)],
    ["Worst market", signed(s.worst)],
    ["Fees", money(s.fees)],
    ["First trade seen", when(s.first_ts)],
    ["Last trade seen", when(s.last_ts)],
    ["Portfolio", dollars(w.pm_value)],
    ["Open gain", signed(w.pm_latent)],
    ["Score", w.row ? w.row.score.toFixed(2) : "not ranked"],
  ];
  const states = (m) => (m.resolved ? "result known" : m.flat ? "all sold" : "open");
  return [
    back,
    panel(
      el("div", { className: "head" },
        el("div", {}, el("div", { className: "big mid" }, signed(s.pnl)), el("p", { className: "muted" }, "after fees, in the trades seen here")),
        el("div", { className: "end" },
          el("h1", {}, short(w.address)),
          el("p", { className: "muted" }, copyButton(w.address), el("a", { href: `https://polymarket.com/profile/${w.address}`, target: "_blank", rel: "noopener" }, "Profile on Polymarket")),
        ),
      ),
      analysis(state, w.address),
      el("dl", { className: "facts" }, facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value)))),
      w.row && w.row.tag ? el("p", { className: "about" }, mark(w.row.tag, w.row.tag === "confirmed"), " ", w.row.why || "") : null,
    ),
    panel(
      title("Its markets, the worst and the best"),
      w.markets.length
        ? table(
            [["Market"], ["Trades", "number hide"], ["Profit", "number"], ["State", "number"]],
            w.markets.map((m) => el("tr", {}, td(m.title, "wrap"), number(count(m.trades), "hide"), number(signed(m.pnl)), number(states(m), "muted"))),
          )
        : say("No market with a known value."),
    ),
    w.positions.length
      ? panel(
          title("Open positions", el("span", { className: "muted" }, "all of them, as Polymarket gives them")),
          table(
            [["Market"], ["Value", "number"], ["Open gain", "number"]],
            w.positions.map((p) => el("tr", {}, market(p.title, holding(p), p.redeemable ? mark("to claim") : ""), number(dollars(p.value)), number(signed(p.latent)))),
          ),
        )
      : null,
    panel(
      title("Latest trades"),
      table(
        [["When", "hide"], ["Market"], ["Side"], ["Price", "number"], ["Amount", "number"]],
        w.trades.map((t) =>
          el("tr", {}, td(when(t.ts), "muted hide"), market(t.title, t.outcome), td(t.side === "BUY" ? "Buy" : "Sell"), number(price(t.price)), number(dollars(t.usd))),
        ),
      ),
    ),
  ];
}

export const smart = {
  query: (path) => (path[0] ? `wallet=${encodeURIComponent(path[0])}` : ""),
  draw(state) {
    if (state.wallet) return wallet(state);
    return [
      figures(state),
      collection(state),
      el("div", { className: "split tall" }, candidates(state), latest(state.trades)),
      copies(state),
      agreement(state.agreement),
      held(state.positions),
      state.demoted.length ? dropped(state.demoted) : null,
    ];
  },
};
