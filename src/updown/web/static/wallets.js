// The trading of any wallet, from the public pages of Polymarket.

import { bars, profitChart, timeAxis } from "./charts.js";
import { ask, cents, clock, count, day, el, gain, hideTip, money, plural, say, tabs } from "./dom.js";

const LOOK = 1500;
const SHOWN = 20;
const TABLES = [
  ["price", "Price paid"],
  ["time_left", "Time left"],
  ["role", "Waiting or taking"],
  ["size", "Size of the order"],
  ["hour", "Hour of the day"],
  ["family", "Kind of market"],
];

let table = "price";

export function wallets(page, about, [address]) {
  return address ? one(page, address) : all(page);
}

const short = (address) => `${address.slice(0, 6)}...${address.slice(-4)}`;

function all(page) {
  const input = el("input", { type: "text", placeholder: "0x...", spellcheck: false, autocomplete: "off", required: true, ariaLabel: "Address of the wallet" });
  const wrong = el("p", { className: "reason", role: "alert" });
  const list = el("div", { className: "lanes" });
  let timer = 0;
  let gone = false;
  const send = async (event) => {
    event.preventDefault();
    try {
      await ask("wallets", { address: input.value.trim() });
      input.value = "";
      wrong.textContent = "";
      look();
    } catch (problem) {
      wrong.textContent = problem.message;
    }
  };
  page.append(
    el("section", { className: "panel" },
      el("h1", {}, "How does this wallet trade?"),
      el("p", { className: "muted about" }, "Paste the address of any Polymarket wallet. updown reads its public trades and shows what it made, how, and at which moment of the markets."),
      el("form", { className: "search", onsubmit: send }, input, el("button", { type: "submit", className: "main" }, "Analyze")),
      wrong,
    ),
    list,
  );
  async function look() {
    clearTimeout(timer);
    try {
      const { jobs, wallets: saved } = await ask("wallets");
      if (gone) return;
      const rows = jobs.map((job) =>
        el("div", { className: "lane wallet" },
          el("span", { className: "who" }, el("b", {}, short(job.address)), el("small", {}, job.state === "error" ? job.error : `${job.message}, ${job.percent}%`)),
          job.state === "error"
            ? el("button", { type: "button", className: "quiet", onclick: () => remove(job.address) }, "Remove")
            : el("meter", { min: 0, max: 100, value: job.percent }),
        ),
      );
      rows.push(
        ...saved.map((w) =>
          el("a", { className: "lane wallet", href: `#wallets/${w.address}` },
            el("span", { className: "who" }, el("b", {}, w.name || short(w.address)), el("small", {}, `${short(w.address)}, ${w.families.join(", ").replaceAll("_", " ")}`)),
            el("span", { className: "muted" }, `${plural(w.trades, "trade")} in ${plural(w.markets, "market")}, ${money(w.volume, 0)} traded`),
            el("span", { className: "gain" }, el("b", {}, gain(w.pnl_total, 0)), el("small", {}, w.winrate === null ? "" : `${Math.round(w.winrate)}% won`)),
          ),
        ),
      );
      list.replaceChildren(...(rows.length ? rows : [el("section", { className: "panel" }, say("The wallets you analyze stay here."))]));
      timer = setTimeout(look, jobs.some((job) => job.state === "running") ? LOOK : LOOK * 6);
    } catch (problem) {
      list.replaceChildren(say(problem.message));
    }
  }
  async function remove(name) {
    await fetch(`/api/wallets/${name}`, { method: "DELETE" });
    look();
  }
  look();
  return () => {
    gone = true;
    clearTimeout(timer);
  };
}

function one(page, address) {
  ask(`wallets/${address}`).then(
    (w) => draw(page, w),
    (problem) => page.replaceChildren(el("section", { className: "panel" }, say(problem.message), el("a", { href: "#wallets" }, "Back to the wallets"))),
  );
}

