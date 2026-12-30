// Small helpers shared by all the pages.

export function el(name, props = {}, ...children) {
  const node = document.createElement(name);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

// Only for drawings made here from numbers and fixed words.
export function draw(width, height, content, props = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  node.setAttribute("viewBox", `0 0 ${width} ${height}`);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, value);
  node.innerHTML = content;
  return node;
}

export async function ask(path, body) {
  const options = body && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  let answer;
  try {
    answer = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("updown is not running any more. Start it again in your terminal.");
  }
  const data = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(data.error || "Nothing was found.");
  return data;
}

export const money = (value, digits = 2) =>
  `$${Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
export const gain = (value, digits = 2) =>
  `${value < 0 ? "-" : value > 0 ? "+" : ""}${money(value, digits)}`;
export const count = (value) => value.toLocaleString("en-US");
export const percent = (value) => `${Math.round(value * 100)}%`;

export function cents(value) {
  if (value === null || value === undefined) return "--";
  const shown = value * 100;
  return `${Number.isInteger(Math.round(shown * 10) / 10) ? Math.round(shown) : shown.toFixed(1)}¢`;
}

// The price of a coin, with more digits when it is small.
export function coin(value) {
  if (value === null || value === undefined) return "--";
  const digits = value >= 100 ? 2 : value >= 1 ? 4 : 5;
  return money(value, digits);
}

export const clock = (time) =>
  new Date(time * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const clockSeconds = (time) => new Date(time * 1000).toLocaleTimeString("en-GB");
export const day = (time) =>
  new Date(time * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" });

export const plural = (number, word) => `${count(number)} ${word}${number === 1 ? "" : "s"}`;

export function tabs(options, chosen, onPick, label) {
  return el(
    "div",
    { className: "tabs", role: "group", ariaLabel: label },
    options.map(([value, text]) =>
      el(
        "button",
        {
          type: "button",
          className: value === chosen ? "on" : "",
          ariaPressed: String(value === chosen),
          onclick: () => onPick(value),
        },
        text,
      ),
    ),
  );
}

export const say = (text) => el("p", { className: "empty" }, text);

const tip = document.getElementById("tip");

// Show a few lines next to the pointer.
export function showTip(event, lines) {
  tip.replaceChildren(...lines.map((line) => el("div", {}, line)));
  tip.hidden = false;
  const box = tip.getBoundingClientRect();
  const left = Math.min(event.clientX + 14, innerWidth - box.width - 8);
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, event.clientY - box.height - 12)}px`;
}

export function hideTip() {
  tip.hidden = true;
}
