"use strict";
const $ = (s) => document.querySelector(s);
const data = JSON.parse($("#data").textContent);
const fmt = (v) => (v == null ? "—" : BigInt(v).toLocaleString("en-US"));
const signed = (v) => (v > 0 ? "+" + fmt(v) : fmt(v));
const kinds = {
  delta: ["Mismatch", "#c45530"],
  review: ["Review", "#ab731a"],
  missing: ["Missing", "#737b86"],
  match: ["Matched", "#37816a"],
};
function add(parent, tag, text, cls = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  parent.append(el);
  return el;
}
function dot(parent, color) {
  add(parent, "i", "", "dot").style.background = color;
}
const issues = data.items.length - data.summary.match;
$("#summary").textContent =
  fmt(data.items.length) + " SKUs compared · " + fmt(issues) + " to check";
if (data.shortage_check) {
  const check = data.shortage_check;
  const verdict = check.passed ? "passed" : "failed";
  const detail = check.no_counts
    ? "No inventory rows"
    : `${fmt(check.shortage_pieces)} pieces short · Limit ${fmt(check.max_pieces)} · ${fmt(check.unresolved_skus)} unresolved SKUs`;
  add($("#summary").parentElement, "p", `Shortage check ${verdict} · ${detail}`);
}
for (const [key, [label, color]] of Object.entries(kinds)) {
  const n = data.summary[key];
  if (n)
    Object.assign(add($("#overview"), "div", "").style, {
      background: color,
      flex: n,
    });
  const item = add($("#legend"), "span", "");
  dot(item, color);
  add(item, "b", fmt(n) + " ");
  item.append(label);
}
$("footer").textContent =
  "Source files · " + Object.values(data.files).join("  /  ");
$("#download").onclick = () => {
  const url = URL.createObjectURL(
    new Blob([$("#data").textContent], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.download = "stocklens.json";
  a.href = url;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
};
const modes = {
  "To check": (r) => r.status !== "match",
  "All stock": () => true,
  Matched: (r) => r.status === "match",
};
let mode = issues ? "To check" : "All stock",
  selected,
  page = 0;
for (const key of Object.keys(modes)) {
  const b = add($("#filters"), "button", key);
  b.onclick = () => {
    mode = key;
    page = 0;
    render();
  };
}
function inspect(row) {
  const pane = $("#inspector");
  pane.replaceChildren();
  if (!row) {
    pane.hidden = true;
    return;
  }
  pane.hidden = false;
  const box = add(pane, "div", "", "reveal");
  const top = add(box, "div", "", "product");
  add(top, "span", "Count detail", "eyebrow");
  add(top, "span", row.sku, "mono");
  add(box, "h2", row.name);
  const note = add(box, "div", "", "quantity");
  if (row.difference !== null)
    add(note, "span", signed(row.difference), "large");
  note.style.color = row.status === "match" ? "var(--green)" : "var(--red)";
  add(note, "span", row.reason);
  const max = Math.max(row.shop, row.warehouse, 1);
  for (const key of ["shop", "warehouse"]) {
    const line = add(box, "div", "", "range");
    add(line, "span", key === "shop" ? "Shop" : "Warehouse");
    const track = add(line, "div", "", "track");
    add(track, "div", "", "bar").style.width = (row[key] / max) * 100 + "%";
    add(line, "strong", fmt(row[key]));
  }
  add(box, "h3", "Source rows");
  for (const key of ["shop", "warehouse"]) {
    const rows = row[key + "_rows"];
    if (!rows.length) add(box, "p", "No row in " + data.files[key], "issue");
    for (const r of rows) {
      const line = add(box, "div", "", "breakdown");
      add(line, "strong", r.bin || "No bin");
      const math =
        r.unit === "case" && r.pieces !== null
          ? r.quantity + " × " + fmt(row.case_size) + " = " + fmt(r.pieces)
          : r.quantity + " " + r.unit;
      add(line, "span", math, "mono");
      add(box, "div", data.files[key] + " · line " + fmt(r.line), "source");
      if (r.problem) add(box, "p", r.problem, "issue");
    }
  }
  if (row.case_size)
    add(box, "p", "1 case = " + fmt(row.case_size) + " pieces", "hint");
}
function render() {
  for (const b of $("#filters").children)
    b.setAttribute("aria-pressed", String(b.textContent === mode));
  const q = $("input").value.toLowerCase().trim();
  const rows = data.items.filter(
    (r) => modes[mode](r) && (r.sku + " " + r.name).toLowerCase().includes(q),
  );
  const size = 30,
    slice = rows.slice(page * size, (page + 1) * size);
  if (!slice.includes(selected)) selected = slice[0];
  $("tbody").replaceChildren();
  $("#empty").hidden = !!slice.length;
  for (const row of slice) {
    const tr = add($("tbody"), "tr", "");
    const title = add(tr, "td", "");
    const button = add(title, "button", row.name);
    button.setAttribute("aria-controls", "inspector");
    add(title, "small", row.sku);
    add(tr, "td", fmt(row.shop));
    add(tr, "td", fmt(row.warehouse));
    const gap = add(tr, "td", signed(row.difference), "diff");
    if (row.difference)
      gap.style.color = row.difference < 0 ? "var(--red)" : "var(--green)";
    const status = add(tr, "td", "", "status");
    const [label, color] = kinds[row.status];
    dot(status, color);
    status.append(label);
    if (row === selected) tr.className = "selected";
    tr.onclick = () => {
      selected = row;
      for (const t of $("tbody").children)
        t.classList.toggle("selected", tr === t);
      inspect(row);
      if (matchMedia("(max-width:1020px)").matches) {
        $("#inspector").focus({ preventScroll: true });
        $("#inspector").scrollIntoView({ block: "start" });
      }
    };
  }
  const pager = $("#pager");
  pager.replaceChildren();
  if (rows.length > size) {
    const prev = add(pager, "button", "← Previous");
    prev.disabled = !page;
    prev.onclick = () => {
      page--;
      render();
    };
    add(
      pager,
      "span",
      1 +
        page * size +
        "–" +
        (page * size + slice.length) +
        " of " +
        rows.length,
    );
    const next = add(pager, "button", "Next →");
    next.disabled = (page + 1) * size >= rows.length;
    next.onclick = () => {
      page++;
      render();
    };
  }
  inspect(selected);
}
$("input").oninput = () => {
  page = 0;
  render();
};
render();