function draw(page, w) {
  const s = w.summary;
  const name = w.profile.name || w.profile.pseudonym || short(w.wallet);
  const pct = (value) => (value === null ? "--" : `${Math.round(value)}%`);
  const left = (seconds) => (seconds === null ? "--" : seconds < 120 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`);
  const facts = [
    ["Markets", `${count(s.markets)}, ${pct(s.winrate)} won`],
    ["Traded", money(s.volume, 0)],
    ["Gain per share", s.cents_per_share === null ? "--" : `${s.cents_per_share.toFixed(1)}¢`],
    ["Waiting orders", pct(s.maker_volume_pct)],
    ["Typical trade", s.median_trade_usd === null ? "--" : money(s.median_trade_usd)],
    ["First trade", `${left(s.first_trade_left_median)} before the end`],
    ["Fees paid", money(s.fees)],
    ["Rebates", money(s.rebates)],
    ["Worst fall", money(s.drawdown)],
    ["Days in profit", `${s.green_days} of ${s.green_days + s.red_days}`],
    ["Buys both sides", pct(s.both_sides_pct)],
    ["Three best markets", `${pct(s.top3_pct)} of the wins`],
  ];
  const curve = w.curve.map(([time, total]) => [time, total]);
  const breakdown = el("section", { className: "panel" });
  const drawTable = () => {
    const rows = w.tables[table] || [];
    breakdown.replaceChildren(
      el("h2", { className: "spaced" }, "Where the money comes from"),
      tabs(TABLES, table, (value) => { table = value; hideTip(); drawTable(); }, "Table"),
      rows.length
        ? bars(rows.map((r) => ({ label: String(r.key).replace("btc_", "btc ").replaceAll("_", " "), value: r.pnl_total, tip: [String(r.key).replaceAll("_", " "), `${gain(r.pnl_total)}, ${plural(r.trades, "trade")}`, r.winrate === null ? "" : `${Math.round(r.winrate)}% of the buys won`] })), { width: 1320 })
        : say("Nothing to show."),
    );
  };
  drawTable();
  const outcome = (m, i) => m.outcomes[i] || (i ? "No" : "Yes");
  const rows = w.markets.slice(0, SHOWN).map((m) =>
    el("tr", {},
      el("td", { className: "muted" }, m.end ? `${day(m.end)}, ${clock(m.end)}` : ""),
      el("td", { className: "title" }, m.title || m.slug || "Unknown market"),
      el("td", { className: "hide" }, m.side === null ? "" : `${outcome(m, m.side)} at ${cents(Math.round((m.avg_buy[m.side] || 0) * 1000) / 1000)}`),
      el("td", { className: "muted hide" }, plural(m.trades, "trade")),
      el("td", { className: "number" }, m.result === "open" ? "open" : gain(m.pnl_total)),
    ),
  );
  page.replaceChildren(
    el("div", { className: "picks" },
      el("a", { href: "#wallets", className: "back" }, "All the wallets"),
      el("button", { type: "button", className: "quiet aside", onclick: async () => { await ask("wallets", { address: w.wallet }).catch(() => {}); location.hash = "#wallets"; } }, "Update"),
    ),
    el("section", { className: "panel detail" },
      el("div", { className: "head" },
        el("div", {}, el("div", { className: "big" }, gain(s.pnl_total, 0)), el("p", { className: "muted" }, `after fees and rebates, in ${plural(Math.max(1, Math.round(s.span_days)), "day")}`)),
        el("div", { className: "end" }, el("h1", {}, name), el("p", { className: "muted" }, short(w.wallet))),
      ),
      curve.length ? profitChart(curve, { height: 220 }) : say("No finished market yet."),
      curve.length ? el("div", { className: "axis" }, timeAxis(curve[0][0], curve.at(-1)[0]).map((x) => el("span", {}, x))) : null,
      el("dl", { className: "facts" }, facts.map(([key, value]) => el("div", {}, el("dt", {}, key), el("dd", {}, value)))),
      w.coverage.truncated ? el("p", { className: "muted" }, `Only the ${count(w.coverage.trades)} newest trades are counted.`) : null,
    ),
    breakdown,
    el("section", { className: "panel" }, el("h2", {}, "Latest markets"), el("table", {}, el("tbody", {}, rows))),
  );
}
