// A long list of settings: the main ones first, then one folded group for each section.

import { el } from "./dom.js";

// `row` draws one setting. A group tells how many of its settings `count` picks, with `word`
// after the number. `open` remembers which groups the user opened.
export function sections(settings, row, { count, word, open }) {
  const names = [...new Set(settings.map((s) => s.section || "").filter(Boolean))];
  const groups = names.map((name) => {
    const inside = settings.filter((s) => s.section === name);
    const title = el("summary", {});
    const tell = () => {
      const found = inside.filter(count).length;
      title.textContent = found ? `${name}, ${found} ${word}` : name;
    };
    const group = el("details", {
      className: "fold",
      open: open.has(name),
      ontoggle: (e) => (e.currentTarget.open ? open.add(name) : open.delete(name)),
      // What is typed or ticked inside reaches the group after the setting took it.
      oninput: tell,
      onchange: tell,
    }, title, el("div", { className: "folded" }, inside.map(row)));
    tell();
    return group;
  });
  return [...settings.filter((s) => !s.section).map(row), ...groups];
}
