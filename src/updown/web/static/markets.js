// The live market.

import { tellStatus } from "./app.js";
import { bookChart, coinChart, oddsChart, pastChart } from "./charts.js";
import { ask, cents, coin, el, gain, money, say, tabs } from "./dom.js";

const LOOK = 500; // milliseconds between two questions to the server

let asset = "btc";
let minutes = 5;

export function markets(page, about) {
  const known = about.series;
  if (!known.some((s) => s.asset === asset && s.minutes === minutes)) ({ asset, minutes } = known[0]);
  const left = el("div", { className: "big" });
  const leftText = el("p", { className: "muted" });
  const [gap, price] = [el("h1", {}), el("h1", {})];
  const gapText = el("p", { className: "muted" });
  const strike = el("p", { className: "muted" });
  const [up, down] = [el("div", { className: "big mid" }), el("div", { className: "big mid" })];
  const charts = el("div", { className: "charts" });
  const book = el("div", { className: "book" });
  const mine = el("div", { className: "mine" });
  const past = el("div", {});
  const score = el("span", { className: "muted" });
  const pastTitle = el("h2", {});
  const pick = el("div", { className: "picks" });
  page.append(
    pick,
    el(
      "div",
      { className: "split tall" },
      el(
        "section",
        { className: "panel" },
        el(
          "div",
          { className: "head" },
          el("div", {}, left, leftText),
          el("div", {}, gap, gapText),
          el("div", { className: "end" }, price, strike),
        ),
        charts,
      ),
      el(
        "div",
        { className: "stack" },
        el(
          "div",
          { className: "pair" },
          el("section", { className: "panel" }, el("h2", { className: "up" }, "Up"), up),
          el("section", { className: "panel" }, el("h2", { className: "down" }, "Down"), down),
        ),
        el("section", { className: "panel" }, el("h2", {}, "Order book"), book),
        el("section", { className: "panel grow" }, el("h2", {}, "Your bots here"), mine),
      ),
    ),
    el("section", { className: "panel" }, el("div", { className: "row" }, pastTitle, score), past),
  );

  let slug = null;
  let lines = [];
  let last = null;
  let heard = 0;
  let timer = 0;
  let gone = false;

  function drawPicks() {
    const assets = [...new Set(known.map((s) => s.asset))];
    const lengths = known.filter((s) => s.asset === asset).map((s) => s.minutes);
    const change = (a, m) => {
      asset = a;
      minutes = known.some((s) => s.asset === a && s.minutes === m) ? m : known.find((s) => s.asset === a).minutes;
      [slug, lines, last] = [null, [], null];
      drawPicks();
      clearTimeout(timer);
      look();
      lookBack();
    };
    pick.replaceChildren(
      tabs(assets.map((a) => [a, a.toUpperCase()]), asset, (a) => change(a, minutes), "Coin"),
      tabs(lengths.map((m) => [m, `${m} min`]), minutes, (m) => change(asset, m), "Length"),
    );
  }

  async function look() {
    const wanted = `${asset}-${minutes}`;
    try {
      const since = lines.length ? lines.at(-1).time : 0;
      const now = await ask(`now?asset=${asset}&minutes=${minutes}&since=${since}`);
      if (gone || wanted !== `${asset}-${minutes}`) return;
      tellStatus(now);
      last = now;
      heard = performance.now();
      if (now.market && now.market.slug !== slug) {
        const fresh = slug === null || since > now.market.start ? 0 : since;
        slug = now.market.slug;
        if (fresh || since) {
          lines = [];
          timer = setTimeout(look, 0);
          lookBack();
          return;
        }
      }
      if (now.market) {
        const news = now.market.lines;
        lines = lines.filter((line) => !news.length || line.time < news[0].time).concat(news);
      }
      show(now);
    } catch (problem) {
      charts.replaceChildren(say(problem.message));
    }
    if (!gone) timer = setTimeout(look, LOOK);
  }

  function show(now) {
    const m = now.market;
    if (!m) {
      charts.replaceChildren(say(now.problem || "Waiting for the next market. The first one can take a few minutes."));
      for (const node of [gap, price, up, down]) node.textContent = "--";
      gapText.textContent = strike.textContent = "";
      book.replaceChildren();
    } else {
      const far = m.strike === null || m.price === null ? null : m.price - m.strike;
      const digits = m.price >= 100 ? 2 : m.price >= 1 ? 4 : 5;
      gap.textContent = far === null ? "--" : `${money(far, digits)} ${far < 0 ? "below" : "above"}`;
      gap.className = far === null ? "" : far < 0 ? "down" : "up";
      gapText.textContent = far === null ? "The price to beat is not known yet" : "the price to beat";
      price.textContent = coin(m.price);
      strike.textContent = m.strike === null ? "" : `Price to beat ${coin(m.strike)}`;
      up.textContent = cents(m.up.ask);
      down.textContent = cents(m.down.ask);
      charts.replaceChildren(coinChart(m, lines), oddsChart(m, lines));
      book.replaceChildren(bookChart(m.bids, m.asks));
    }
    mine.replaceChildren(
      ...now.bots.map((bot) =>
        el(
          "a",
          { href: `#bots/${encodeURIComponent(bot.id)}`, className: "mybot" },
          el("span", {}, bot.name),
          el("b", {}, gain(bot.profit)),
          el("small", {}, [bot.preset === "Original" ? "" : bot.preset, holding(bot)].filter(Boolean).join(". ")),
        ),
      ),
    );
    if (!now.bots.length) mine.append(el("p", { className: "muted" }, "None plays this market. ", el("a", { href: "#bots" }, "Add one")));
  }

  function holding(bot) {
    if (bot.status === "paused") return "Paused";
    if (!bot.open.length) return "Holds nothing now";
    return bot.open
      .map((o) => `Holds ${Math.round(o.shares)} ${o.side === "up" ? "Up" : "Down"}, bought at ${cents(Math.round(o.price * 1000) / 1000)}`)
      .join(", ");
  }

  function tick() {
    if (!last || !last.market) {
      left.textContent = "-:--";
      leftText.textContent = "";
      return;
    }
    const time = last.time + ((performance.now() - heard) / 1000) * last.speed;
    const seconds = Math.max(0, Math.ceil(last.market.end - time));
    left.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    leftText.textContent = seconds ? "left before the result" : "waiting for the result";
  }

  async function lookBack() {
    const wanted = `${asset}-${minutes}`;
    const found = await ask(`past?asset=${asset}&minutes=${minutes}`).catch(() => []);
    if (gone || wanted !== `${asset}-${minutes}`) return;
    const won = found.filter((m) => m.winner === "up").length;
    pastTitle.textContent = `The last ${(innerWidth < 720 ? 1 : 2) * (minutes / 5)} ${innerWidth < 720 && minutes === 5 ? "hour" : "hours"}`;
    if (found.length) {
      score.replaceChildren(el("span", { className: "up" }, "Up"), ` won ${won}, `, el("span", { className: "down" }, "Down"), ` won ${found.length - won}`);
      past.replaceChildren(pastChart(found, minutes));
    } else {
      score.replaceChildren();
      past.replaceChildren(say("The finished markets will appear here."));
    }
  }

  drawPicks();
  look();
  lookBack();
  tick();
  const beat = setInterval(tick, 100);
  return () => {
    gone = true;
    clearTimeout(timer);
    clearInterval(beat);
  };
}
