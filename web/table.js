// Turn the cells of a file into dates and sales. Every refusal says what to change and in which row.

const MOST_ITEMS = 100;
const DAY = 86400000;
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

const cut = (text) => (text.length > 30 ? `${text.slice(0, 30)}...` : text);

/** Split text into rows of cells, honouring "quoted, cells" that may run over several lines. */
function split(text, separator) {
  const table = [];
  let row = [];
  let cell = "";
  let quoted = false;
  let openedIn = 0;
  const endCell = () => {
    row.push(cell.trim());
    cell = "";
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (c === '"' && cell.trim() === "") {
      quoted = true;
      openedIn = table.length + 1;
    } else if (c === separator) endCell();
    else if (c === "\n") {
      endCell();
      table.push(row);
      row = [];
    } else cell += c;
  }
  if (quoted) throw new Error(`Row ${openedIn} has a quotation mark that is never closed.`);
  endCell();
  table.push(row);
  return table;
}

function toDay(year, month, day) {
  const time = Date.UTC(year, month - 1, day);
  const date = new Date(time);
  const real = date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return real && year >= 1970 ? time / DAY : null;
}

/** The numbers in a date, or null if it does not look like one. A time after it is ignored. */
function dateParts(text) {
  const iso = text.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ].*)?$/);
  if (iso) return { iso: true, parts: iso.slice(1).map(Number) };
  const named = text.match(/^(?:[a-z]+\.?,? )?(?:(\d{1,2})\.? ([a-z]{3,})\.?|([a-z]{3,})\.? (\d{1,2})),? (\d{4})(?:,? .*)?$/i);
  if (named) {
    const month = MONTHS.indexOf((named[2] ?? named[3]).slice(0, 3).toLowerCase()) + 1;
    return month ? { iso: true, parts: [Number(named[5]), month, Number(named[1] ?? named[4])] } : null;
  }
  const other = text.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?:,? .*)?$/);
  if (!other) return null;
  const [a, b, year] = other.slice(1).map(Number);
  return { iso: false, parts: [a, b, other[3].length === 2 ? 2000 + year : year] };
}

/** 3/4/2026 is March or April depending on the country, so work it out from the whole column. */
function dayComesFirst(dates) {
  const mixed = dates.filter((d) => !d.iso).map((d) => d.parts);
  if (!mixed.length) return false;
  const first = mixed.some(([a]) => a > 12);
  const second = mixed.some(([, b]) => b > 12);
  if (first && second) throw new Error("Some dates put the day first and some the month. Use one order.");
  if (!first && !second) {
    throw new Error("Those dates could be day first or month first. Write them like 2026-03-14.");
  }
  return first;
}

function toNumber(text, comma) {
  if (text === "") return 0;
  let plain = text;
  if (comma) plain = plain.replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", ".");
  else if (/^\d{1,3}(,\d{3})+(\.\d+)?$/.test(plain)) plain = plain.replaceAll(",", "");
  return /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(plain) ? Number(plain) : Number.NaN;
}

/** Rows of a text file, numbered as a spreadsheet would number them. */
export function readText(text) {
  const plain = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const head = plain.trimStart().split("\n", 1)[0];
  const separator = head.includes("\t") ? "\t" : head.includes(";") ? ";" : ",";
  const cells = split(plain, separator).map((row, i) => ({ row, number: i + 1 }));
  return readCells(cells, separator === ";");
}

// Column names that say what is in a file with one row per sale. Earlier ones win.
const ITEM = ["item", "item name", "menu item", "menu item name", "product", "product name", "dish", "dish name", "article", "article name", "name", "description"];
const COUNT = ["quantity", "qty", "quantity sold", "qty sold", "item quantity", "item qty", "items sold", "units sold", "number sold", "sold", "units", "count", "item count", "portions", "pieces"];
const PLACE = ["location", "location name", "store", "store name", "branch", "outlet", "site", "restaurant", "shop"];
const MONEY = /price|cost|amount|total|revenue|gross|net|tax|value|discount/;
const WEEKDAY = /^(mon(day)?|tue(s(day)?)?|wed(nesday)?|thu(r(s(day)?)?)?|fri(day)?|sat(urday)?|sun(day)?)\.?$/i;

