// The drawings. Each function returns an SVG element that fills its box.

import { cents, clock, clockSeconds, coin, day, draw, gain, hideTip, showTip } from "./dom.js";

const small = () => innerWidth < 720;

// The width of a drawing, and where it stops to leave room for the labels.
const sizes = () => (small() ? [430, 368] : [960, 898]);

const path = (points) =>
  points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");

// A line that follows the pointer, and a small text next to it.
function follow(svg, height, find) {
  const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
  line.setAttribute("class", "cross");
  line.setAttribute("y1", 0);
  line.setAttribute("y2", height);
  svg.append(line);
  svg.addEventListener("pointermove", (event) => {
    const box = svg.getBoundingClientRect();
    const width = svg.viewBox.baseVal.width;
    const found = find(((event.clientX - box.left) / box.width) * width);
    if (!found) return leave();
    line.setAttribute("x1", found.x);
    line.setAttribute("x2", found.x);
    line.classList.add("on");
    showTip(event, found.lines);
  });
  const leave = () => {
    line.classList.remove("on");
    hideTip();
  };
  svg.addEventListener("pointerleave", leave);
  return svg;
}

// A round number of dollars that leaves one or two lines on each side.
function step(reach) {
  const size = 10 ** Math.floor(Math.log10(reach));
  return [5, 2, 1, 0.5].map((n) => n * size).find((n) => n < reach * 0.8) || reach / 2;
}

function nearest(lines, time) {
  let best = null;
  for (const line of lines) {
    if (!best || Math.abs(line.time - time) < Math.abs(best.time - time)) best = line;
  }
  return best && Math.abs(best.time - time) < 8 ? best : null;
}

// The coin above or below the price to beat, during one market.
export function coinChart(market, lines) {
  const [wide, edge] = sizes();
  const height = small() ? 250 : 340;
  const top = 14;
  const bottom = height - 14;
  const length = market.end - market.start;
  const x = (time) => 6 + ((time - market.start) / length) * (edge - 6);
  const known = lines.filter((line) => line.price !== null);
  const strike = market.strike ?? (known[0] && known[0].price);
  // A second source of the price, drawn dotted when the lines have one.
  const other = strike ? lines.filter((line) => line.binance) : [];
  const seen = [...known.map((line) => line.price), ...other.map((line) => line.binance)];
  const far = Math.max(...seen.map((price) => Math.abs(price - strike)), (strike || 1) * 5e-5);
  const reach = far * 1.15;
  const zero = (top + bottom) / 2;
  const y = (price) => zero - ((price - strike) / reach) * (zero - top);
  const last = x(market.end - 60);
  let content = `<rect x="${last}" y="${top}" width="${edge - last}" height="${bottom - top}" class="band"/>`;
  if (known.length) {
    const points = known.map((line) => [x(line.time), y(line.price)]);
    const line = path(points);
    const end = points.at(-1);
    const area = `${line}L${end[0]} ${zero}L${points[0][0]} ${zero}Z`;
    const half = (name, from, size) =>
      `<svg x="0" y="${from}" width="${wide}" height="${size}" viewBox="0 ${from} ${wide} ${size}">` +
      `<path d="${area}" class="area ${name}"/><path d="${line}" class="line ${name}"/></svg>`;
    content += half("up", 0, zero) + half("down", zero, height - zero);
    const side = known.at(-1).price >= strike ? "up" : "down";
    content += `<circle cx="${end[0]}" cy="${end[1]}" r="6" class="dot ${side}"/>`;
  }
  if (other.length) content += `<path d="${path(other.map((l) => [x(l.time), y(l.binance)]))}" class="fair"/>`;
  const fits = edge - last > 120;
  if (fits || known.length === 0 || x(known.at(-1).time) < last - 100) {
    const middle = fits ? (last + edge) / 2 : last - 8;
    const anchor = fits ? "middle" : "end";
    content += ["The average of", "this last minute", "decides"]
      .map((text, i) => `<text x="${middle}" y="${top + 22 + i * 18}" text-anchor="${anchor}">${text}</text>`)
      .join("");
  }
  content += `<line x1="6" x2="${edge}" y1="${zero}" y2="${zero}" class="strike"/>`;
  content += `<text x="${edge + 9}" y="${zero + 5}" class="strong">to beat</text>`;
  if (strike) {
    const jump = step(reach);
    for (const value of [jump, -jump]) {
      const digits = Math.max(0, -Math.floor(Math.log10(jump)));
      content += `<text x="${edge + 9}" y="${y(strike + value) + 5}">${gain(value, Math.min(digits, 5))}</text>`;
    }
  }
  const svg = draw(wide, height, content, { class: "chart", role: "img", "aria-label": "Price of the coin against the price to beat" });
  return follow(svg, height, (at) => {
    const line = nearest(known, market.start + ((at - 6) / (edge - 6)) * length);
    if (!line || at > edge) return null;
    return {
      x: x(line.time),
      lines: [
        clockSeconds(line.time),
        coin(line.price),
        `${gain(line.price - strike)} from the price to beat`,
        ...(line.binance ? [`Binance ${coin(line.binance)}`] : []),
      ],
    };
  });
}

