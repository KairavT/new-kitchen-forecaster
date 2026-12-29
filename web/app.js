// The page: open a file of sales, forecast it, draw it.

import { clean, forecastNextWeek, weekday } from "./forecast.js";
import { readFile } from "./file.js";
import { dayToText, toCsv } from "./table.js";

const SAMPLE = "sample.csv";
const NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const $ = (id) => document.getElementById(id);
const chosen = (name) => Number(document.querySelector(`input[name="${name}"]:checked`).value);
const state = { ready: null, model: null, sample: null, sampleBytes: null, sales: null, plan: null, turn: 0 };

function make(tag, attributes = {}, ...children) {
  const svg = ["svg", "g", "line", "path", "circle", "rect", "text", "title"].includes(tag);
  const node = svg
    ? document.createElementNS("http://www.w3.org/2000/svg", tag)
    : document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

const shortDate = (day) =>
  new Date(day * 86400000).toLocaleDateString("en", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
const amount = (value) => Math.round(value).toLocaleString("en");
const percent = (value) => `${(value * 100).toFixed(1)}%`;

// the prep list

/** Read a file and redraw. If it cannot be read, the last good list stays, greyed out. */
async function openFile(name, getBytes) {
  const turn = ++state.turn;
  showFile(name, "Reading it");
  showMessage("");
  let file;
  try {
    await state.ready;
    file = await readFile(await getBytes());
    if (turn !== state.turn) return; // another file was picked in the meantime
    const sales = clean(file.rows, file.names, state.model.fewestDays);
    state.plan = forecastNextWeek(state.model, sales);
    state.sales = sales;
  } catch (error) {
    if (turn !== state.turn) return;
    showFile(name);
    $("picked").firstChild.classList.add("bad");
    showMessage(error.message);
    markStale(true);
    return;
  }
  state.name = name;
  state.isSample = file.text === new TextDecoder().decode(state.sampleBytes);
  showMessage("");
  markStale(false);
  const { days, items } = state.sales;
  const count = items.length === 1 ? "1 item" : `${items.length} items`;
  const from = shortDate(days[0]);
  const to = shortDate(days[days.length - 1]);
  const year = new Date(days[days.length - 1] * 86400000).getUTCFullYear();
  const sheet = file.sheet ? `Sheet "${file.sheet}", ` : "";
  showFile(name, `${sheet}${days.length} days, ${from} to ${to}, ${year}, ${count}`);
  const names = items.map((item) => item.name);
  const before = $("item").value;
  $("item").replaceChildren(...names.map((item) => make("option", { value: item }, item)));
  if (names.includes(before)) $("item").value = before;
  for (const part of document.querySelectorAll("[data-needs-file]")) part.hidden = false;
  drawList();
  drawItem();
  drawResults();
}

/** The file's name, inside the box it was dropped on. */
function showFile(name, about = "") {
  const page = make("svg", { viewBox: "0 0 20 24", "aria-hidden": "true" });
  page.append(make("path", { d: "M2 1h10l6 6v16H2zM12 1v6h6" }));
  const words = make("p", {}, make("strong", {}, name));
  if (about) words.append(make("span", {}, about));
  $("picked").replaceChildren(make("div", { class: "file" }, page, words));
  $("choose").textContent = "Choose another file";
}

function showMessage(text) {
  $("message").textContent = text;
  $("file").setAttribute("aria-invalid", String(text !== ""));
}

function markStale(stale) {
  $("check").classList.toggle("stale", stale);
  $("save").disabled = stale;
}

function planned() {
  const column = state.model.quantiles.indexOf(chosen("risk"));
  return state.plan.items.map(({ name, amounts }) => ({
    name,
    amounts: amounts && amounts.map((row) => row[column]),
  }));
}

function drawList() {
  const { days } = state.plan;
  $("week").textContent = `${shortDate(days[0])} to ${shortDate(days[6])}`;
  const head = make("tr", {}, make("th", { scope: "col" }, "Item"));
  for (const day of days) {
    const [monthName, number] = shortDate(day).split(" ");
    const date = make("span", { class: "date" }, make("span", { class: "month" }, `${monthName} `), number);
    head.append(make("th", { scope: "col" }, NAMES[weekday(day)], date));
  }
  const rows = planned().map(({ name, amounts }) => {
    const row = make("tr", {}, make("th", { scope: "row", title: name }, name));
    if (amounts) row.append(...amounts.map((value) => make("td", {}, amount(value))));
    else row.append(make("td", { colspan: 7, class: "wait" }, "needs 7 days of sales first"));
    return row;
  });
  $("list").replaceChildren(make("thead", {}, head), make("tbody", {}, ...rows));

  const length = state.sales.days.length;
  const enough = { 0.5: "1 day in 2", 0.75: "3 days in 4", 0.9: "9 days in 10" }[chosen("risk")];
  $("note").textContent =
    `From the ${length} days of sales in ${state.name}. Meant to be enough on ${enough}. ` +
    "Add or take away for holidays and events.";
}

function saveList() {
  const { days } = state.plan;
  const rows = [
    ["item", ...days.map(dayToText)],
    ...planned().map(({ name, amounts }) => [
      name,
      ...(amounts ? amounts.map(Math.round) : days.map(() => "")),
    ]),
  ];
  const link = make("a", {
    href: URL.createObjectURL(new Blob([toCsv(rows)], { type: "text/csv" })),
    download: `prep-list-${dayToText(days[0])}.csv`,
  });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// charts

function niceTop(value) {
  const size = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return [1, 2, 3, 4, 5, 6, 8, 10].map((n) => n * size).find((n) => n >= value);
}

const pathOf = (points) => points.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join("");

/** An empty chart as wide as its box, so the text keeps its size on a phone. */
function chart(box, height, label) {
  const width = Math.max(box.clientWidth, 280);
  const area = { left: 44, right: width - 12, top: 14, bottom: height - 34 };
  const svg = make("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": label });
  return { svg, area, width };
}

function yAxis({ svg, area }, ticks, y, format) {
  for (const tick of ticks) {
    svg.append(
      make("line", { class: "grid", x1: area.left, x2: area.right, y1: y(tick), y2: y(tick) }),
      make("text", { x: area.left - 8, y: y(tick) + 4, "text-anchor": "end" }, format(tick)),
    );
  }
}

function key(...entries) {
  const item = ([shape, text]) => {
    const picture = make("svg", { viewBox: "0 0 22 12", "aria-hidden": "true" });
    if (shape === "range") picture.append(make("rect", { class: shape, width: 22, height: 12 }));
    else if (shape === "plan") picture.append(make("line", { class: shape, x1: 3, x2: 19, y1: 6, y2: 6 }));
    else {
      if (!shape.startsWith("ring")) {
        picture.append(make("line", { class: `line ${shape}`, x1: 0, x2: 22, y1: 6, y2: 6 }));
      }
      picture.append(make("circle", { class: `dot ${shape.replace("ring ", "")}`, cx: 11, cy: 6, r: 4 }));
    }
    return make("li", {}, picture, text);
  };
  return make("ul", { class: "key" }, ...entries.map(item));
}

function drawItem() {
  const box = $("item-chart");
  const name = $("item").value;
  const { days, items } = state.sales;
  const sold = items.find((item) => item.name === name).sold;
  const { amounts } = state.plan.items.find((item) => item.name === name);
  const plan = planned().find((item) => item.name === name).amounts;
  // the week after the sample ends, which it leaves out
  const after = amounts && state.isSample ? state.sample.sold.items[name] : null;

  const shown = Math.min(days.length, box.clientWidth < 600 ? 14 : 28);
  const past = sold.slice(-shown);
  const total = shown + 7;
  const top = niceTop(Math.max(...past, ...(amounts ?? []).map((row) => row[3]), ...(after ?? [])));
  const frame = chart(box, 300, `Daily sales of ${name} and the plan for the next 7 days`);
  const { svg, area } = frame;
  const step = (area.right - area.left) / total;
  const x = (i) => area.left + step * (i + 0.5);
  const y = (value) => area.bottom - (value / top) * (area.bottom - area.top);
  const dayAt = (i) => (i < shown ? days[days.length - shown + i] : state.plan.days[i - shown]);

  yAxis(frame, [0, top / 2, top], y, (v) => v.toLocaleString("en"));
  for (let i = 0; i < total; i++) {
    if (weekday(dayAt(i)) !== 0) continue;
    svg.append(make("text", { x: x(i), y: area.bottom + 22, "text-anchor": "middle" }, shortDate(dayAt(i))));
  }
  const now = area.left + step * shown;
  svg.append(make("line", { class: "today", x1: now, x2: now, y1: area.top, y2: area.bottom }));

  if (amounts) {
    amounts.forEach((row, i) => {
      const at = { x: x(shown + i) - step * 0.42, width: step * 0.84 };
      const height = Math.max(y(row[0]) - y(row[3]), 1);
      svg.append(make("rect", { class: "range", ...at, y: y(row[3]), height, rx: 2 }));
      const line = { x1: at.x, x2: at.x + at.width, y1: y(plan[i]), y2: y(plan[i]) };
      svg.append(make("line", { class: "plan", ...line }));
    });
  }
  svg.append(make("path", { class: "line sold", d: pathOf(past.map((v, i) => [x(i), y(v)])) }));
  const dots = [...past.map((v, i) => [i, v]), ...(after ?? []).map((v, i) => [shown + i, v])];
  for (const [i, v] of dots) {
    svg.append(make("circle", { class: "dot sold", cx: x(i), cy: y(v), r: 4 }));
  }

  const tip = make("p", { class: "tip" });
  const describe = (i) => {
    const day = `${NAMES[weekday(dayAt(i))]} ${shortDate(dayAt(i))}`;
    if (i < shown) return `${day}: sold ${amount(past[i])}`;
    if (!amounts) return `${day}: no plan yet`;
    const row = amounts[i - shown];
    const real = after ? `, really sold ${amount(after[i - shown])}` : "";
    return `${day}: prep ${amount(plan[i - shown])}, likely ${amount(row[0])} to ${amount(row[3])}${real}`;
  };
  for (let i = 0; i < total; i++) {
    const cell = { x: area.left + step * i, width: step, y: 0, height: area.bottom };
    const target = make("rect", { class: "hover", ...cell });
    target.addEventListener("pointerenter", () => (tip.textContent = describe(i)));
    target.addEventListener("click", () => (tip.textContent = describe(i)));
    svg.append(target);
  }
  svg.addEventListener("pointerleave", () => (tip.textContent = ""));

  const entries = [["sold", "Sold"]];
  if (amounts) entries.push(["plan", "Prep this many"], ["range", "Likely sales, 8 days in 10"]);
  box.replaceChildren(key(...entries), svg, tip);
  const inside = after?.filter((v, i) => v >= amounts[i][0] && v <= amounts[i][3]).length;
  $("item-caption").textContent = after
    ? "The sample stops a week early, so the dots on the right are what the restaurant really sold. " +
      `${inside} of these 7 landed in the likely range. Over ${state.sample.weeks} weeks of all ` +
      `four items, ${Math.round(state.sample.inside * 100)}% did.`
    : "";
}

const SERIES = [
  ["last", "last_week", "Same day last week"],
  ["own", "own", "Its own history only"],
  ["others", "adaptive", "Its own history and 32 other stores"],
];

function drawResults() {
  const box = $("result-chart");
  const price = chosen("price");
  const rows = state.results.filter((row) => row.quantile === price);
  const highest = Math.max(...rows.flatMap((row) => SERIES.map(([, column]) => row[column])));
  const lowest = Math.min(...rows.flatMap((row) => SERIES.map(([, column]) => row[column])));
  const gap = highest - lowest > 0.5 ? 0.25 : highest - lowest > 0.2 ? 0.1 : 0.05;
  const from = Math.floor(lowest / gap) * gap;
  const ticks = [];
  for (let i = 0; from + i * gap < highest + gap; i++) ticks.push(from + i * gap);
  const to = ticks[ticks.length - 1];

  const frame = chart(box, 340, "Cost of forecast errors by days of history, for three methods");
  const { svg, area } = frame;
  const span = Math.log(364 / 7);
  const x = (days) => area.left + 14 + (Math.log(days / 7) / span) * (area.right - area.left - 28);
  const y = (value) => area.bottom - ((value - from) / (to - from)) * (area.bottom - area.top);
  yAxis(frame, ticks, y, (v) => `${Math.round(v * 100)}%`);
  for (const { days } of rows) {
    svg.append(make("text", { x: x(days), y: area.bottom + 22, "text-anchor": "middle" }, String(days)));
  }

  const week = rows.find((row) => row.days === 7);
  const reach = { y1: y(week.adaptive), y2: y(week.adaptive) };
  svg.append(make("line", { class: "today", x1: x(7), x2: x(week.own_days_needed), ...reach }));
  for (const [look, column] of SERIES) {
    const points = rows.map((row) => [x(row.days), y(row[column])]);
    svg.append(make("path", { class: `line ${look}`, d: pathOf(points) }));
    for (const [cx, cy] of points) svg.append(make("circle", { class: `dot ${look}`, cx, cy, r: 4.5 }));
  }

  const tip = make("p", { class: "tip" });
  rows.forEach((row, i) => {
    const left = i ? (x(rows[i - 1].days) + x(row.days)) / 2 : area.left;
    const right = rows[i + 1] ? (x(rows[i + 1].days) + x(row.days)) / 2 : area.right;
    const target = make("rect", { class: "hover", x: left, width: right - left, y: 0, height: area.bottom });
    const values = SERIES.map(([, column, name]) => `${name.toLowerCase()} ${percent(row[column])}`);
    const text = `${row.days} days: ${values.join(", ")}`;
    target.addEventListener("pointerenter", () => (tip.textContent = text));
    target.addEventListener("click", () => (tip.textContent = text));
    svg.append(target);
  });
  svg.addEventListener("pointerleave", () => (tip.textContent = ""));
  box.replaceChildren(key(...SERIES.map(([look, , name]) => [look, name])), svg, tip);

  const measure = price === 0.5 ? "Forecast error" : "Cost of waste and missed sales";
  $("result-caption").textContent =
    `${measure} as a share of sales, by days of history the store had. ` +
    `Seven days with the other stores is as good as ${Math.round(week.own_days_needed)} without ` +
    `(95% interval ${Math.round(week.own_days_low)} to ${Math.round(week.own_days_high)}). ` +
    "By six months a store no longer needs them. Test year May 2018 to April 2019.";
  $("site-worth").textContent = String(Math.round(week.site));

  const head = ["Days of history", ...SERIES.map(([, , name]) => name)];
  const line = (tag, cells) => make("tr", {}, ...cells.map((cell) => make(tag, {}, cell)));
  $("result-table").replaceChildren(
    make("thead", {}, line("th", head)),
    make("tbody", {}, ...rows.map((row) => {
      return line("td", [String(row.days), ...SERIES.map(([, column]) => percent(row[column]))]);
    })),
  );
}

// starting up

async function load(name) {
  const response = await fetch(name);
  if (!response.ok) throw new Error(`${name} did not load`);
  return response.json();
}

async function loadAll() {
  try {
    const names = ["model.json", "sample.json", "results.json"];
    [state.model, state.sample, state.results] = await Promise.all(names.map(load));
    const sample = await fetch(SAMPLE);
    if (!sample.ok) throw new Error(`${SAMPLE} did not load`);
    state.sampleBytes = new Uint8Array(await sample.arrayBuffer());
  } catch {
    throw new Error("The forecaster did not load. Check your connection and reload the page.");
  }
}

async function bytesOf(file) {
  try {
    return new Uint8Array(await file.arrayBuffer());
  } catch {
    throw new Error("This could not be opened. If it is a folder, pick the file inside it.");
  }
}

function openPicked(files) {
  if (files.length > 1) showMessage("One file at a time, please.");
  else if (files.length) openFile(files[0].name, () => bytesOf(files[0]));
}

/** A file may be dropped anywhere, because missing the box would make the browser leave the page. */
function acceptDrops() {
  const hasFile = (event) => event.dataTransfer?.types.includes("Files");
  const highlight = (on) => $("drop").classList.toggle("over", on);
  window.addEventListener("dragover", (event) => {
    if (!hasFile(event)) return;
    event.preventDefault();
    highlight(true);
  });
  window.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) highlight(false);
  });
  window.addEventListener("drop", (event) => {
    if (!hasFile(event)) return;
    event.preventDefault();
    highlight(false);
    openPicked([...event.dataTransfer.files]);
  });
}

async function start() {
  state.ready = loadAll(); // a file can be picked while this is on its way
  $("entry").addEventListener("submit", (event) => event.preventDefault());
  $("use-sample").addEventListener("click", () => openFile(SAMPLE, () => state.sampleBytes));
  const openInput = () => {
    const files = [...$("file").files];
    $("file").value = ""; // so that the same file can be picked again after a fix
    openPicked(files);
  };
  $("file").addEventListener("change", openInput);
  acceptDrops();
  $("save").addEventListener("click", saveList);
  $("item").addEventListener("change", drawItem);
  for (const input of document.querySelectorAll('input[name="risk"]')) {
    input.addEventListener("change", () => {
      if (!state.plan) return;
      drawList();
      drawItem();
    });
  }
  openInput(); // a file picked before this script ran
  try {
    await state.ready;
  } catch (error) {
    showMessage(error.message);
    return;
  }
  for (const input of document.querySelectorAll('input[name="price"]')) {
    input.addEventListener("change", drawResults);
  }
  let width = window.innerWidth;
  window.addEventListener("resize", () => {
    if (window.innerWidth === width) return;
    width = window.innerWidth;
    if (!state.sales) return;
    drawItem();
    drawResults();
  });
}

start();