const tidy = (text) => text.replace(/\s+/g, " ").trim();

/** Which columns hold the item and the count, or null if the file has one row per day instead. */
function findSales(head, body, days, columns, comma) {
  const filled = (k) => body.map(({ row }) => row[k] ?? "").filter((cell) => cell !== "");
  const isNumber = (cell) => Number.isFinite(toNumber(cell, comma));
  const words = columns.filter((k) => {
    const cells = filled(k);
    return cells.length > 0 && !cells.some((cell) => isNumber(cell) || dateParts(cell));
  });
  const numbers = columns.filter((k) => filled(k).some(isNumber));
  const plain = head.map((name) => tidy(name.toLowerCase().replace(/[^\p{L}]+/gu, " ")));
  const called = (names, among) => {
    const found = names.map((name) => among.find((k) => plain[k] === name));
    return found.find((k) => k !== undefined) ?? null;
  };

  let item = called(ITEM, words);
  if (item === null) {
    // names in other languages: one column of words, one of numbers and several rows for a day
    const repeats = new Set(days).size < days.length;
    if (words.length !== 1 || numbers.length !== 1 || !repeats) return null;
    item = words[0];
  }
  let count = called(COUNT, numbers);
  if (count === null && numbers.length === 1 && !MONEY.test(plain[numbers[0]] ?? "")) count = numbers[0];
  if (count === null) {
    throw new Error('Which column says how many were sold? Call it "Quantity" and try again.');
  }
  const place = called(PLACE, words);
  const places = place === null ? 1 : new Set(filled(place)).size;
  if (places > 1) {
    throw new Error(`This has sales from ${places} places under "${cut(head[place])}". Upload one at a time.`);
  }
  return { item, count };
}

/** Add up a file with one row per sale. Refunds, which are below zero, are taken off. */
function addUp(body, days, { item, count }, comma) {
  const sold = new Map();
  body.forEach(({ row, number }, i) => {
    const name = tidy(row[item] ?? "");
    if (!name) throw new Error(`Row ${number} does not say which item was sold.`);
    const cell = row[count] ?? "";
    const value = toNumber(cell, comma);
    if (!Number.isFinite(value)) throw new Error(`Row ${number}: "${cut(cell)}" is not a number.`);
    if (!sold.has(name)) sold.set(name, new Map());
    const byDay = sold.get(name);
    byDay.set(days[i], (byDay.get(days[i]) ?? 0) + value);
  });
  const total = (name) => [...sold.get(name).values()].reduce((a, b) => a + b, 0);
  const totals = new Map([...sold.keys()].map((name) => [name, total(name)]));
  const all = [...sold.keys()].sort((a, b) => totals.get(b) - totals.get(a));
  const names = all.slice(0, MOST_ITEMS);
  const rows = [...new Set(days)].map((day) => ({
    day,
    sold: names.map((name) => Math.max(sold.get(name).get(day) ?? 0, 0)),
  }));
  return { names, rows, leftOut: all.length - names.length };
}

/**
 * Takes [{ row: [text, ...], number }] and returns { names, rows: [{ day, sold }], leftOut }, or
 * throws an Error to show as it is. There may be one row per day with a column for each item, or
 * one row per sale. With `comma`, 1.234,5 is the way numbers are written.
 */