// The price of Up and its fair price, during one market. `marks` are orders.
// `windows` are shaded: when the strategy buys, from and to in seconds before the end.
export function oddsChart(market, lines, marks = [], windows = []) {
  const [wide, edge] = sizes();
  const height = 170;
  const length = market.end - market.start;
  const x = (time) => 6 + ((time - market.start) / length) * (edge - 6);
  const y = (value) => 128 - value * 112;
  const bands = windows.map(([first, last]) => {
    const from = x(Math.max(market.start, market.end - first));
    return `<rect x="${from}" y="${y(1)}" width="${Math.max(0, x(market.end - last) - from)}" height="${y(0) - y(1)}" class="band"/>`;
  });
  let content = bands.join("") + [0, 0.5, 1]
    .map((v) => `<line x1="6" x2="${edge}" y1="${y(v)}" y2="${y(v)}" class="grid"/><text x="${edge + 9}" y="${y(v) + 5}">${v * 100}¢</text>`)
    .join("");
  const booked = lines.filter((line) => line.bid !== null || line.ask !== null);
  const valued = lines.filter((line) => line.fair !== null);
  const middle = (line) => ((line.bid ?? 0) + (line.ask ?? 1)) / 2;
  if (valued.length) content += `<path d="${path(valued.map((l) => [x(l.time), y(l.fair)]))}" class="fair"/>`;
  if (booked.length) {
    const end = booked.at(-1);
    const here = [x(end.time), y(middle(end))];
    content += `<path d="${path(booked.map((l) => [x(l.time), y(middle(l))]))}" class="line plain"/>`;
    if (!marks.length && here[0] < edge - 130) {
      content += `<circle cx="${here[0]}" cy="${here[1]}" r="5" class="dot plain"/>`;
      const low = middle(end) < 0.12 || middle(end) > 0.88 || Math.abs(middle(end) - 0.5) < 0.1;
      const text = here[1] + (low ? (middle(end) > 0.88 ? 20 : -10) : 5);
      content += `<text x="${here[0] + 12}" y="${text}" class="strong">Up at ${cents(end.ask ?? 1)}</text>`;
      const fair = valued.at(-1);
      if (fair && Math.abs(fair.fair - middle(end)) > 0.03) {
        const shift = middle(end) < 0.12 || fair.fair > middle(end) ? -19 : 20;
        content += `<text x="${here[0] + 12}" y="${Math.min(140, Math.max(12, text + shift))}">fair price ${cents(Math.round(fair.fair * 100) / 100)}</text>`;
      }
    }
  }
  for (const mark of marks) {
    const at = [x(mark.time), y(mark.side === "up" ? mark.price : 1 - mark.price)];
    const shape = mark.action === "buy" ? "l7 12h-14z" : "l7 -12h-14z";
    content += `<path d="M${at[0].toFixed(1)} ${at[1].toFixed(1)}${shape}" class="mark ${mark.side}"/>`;
  }
  const pieces = 5;
  for (let i = 0; i <= pieces; i++) {
    const seconds = (length / pieces) * i;
    const anchor = i === 0 ? "start" : i === pieces ? "end" : "middle";
    content += `<text x="${x(market.start + seconds)}" y="${height - 8}" text-anchor="${anchor}">${seconds / 60}:00</text>`;
  }
  const svg = draw(wide, height, content, { class: "chart", role: "img", "aria-label": "Price of Up and its fair price" });
  return follow(svg, 128, (at) => {
    const line = nearest(lines, market.start + ((at - 6) / (edge - 6)) * length);
    if (!line || at > edge) return null;
    const texts = [clockSeconds(line.time), `Up ${cents(line.bid)} to ${cents(line.ask)}`];
    if (line.fair !== null) texts.push(`Fair price ${cents(Math.round(line.fair * 1000) / 1000)}`);
    return { x: x(line.time), lines: texts };
  });
}

