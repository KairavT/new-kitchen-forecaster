// Read a pasted table of dates and sales. Every refusal says what to change and on which line.

const MOST_ITEMS = 100;
const DAY = 86400000;

const cut = (text) => (text.length > 30 ? `${text.slice(0, 30)}...` : text);

/** Split one line on the separator, honouring "quoted, cells". */
function cells(line, separator) {
  const out = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"') {
      if (quoted && line[i + 1] === '"') cell += line[++i];
      else quoted = !quoted;
    } else if (c === separator && !quoted) {
      out.push(cell.trim());
      cell = "";
    } else cell += c;
  }
  out.push(cell.trim());
  return out;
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
  const other = text.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?: .*)?$/);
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

/** Returns { names, rows: [{ day, sold }] } or throws an Error to show as it is. */
export function readTable(text) {
  if (text.includes("\0") || text.startsWith("PK")) {
    throw new Error("That is not a text file. Save the spreadsheet as CSV and open that.");
  }
  const lines = text
    .replace(/^\uFEFF/, "")
    .split(/\r\n|\n|\r/)
    .map((line, i) => ({ line, number: i + 1 }))
    .filter(({ line }) => line.replace(/[\s,;]/g, "") !== "");
  if (!lines.length) throw new Error("Paste a table with a date and what you sold on each line.");

  const head = lines[0].line;
  const separator = head.includes("\t") ? "\t" : head.includes(";") ? ";" : ",";
  const table = lines.map(({ line, number }) => ({ row: cells(line, separator), number }));

  const hasHeader = dateParts(table[0].row[0]) === null;
  const body = hasHeader ? table.slice(1) : table;
  if (!body.length) throw new Error("There are column names but no sales under them.");
  const width = Math.max(...(hasHeader ? [table[0]] : body).map(({ row }) => row.length));
  if (width < 2) {
    throw new Error("Each line needs a date and at least one number, like 2026-03-14, 42.");
  }
  if (width - 1 > MOST_ITEMS) throw new Error(`That is more than ${MOST_ITEMS} items. Paste fewer.`);
  const names = Array.from({ length: width - 1 }, (_, i) => {
    return (hasHeader && table[0].row[i + 1]) || (width === 2 ? "Sales" : `Item ${i + 1}`);
  });
  const twice = names.find((name, i) => names.indexOf(name) !== i);
  if (twice) throw new Error(`Two columns are both called "${cut(twice)}". Rename one.`);

  const dates = body.map(({ row, number }) => {
    const date = dateParts(row[0]);
    if (!date) throw new Error(`Line ${number}: "${cut(row[0])}" is not a date like 2026-03-14.`);
    return date;
  });
  const dayFirst = dayComesFirst(dates);

  const lineOf = new Map();
  const rows = body.map(({ row, number }, i) => {
    const [a, b, c] = dates[i].parts;
    const day = dates[i].iso ? toDay(a, b, c) : dayFirst ? toDay(c, b, a) : toDay(c, a, b);
    if (day === null) throw new Error(`Line ${number}: there is no such date as ${cut(row[0])}.`);
    if (lineOf.has(day)) {
      throw new Error(`Lines ${lineOf.get(day)} and ${number} are for the same day. Add them up.`);
    }
    lineOf.set(day, number);
    if (row.slice(width).some((cell) => cell !== "")) {
      throw new Error(`Line ${number} has more numbers than there are items.`);
    }
    const sold = names.map((name, k) => {
      const cell = row[k + 1] ?? "";
      const value = toNumber(cell, separator === ";");
      if (!Number.isFinite(value)) {
        throw new Error(`Line ${number}: "${cut(cell)}" is not a number.`);
      }
      if (value < 0) throw new Error(`Line ${number}: ${cut(cell)} is below zero.`);
      return value;
    });
    return { day, sold };
  });
  return { names, rows };
}

export const dayToText = (day) => new Date(day * DAY).toISOString().slice(0, 10);

const quote = (cell) => (/[",\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
export const toCsv = (rows) => rows.map((row) => row.map((c) => quote(String(c))).join(",")).join("\n");