export function readCells(cells, comma = false) {
  const filled = cells.filter(({ row }) => row.some((cell) => cell !== ""));
  if (!filled.length) throw new Error("There is nothing in that file.");
  const lengthOf = ({ row }) => row.findLastIndex((cell) => cell !== "") + 1;
  // a title above the column names, which Numbers adds to everything it exports
  const isTitle = (line) => lengthOf(line) === 1 && dateParts(line.row[0]) === null;
  const table = filled.slice(Math.max(filled.findIndex((line) => !isTitle(line)), 0));

  const hasHeader = !table[0].row.some((cell) => dateParts(cell));
  const under = hasHeader ? table.slice(1) : table;
  if (!under.length) throw new Error("There are column names but no sales under them.");
  const width = hasHeader ? lengthOf(table[0]) : under.reduce((most, line) => Math.max(most, lengthOf(line)), 0);
  if (width < 2) {
    throw new Error("Each row needs a date in the first column and what you sold in the next.");
  }
  const everyColumn = Array.from({ length: width }, (_, k) => k);
  const dateColumn = everyColumn.find((k) => under.some(({ row }) => dateParts(row[k] ?? ""))) ?? 0;
  const isTotal = ({ row }) =>
    !dateParts(row[dateColumn] ?? "") && /^(grand |sub)?total\b/i.test(row.find((cell) => cell !== ""));
  const body = under.filter((line) => !isTotal(line));
  if (!body.length) throw new Error("There are column names but no sales under them.");

  const dates = body.map(({ row, number }) => {
    const text = row[dateColumn] ?? "";
    const date = dateParts(text);
    if (date) return date;
    if (text === "") throw new Error(`Row ${number} has no date.`);
    throw new Error(`Row ${number}: "${cut(text)}" is not a date like 2026-03-14.`);
  });
  const dayFirst = dayComesFirst(dates);
  const days = body.map(({ row, number }, i) => {
    const [a, b, c] = dates[i].parts;
    const day = dates[i].iso ? toDay(a, b, c) : dayFirst ? toDay(c, b, a) : toDay(c, a, b);
    if (day === null) throw new Error(`Row ${number}: there is no such date as ${cut(row[dateColumn])}.`);
    return day;
  });

  const isWeekday = (k) => body.every(({ row }) => WEEKDAY.test(row[k] || "mon")) && body.some(({ row }) => row[k]);
  const columns = everyColumn.filter((k) => k !== dateColumn && !isWeekday(k));
  if (!columns.length) throw new Error("There are dates in there but no sales next to them.");
  const head = hasHeader ? everyColumn.map((k) => table[0].row[k] ?? "") : everyColumn.map(() => "");
  const sales = findSales(head, body, days, columns, comma);
  if (sales) return addUp(body, days, sales, comma);

  if (columns.length > MOST_ITEMS) throw new Error(`That is more than ${MOST_ITEMS} items. Use fewer.`);
  const names = columns.map((k, i) => tidy(head[k]) || (columns.length === 1 ? "Sales" : `Item ${i + 1}`));
  const twice = names.find((name, i) => names.indexOf(name) !== i);
  if (twice) throw new Error(`Two columns are both called "${cut(twice)}". Rename one.`);
  const rowOf = new Map();
  const rows = body.map(({ row, number }, i) => {
    const day = days[i];
    if (rowOf.has(day)) {
      throw new Error(`Rows ${rowOf.get(day)} and ${number} are for the same day. Add them up.`);
    }
    rowOf.set(day, number);
    if (row.slice(width).some((cell) => cell !== "")) {
      throw new Error(`Row ${number} has more numbers than there are items.`);
    }
    const sold = columns.map((k) => {
      const cell = row[k] ?? "";
      const value = toNumber(cell, comma);
      if (!Number.isFinite(value)) throw new Error(`Row ${number}: "${cut(cell)}" is not a number.`);
      if (value < 0) throw new Error(`Row ${number}: ${cut(cell)} is below zero.`);
      return value;
    });
    return { day, sold };
  });
  return { names, rows, leftOut: 0 };
}

export const dayToText = (day) => new Date(day * DAY).toISOString().slice(0, 10);

export const shortDate = (day) =>
  new Date(day * DAY).toLocaleDateString("en", { day: "numeric", month: "short", timeZone: "UTC" });

/** "Mar 2 to Mar 29, 2026", with both years when they differ. */
export function fromTo(first, last) {
  const [start, end] = [first, last].map((day) => new Date(day * DAY).getUTCFullYear());
  return `${shortDate(first)}${start === end ? "" : `, ${start}`} to ${shortDate(last)}, ${end}`;
}

const quote = (cell) => (/[",\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
export const toCsv = (rows) => rows.map((row) => row.map((c) => quote(String(c))).join(",")).join("\n");