export function bookChart(bids, asks) {
  const rows = Math.max(5, Math.min(7, Math.max(bids.length, asks.length)));
  const most = Math.max(1, ...[...bids.slice(0, rows), ...asks.slice(0, rows)].map((level) => level[1]));
  const width = (shares) => Math.max(1.5, (shares / most) * 112);
  const label = (price) => cents(price).replace("¢", "");
  const line = (levels, side) =>
    levels.slice(0, rows).map(([price, shares], i) => {
      const y = 24 + i * 25;
      const size = width(shares);
      return side === "up"
        ? `<rect x="${130 - size}" y="${y}" width="${size}" height="19" rx="2" class="fill up"/><text x="161" y="${y + 15}" text-anchor="end" class="ink">${label(price)}</text>`
        : `<rect x="200" y="${y}" width="${size}" height="19" rx="2" class="fill down"/><text x="169" y="${y + 15}" class="ink">${label(price)}</text>`;
    });
  const content = `${line(bids, "up").join("")}${line(asks, "down").join("")}<text x="130" y="13" text-anchor="end">buy Up</text><text x="200" y="13">sell Up</text>`;
  return draw(330, 24 + rows * 25, content, { role: "img", "aria-label": "Order book of Up" });
}

// One small drawing per finished market.
export function pastChart(all, minutes) {
  const shown = small() ? 12 : 24;
  const markets = all.slice(-shown);
  const width = small() ? 430 : 1328;
  const cell = width / shown;
  const reach = Math.max(3, ...markets.flatMap((m) => m.path.map((p) => Math.abs(p[1])))) * 0.6;
  const y = (value) => 42 - Math.max(-1, Math.min(1, value / reach)) * 40;
  const content = markets.map((m, n) => {
    const x = (seconds) => n * cell + 3 + (seconds / (minutes * 60)) * (cell - 6);
    const points = m.path.map(([at, value]) => [x(at), y(value)]);
    if (!points.length) return "";
    const line = `${path([[points[0][0], 42], ...points, [points.at(-1)[0], 42]])}Z`;
    const text = n % (small() ? 4 : 2) ? "" : `<text x="${n * cell + cell / 2}" y="102" text-anchor="middle">${clock(m.start)}</text>`;
    return `<path d="${line}" class="fill ${m.winner}"/><line x1="${x(0)}" x2="${x(minutes * 60)}" y1="42" y2="42" class="grid"/>${text}`;
  });
  const svg = draw(width, 108, content.join(""), { class: "past", role: "img", "aria-label": "The last markets" });
  svg.addEventListener("pointermove", (event) => {
    const box = svg.getBoundingClientRect();
    const m = markets[Math.floor((event.clientX - box.left) / (box.width / shown))];
    if (!m) return hideTip();
    const far = m.distance === null ? "" : `, ${Math.abs(m.distance).toFixed(1)} bp ${m.distance < 0 ? "below" : "above"}`;
    showTip(event, [`${day(m.start)}, ${clock(m.start)}`, `${m.winner === "up" ? "Up" : "Down"} won${far}`]);
  });
  svg.addEventListener("pointerleave", hideTip);
  return svg;
}

// Profit over time. `from` and `to` make several curves share the same axis.
export function profitChart(curve, { from, to, height = 78, labels = false, start } = {}) {
  const width = 600;
  const first = from ?? start ?? (curve[0] ? curve[0][0] : 0);
  const last = Math.max(to ?? (curve.length ? curve.at(-1)[0] : 1), first + 1);
  const values = [0, ...curve.map((point) => point[1])];
  const high = Math.max(...values);
  const low = Math.min(...values);
  const room = high - low || 1;
  const below = labels ? 26 : 5;
  const y = (value) => 5 + ((high - value) / room) * (height - 5 - below);
  const x = (time) => ((time - first) / (last - first)) * width;
  const points = [];
  let before = 0;
  points.push([Math.max(0, x(start ?? first)), y(0)]);
  for (const [time, value] of curve) {
    points.push([x(time), y(before)], [x(time), y(value)]);
    before = value;
  }
  points.push([width, y(before)]);
  const line = path(points);
  const content =
    `<path d="${line}L${width} ${y(0)}L${points[0][0]} ${y(0)}Z" class="shade"/>` +
    `<line x1="0" x2="${width}" y1="${y(0)}" y2="${y(0)}" class="grid"/>` +
    `<path d="${line}" class="line plain"/>`;
  const svg = draw(width, height - (labels ? 21 : 0), content, { class: "curve", preserveAspectRatio: "none", role: "img", "aria-label": "Profit over time" });
  return follow(svg, height, (at) => {
    if (!curve.length) return null;
    const time = first + (at / width) * (last - first);
    let found = null;
    for (const point of curve) if (point[0] <= time) found = point;
    if (!found) return null;
    return { x: at, lines: [`${day(found[0])}, ${clock(found[0])}`, gain(found[1])] };
  });
}

