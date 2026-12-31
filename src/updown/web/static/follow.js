// One bot in detail: what it does now, then the numbers of its past.

import { bars, bookChart, coinChart, moneyChart, oddsChart } from "./charts.js";
import { ask, cents, clock, clockSeconds, coin, count, day, draw, el, gain, money, percent, plural, say, tabs } from "./dom.js";
import { eventCells } from "./strategies.js";

const LIVE = 2000; // milliseconds between two looks at the bot
const PAST = 15000; // and between two readings of its whole past
const STATUS = { running: "Running", paused: "Paused", stopped: "Stopped", halted: "Stopped by a limit", lost: "No news" };
const RESULTS = [["all", "All"], ["won", "Won"], ["lost", "Lost"], ["open", "Open"]];
const FEEDS = { book: "book", oracle: "oracle", binance: "Binance" };
const DAYS = 14;
const ROWS = 50;

const known = (value, show) => (value === null || value === undefined ? "--" : show(value));
const sideName = (side) => el("span", { className: side }, side === "up" ? "Up" : "Down");
const exact = (value) => known(value, (v) => cents(Math.round(v * 1000) / 1000));
const wait = (ms) => (ms === null || ms === undefined ? "--" : `${count(Math.round(ms))} ms`);
const signed = (value) => el("span", { className: value > 0 ? "up" : value < 0 ? "down" : "" }, known(value, gain));
const date = (text) =>
  new Date(`${text}T00:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

const facts = (rows, extra = "") =>
  el("dl", { className: `facts ${extra}` }, rows.filter(Boolean).map(([name, value, about]) =>
    el("div", { title: about }, el("dt", {}, name), el("dd", {}, value))));

const table = (head, rows, extra = {}) =>
  el("div", { className: "scroll" },
    el("table", extra,
      head ? el("thead", {}, el("tr", {}, head.map(([name, style]) => el("th", { className: style || "" }, name)))) : null,
      el("tbody", {}, rows)));

export function follow(page, about, id) {
  const top = el("div", { className: "picks" });
  const warn = el("div", { className: "stack", role: "alert" });
  const totals = el("section", { className: "panel" });
  const market = el("section", { className: "panel" });
  const sees = el("section", { className: "panel" });
  const book = el("section", { className: "panel" });
  const now = el("div", { className: "split" }, market, sees);
  const purse = el("section", { className: "panel" });
  const below = el("div", {}, purse, book);
  const curves = el("section", { className: "panel" });
  const series = el("div", { className: "stack" });
  const replay = el("section", { className: "panel", hidden: true });
  const trades = el("section", { className: "panel" });
  page.append(top, warn, totals, now, below, curves, series, replay, trades);
  top.append(el("a", { className: "back", href: "#bots" }, "All bots"));
  // A panel is shown once there is something to put in it.
  totals.hidden = now.hidden = below.hidden = curves.hidden = trades.hidden = true;

  const query = `id=${encodeURIComponent(id)}`;
  const timers = {};
  let gone = false;
  let report = null;
  let windows = []; // when the strategy buys, to shade the charts
  let filter = "all";
  let shown = ROWS;

  // Ask again and again, and draw only what changed.
  async function repeat(name, path, every, show, fail) {
    let before = "";
    const again = async () => {
      try {
        const found = await ask(path);
        if (gone) return;
        const text = JSON.stringify(found);
        if (text !== before) show(found);
        before = text;
      } catch (problem) {
        if (gone) return;
        before = "";
        fail(problem);
      }
      timers[name] = setTimeout(again, every);
    };
    await again();
  }

  function drawTop(bot) {
    top.replaceChildren(
      el("a", { className: "back", href: `#bots/${encodeURIComponent(id)}` }, "All bots"),
      el("h1", {}, [bot.name, bot.preset && bot.preset !== "Original" ? `, ${bot.preset}` : ""].join("")),
      el("span", { className: bot.mode === "real" ? "mode real" : "mode" }, bot.mode === "real" ? "Real money" : "Paper"),
      el("span", { className: "muted" }, [
        bot.asset ? `${about.assets[bot.asset]} ${bot.minutes} min` : "",
        STATUS[bot.status] || bot.status,
      ].filter(Boolean).join(", ")),
    );
  }

  function drawNow(found) {
    drawTop(found);
    const banners = [...found.banners, found.status === "halted" && found.reason].filter(Boolean);
    warn.replaceChildren(...banners.map((text) => el("p", { className: "panel alert" }, text)));
    drawPurse(found);
    below.hidden = false;
    const m = found.market;
    const levels = Boolean(m?.bids && m?.asks);
    now.hidden = !m;
    book.hidden = !levels;
    below.className = levels ? "split" : "";
    if (!m) return;
    const left = Math.max(0, Math.round(m.end - found.time));
    const distance = m.strike && m.price ? m.price - m.strike : null;
    const lines = found.lines;
    const fills = found.events.filter((e) => e.kind === "fill" && e.side !== "both");
    const last = lines.at(-1);
    windows = found.strategy.windows || [];
    market.replaceChildren(
      el("div", { className: "head" },
        el("div", {},
          el("div", { className: "big" }, `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`),
          el("p", { className: "muted" }, `left, ${clock(m.start)} to ${clock(m.end)}`)),
        el("div", {},
          el("h1", { className: distance < 0 ? "down" : "up" }, known(distance, gain)),
          el("p", { className: "muted" }, "from the price to beat")),
        el("div", { className: "end" },
          el("h1", {}, coin(m.price)),
          el("p", { className: "muted" }, `to beat ${coin(m.strike)}`))),
      coinChart(m, lines),
      lines.some((l) => l.binance) ? el("p", { className: "muted" }, el("small", {}, "Line: the price that decides. Dotted: Binance.")) : "",
      oddsChart(m, lines, fills, windows),
      el("p", { className: "muted" }, el("small", {}, [
        "Line: price of Up.",
        last && last.fair !== null ? " Dotted: fair price." : "",
        windows.length ? " Shaded: when it buys." : "",
      ])),
    );
    drawSees(found);
    if (!levels) return;
    const spread = m.bids.length && m.asks.length ? m.asks[0][0] - m.bids[0][0] : null;
    book.replaceChildren(
      el("h2", {}, "Order book"),
      el("div", { className: "book" }, bookChart(m.bids, m.asks)),
      el("p", { className: "muted" }, `Spread ${exact(spread)}`),
    );
  }

  function drawPurse(found) {
    const s = found.strategy;
    const amount = (name, value) => value !== undefined && [name, money(value)];
    purse.replaceChildren(
      el("h2", {}, id.startsWith("paper-") ? "Money" : "This run"),
      facts([
        amount("Left", s.cash),
        amount("Started with", s.first_cash),
        amount("Fees", s.fees),
        s.trades !== undefined && ["Orders filled", count(s.trades)],
      ], "tight"),
      ...found.limits.map(({ name, used, max }) =>
        el("div", { className: "limit" }, el("span", {}, name), el("b", {}, `${money(used)} of ${money(max, 0)}`), el("meter", { min: 0, max, value: used }))),
    );
  }

  function drawSees(found) {
    const m = found.market;
    const s = found.strategy;
    const held = (s.open || []).filter((o) => o.market === m.slug)
      .map((o) => `${o.shares.toFixed(1)} ${o.side === "up" ? "Up" : "Down"} at ${exact(o.price)}`);
    const sending = (s.sending || []).map((o) =>
      `${o.action === "buy" ? "Buy" : "Sell"} ${o.side === "up" ? "Up" : "Down"} at ${exact(o.price)}`);
    const feeds = Object.entries(found.feeds || {})
      .map(([name, ms]) => `${FEEDS[name] || name}\u00a0${(ms / 1000).toFixed(1)}\u00a0s`).join(", ");
    const last = found.lines.at(-1);
    const bid = m.bids?.[0]?.[0] ?? last?.bid ?? null;
    const sold = m.asks?.[0]?.[0] ?? last?.ask ?? null;
    const up = bid === null || sold === null ? null : (bid + sold) / 2 >= 0.5;
    sees.replaceChildren(
      el("h2", {}, "What it sees"),
      facts([
        up !== null && ["Favorite", `${up ? "Up" : "Down"} at ${exact(up ? sold : 1 - bid)}`],
        m.strike && m.price && ["Distance", `${(((m.price - m.strike) / m.strike) * 1e4).toFixed(1)} bp`],
        m.binance && ["Binance", coin(m.binance)],
        m.fair !== null && m.fair !== undefined && ["Fair price of Up", percent(m.fair)],
        m.chance !== null && m.chance !== undefined && Math.abs(m.chance - m.fair) > 0.0005 && ["With its caution", percent(m.chance)],
        ["Holds in this market", held.join(", ") || "Nothing"],
        sending.length && ["On its way", sending.join(", ")],
        s.entries !== undefined && ["Orders in this market", count(s.entries)],
        feeds && ["Feeds", feeds],
      ], "one"),
      s.waits?.length ? el("h2", { className: "next" }, "Waits for") : "",
      s.waits?.length
        ? table(null, s.waits.map((w) =>
            el("tr", {},
              el("td", { className: w.met ? "strong" : "muted" }, w.met ? "Yes" : "No"),
              el("td", {}, w.name, el("small", { className: "under" }, w.want)),
              el("td", { className: "number" }, w.now))))
        : "",
    );
  }

  function drawPast(found) {
    report = found;
    totals.hidden = trades.hidden = false;
    const note = id.startsWith("paper-")
      ? el("p", { className: "muted about" }, "A paper bot keeps its last 200 events: the orders below are only the latest ones.")
      : "";
    totals.replaceChildren(
      el("h2", {}, "Results"),
      found.markets
        ? facts([
            ["Today (UTC)", signed(found.today)],
            ["Since the start", signed(found.total)],
            ["Highest total", money(found.highest)],
            ["Worst fall", money(found.worst_fall), "The largest drop from a top of the total"],
            ["Fall now", money(found.fall_now)],
            ["Markets won", `${found.won} of ${found.markets}, ${percent(found.win_rate)}`],
            found.fees && ["Fees", money(found.fees)],
            found.no_result.markets && ["Without a result", `${money(found.no_result.paid)} in ${plural(found.no_result.markets, "market")}`,
              "The result never came: this money is not in the totals. Check the account."],
          ], "tight")
        : say("No finished market yet."),
      note,
    );
    curves.hidden = !found.markets;
    if (found.markets) {
      curves.replaceChildren(
        el("h2", {}, "Profit"),
        moneyChart(found.curve),
        el("h2", { className: "next" }, "Fall from the top"),
        moneyChart(found.falls, { height: 130, name: "Fall of the total from its top" }),
      );
    }
    series.replaceChildren(...found.series.map(drawSeries));
    drawTrades();
  }

  function drawSeries(s) {
    const e = s.execution;
    const part = (value) => known(value, percent);
    const items = (rows, label, long) => rows.map((r) => ({
      label: label(r),
      value: r.profit,
      tip: [long(r), gain(r.profit), plural(r.markets, "market")],
    }));
    const hour = (n) => String(n).padStart(2, "0");
    return el("section", { className: "panel" },
      el("h2", {}, `${about.assets[s.asset] || s.asset}, ${s.minutes} minutes`),
      s.markets
        ? facts([
            ["Profit", signed(s.profit)],
            ["Markets", count(s.markets)],
            ["Won and lost", `${s.won} and ${s.lost}`],
            ["Per market", known(s.per_market, gain)],
            ["Best and worst", `${known(s.best, gain)} and ${known(s.worst, gain)}`],
            ["Margin per share", known(s.per_share, exact)],
            ["Highest total", money(s.highest)],
            ["Worst fall", money(s.worst_fall)],
            ["Profit against noise (t)", known(s.t, (t) => t.toFixed(1)), "Average profit of a market against how much it varies. Under 2, luck alone can explain it."],
          ], "tight")
        : "",
      el("div", { className: "halves" },
        el("div", {},
          el("h2", { className: "next" }, "Orders"),
          facts([
            ["Sent", count(e.orders)],
            ["Filled and refused", `${count(e.filled)} and ${count(e.refused)}`],
            ["Part refused", part(e.refused_part)],
            e.not_sent && ["Stopped by a limit", count(e.not_sent)],
            ["Delay, half under", wait(e.delay)],
            ["Delay, 9 in 10 under", wait(e.delay_p90)],
            ["Longest delay", wait(e.delay_max)],
            ["Price seen", exact(e.seen)],
            ["Price asked", exact(e.asked)],
            ["Price paid", exact(e.paid)],
            ["Paid above the price seen", exact(e.slip)],
            ["Edge promised", exact(e.edge_promised), "Chance announced, less the price and the fee, per share"],
            ["Edge obtained", exact(e.edge_obtained), "How often that side won, less the price and the fee"],
          ], "one")),
        el("div", {}, el("h2", { className: "next" }, "Chance announced, and what happened"), calibration(s.calibration))),
      s.days.length ? el("h2", { className: "next" }, `By day (UTC)${s.days.length > DAYS ? `, last ${DAYS}` : ""}`) : "",
      s.days.length ? bars(items(s.days.slice(-DAYS), (r) => date(r.day), (r) => date(r.day))) : "",
      s.markets ? el("h2", { className: "next" }, "By hour of the day (UTC)") : "",
      s.markets ? bars(items(s.hours, (r) => hour(r.hour), (r) => `${hour(r.hour)}:00 to ${hour((r.hour + 1) % 24)}:00 UTC`), { height: 160 }) : "",
    );
  }

  // For each slice of announced chance: the bar is what happened, the line what was
  // announced and the dot the price paid.
  function calibration(slices) {
    if (!slices.length) return say("No chance was written with the orders of this bot.");
    const x = (value) => 4 + value * 172;
    const picture = (s) => draw(180, 18,
      `<line x1="${x(0)}" x2="${x(1)}" y1="9" y2="9" class="grid"/>` +
      `<rect x="${x(0)}" y="5" width="${x(s.happened) - x(0)}" height="8" rx="2" class="bar"/>` +
      `<line x1="${x(s.announced)}" x2="${x(s.announced)}" y1="1" y2="17" class="strike"/>` +
      `<circle cx="${x(s.paid)}" cy="9" r="4" class="dot plain"/>`,
      { class: "calib", role: "img", "aria-label": "Announced, happened and paid" });
    const head = [["Chance"], ["Orders", "number"], ["Announced", "number"], ["Won", "number"], ["Paid", "number"], ["", "hide"]];
    return el("div", {},
      table(head, slices.map((s) =>
        el("tr", {},
          el("td", {}, `${percent(s.from)} to ${percent(s.to)}`),
          el("td", { className: "number" }, count(s.orders)),
          el("td", { className: "number" }, percent(s.announced)),
          el("td", { className: "number" }, percent(s.happened)),
          el("td", { className: "number" }, exact(s.paid)),
          el("td", { className: "hide" }, picture(s))))),
      el("p", { className: "muted hide" }, el("small", {}, "Bar: won. Line: chance announced. Dot: price paid.")),
    );
  }

  function drawTrades() {
    const rows = report.trades.filter((t) => filter === "all" || t.result === filter);
    const pick = tabs(RESULTS, filter, (value) => { [filter, shown] = [value, ROWS]; drawTrades(); }, "Result");
    const several = report.series.length > 1;
    const head = [
      ["When"], ...(several ? [["Market", "hide"]] : []), ["Order"], ["Paid", "number"], ["Shares", "number hide"],
      ["Chance", "number hide"], ["Edge", "number hide"], ["Delay", "number hide"], ["Left", "number hide"], ["Result", "hide"], ["Market profit", "number"],
    ];
    trades.replaceChildren(
      el("div", { className: "row" }, el("h2", {}, "Orders filled"), pick),
      rows.length
        ? table(head, rows.slice(0, shown).map((t) => tradeRow(t, several)), { className: "click orders" })
        : say("Nothing here yet."),
      rows.length > shown
        ? el("div", { className: "buttons" }, el("button", { type: "button", onclick: () => { shown += 4 * ROWS; drawTrades(); } }, "Show more"))
        : "",
    );
  }

  function tradeRow(t, several) {
    const edge = t.fair === null ? null : t.fair - t.price - t.fee / t.shares;
    const [asset, , minutes] = t.market.split("-");
    const cell = (value, style = "number hide") => el("td", { className: style }, value);
    const open = () => drawReplay(t.market);
    return el("tr", { tabIndex: 0, onclick: open, onkeydown: (event) => event.key === "Enter" && open() },
      cell(`${day(t.time)}, ${clock(t.time)}`, ""),
      several ? cell(`${asset.toUpperCase()} ${parseInt(minutes, 10)} min`, "hide") : null,
      el("td", {}, t.action === "buy" ? "Buy " : "Sell ", sideName(t.side)),
      cell(exact(t.price), "number"),
      cell(t.shares.toFixed(1)),
      cell(known(t.fair, percent)),
      cell(exact(t.action === "buy" ? edge : null)),
      cell(wait(t.delay)),
      cell(`${t.left} s`),
      cell({ won: "Won", lost: "Lost", open: "Open" }[t.result] || "No result", "hide"),
      cell(known(t.profit, gain), "number strong"),
    );
  }

  function asked(event) {
    const what = event.side === "both" ? event.text : [
      `Asked to ${event.action} `, sideName(event.side), ` at ${exact(event.price)}`,
      event.fair ? `, chance ${percent(event.fair)}` : "",
    ];
    return [el("td", { className: "muted" }, clockSeconds(event.time)), el("td", { colSpan: 2, className: "muted" }, what)];
  }

  async function drawReplay(slug) {
    replay.hidden = false;
    replay.replaceChildren(say("Reading the market..."));
    replay.scrollIntoView({ block: "nearest" });
    const close = el("button", { type: "button", className: "quiet", onclick: () => (replay.hidden = true) }, "Close");
    try {
      const told = await ask(`follow/market?${query}&market=${encodeURIComponent(slug)}`);
      if (gone) return;
      const m = told.market;
      const fills = told.events.filter((e) => e.kind === "fill" && e.side !== "both");
      replay.replaceChildren(
        el("div", { className: "row" },
          el("h2", {}, `${day(m.start)}, ${clock(m.start)} to ${clock(m.end)}${m.winner ? `, ${m.winner === "up" ? "Up" : "Down"} won` : ""}`),
          close),
        coinChart(m, told.lines),
        oddsChart(m, told.lines, fills, windows),
        table(null, told.events.map((event) => el("tr", {}, event.kind === "order" && event.price ? asked(event) : eventCells(event)))),
      );
    } catch {
      replay.replaceChildren(el("div", { className: "row" }, say("This market was not recorded."), close));
    }
    replay.scrollIntoView({ block: "nearest" });
  }

  const fail = (problem) => {
    warn.replaceChildren(el("p", { className: "panel alert" }, problem.message));
  };
  repeat("live", `follow/live?${query}`, LIVE, drawNow, fail);
  repeat("past", `follow?${query}`, PAST, drawPast, fail);
  return () => {
    gone = true;
    Object.values(timers).forEach(clearTimeout);
  };
}