// One curve of dollars over the whole width, with its scale and its dates.
export function moneyChart(curve, { height = 220, name = "Profit over time" } = {}) {
  const [wide, edge] = small() ? sizes() : [1220, 1150];
  const bottom = height - 30;
  const first = curve[0]?.[0] ?? 0;
  const last = Math.max(curve.at(-1)?.[0] ?? 1, first + 1);
  const values = [0, ...curve.map((point) => point[1])];
  const [high, low] = [Math.max(...values), Math.min(...values)];
  const room = high - low || 1;
  const x = (time) => 6 + ((time - first) / (last - first)) * (edge - 6);
  const y = (value) => 10 + ((high - value) / room) * (bottom - 10);
  const digits = Math.max(Math.abs(high), Math.abs(low)) < 100 ? 2 : 0;
  const scale = [0, high, low].filter((value, i) => !i || Math.abs(value) > room * 0.12);
  let content = scale
    .map((v) => `<line x1="6" x2="${edge}" y1="${y(v)}" y2="${y(v)}" class="grid"/><text x="${edge + 6}" y="${y(v) + 5}">${gain(v, digits)}</text>`)
    .join("");
  const points = [[x(first), y(0)]];
  let before = 0;
  for (const [time, value] of curve) {
    points.push([x(time), y(before)], [x(time), y(value)]);
    before = value;
  }
  const line = path(points);
  content += `<path d="${line}L${edge} ${y(0)}L6 ${y(0)}Z" class="shade"/><path d="${line}" class="line plain"/>`;
  const dates = [["start", 6, first], ["middle", (edge + 6) / 2, (first + last) / 2], ["end", edge, last]];
  content += dates
    .map(([anchor, at, time]) => `<text x="${at}" y="${height - 8}" text-anchor="${anchor}">${day(time)}, ${clock(time)}</text>`)
    .join("");
  const svg = draw(wide, height, content, { class: "chart", role: "img", "aria-label": name });
  return follow(svg, bottom, (at) => {
    const time = first + ((at - 6) / (edge - 6)) * (last - first);
    const found = curve.findLast((point) => point[0] <= time);
    if (!found || at > edge) return null;
    return { x: x(found[0]), lines: [`${day(found[0])}, ${clock(found[0])}`, gain(found[1])] };
  });
}

// Dates under one or several curves that share the same time.
export function timeAxis(from, to, pieces = 5) {
  const long = to - from > 3 * 86400;
  const text = (time) => (long ? day(time) : `${day(time)}, ${clock(time)}`);
  return Array.from({ length: pieces }, (_, i) => text(from + ((to - from) * i) / (pieces - 1)));
}

// Bars above and below zero, one per item: {label, value, tip}.
export function bars(items, { height = 210, width = 1000, chosen, onPick } = {}) {
  if (small()) width = 430;
  const cell = width / items.length;
  const size = Math.min(cell * 0.72, 90);
  const values = items.map((item) => item.value);
  const high = Math.max(0, ...values);
  const low = Math.min(0, ...values);
  const y = (value) => 20 + ((high - value) / (high - low || 1)) * (height - 66);
  const content = items.map((item, i) => {
    const from = y(Math.max(0, item.value));
    const tall = Math.max(1.5, Math.abs(y(item.value) - y(0)));
    const middle = i * cell + cell / 2;
    const name = item.value < 0 ? "loss" : "win";
    const roomy = cell > 62;
    const above = item.value < 0 ? from + tall + 15 : from - 6;
    return `<rect x="${middle - size / 2}" y="${from}" width="${size}" height="${tall}" rx="3" class="bar ${name} ${i === chosen ? "on" : ""}"/>${
      roomy ? `<text x="${middle}" y="${above}" text-anchor="middle" class="ink">${gain(item.value, 0)}</text>` : ""
    }<text x="${middle}" y="${height - 6}" text-anchor="middle" class="${i === chosen ? "strong" : ""}">${roomy || i % Math.ceil(62 / cell) === 0 ? item.label : ""}</text>`;
  });
  content.push(`<line x1="0" x2="${width}" y1="${y(0)}" y2="${y(0)}" class="grid"/>`);
  const svg = draw(width, height, content.join(""), { class: onPick ? "bars pick" : "bars", role: "img", "aria-label": "Profit by item" });
  const at = (event) => {
    const box = svg.getBoundingClientRect();
    return Math.max(0, Math.min(items.length - 1, Math.floor((event.clientX - box.left) / (box.width / items.length))));
  };
  svg.addEventListener("pointermove", (event) => showTip(event, items[at(event)].tip));
  svg.addEventListener("pointerleave", hideTip);
  if (onPick) svg.addEventListener("click", (event) => onPick(at(event)));
  return svg;
}
