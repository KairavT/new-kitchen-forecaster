// Turn the cells of a file into dates and sales. Every refusal says what to change and in which row.

const MOST_ITEMS = 100;
const DAY = 86400000;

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

/** Rows of a text file, numbered as a spreadsheet would number them. */
export function readText(text) {
  const plain = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const head = plain.trimStart().split("\n", 1)[0];
  const separator = head.includes("\t") ? "\t" : head.includes(";") ? ";" : ",";
  const cells = split(plain, separator).map((row, i) => ({ row, number: i + 1 }));
  return readCells(cells, separator === ";");
}

/**
 * Takes [{ row: [text, ...], number }] and returns { names, rows: [{ day, sold }] }, or throws an
 * Error to show as it is. With `comma`, 1.234,5 is the way numbers are written.
 */
export function readCells(cells, comma = false) {
  const filled = cells.filter(({ row }) => row.some((cell) => cell !== ""));
  if (!filled.length) throw new Error("There is nothing in that file.");
  const lengthOf = ({ row }) => row.findLastIndex((cell) => cell !== "") + 1;
  // a title above the column names, which Numbers adds to everything it exports
  const isTitle = (line) => lengthOf(line) === 1 && dateParts(line.row[0]) === null;
  const table = filled.slice(Math.max(filled.findIndex((line) => !isTitle(line)), 0));

  const hasHeader = dateParts(table[0].row[0] ?? "") === null;
  const body = hasHeader ? table.slice(1) : table;
  if (!body.length) throw new Error("There are column names but no sales under them.");
  const width = hasHeader ? lengthOf(table[0]) : Math.max(...body.map(lengthOf));
  if (width < 2) {
    throw new Error("Each row needs a date in the first column and what you sold in the next.");
  }
  if (width - 1 > MOST_ITEMS) throw new Error(`That is more than ${MOST_ITEMS} items. Use fewer.`);
  const names = Array.from({ length: width - 1 }, (_, i) => {
    const name = hasHeader ? table[0].row[i + 1].replace(/\s+/g, " ") : "";
    return name || (width === 2 ? "Sales" : `Item ${i + 1}`);
  });
  const twice = names.find((name, i) => names.indexOf(name) !== i);
  if (twice) throw new Error(`Two columns are both called "${cut(twice)}". Rename one.`);

  const dates = body.map(({ row, number }) => {
    const text = row[0] ?? "";
    const date = dateParts(text);
    if (date) return date;
    if (text === "") throw new Error(`Row ${number} has no date in the first column.`);
    throw new Error(`Row ${number}: "${cut(text)}" is not a date like 2026-03-14.`);
  });
  const dayFirst = dayComesFirst(dates);

  const rowOf = new Map();
  const rows = body.map(({ row, number }, i) => {
    const [a, b, c] = dates[i].parts;
    const day = dates[i].iso ? toDay(a, b, c) : dayFirst ? toDay(c, b, a) : toDay(c, a, b);
    if (day === null) throw new Error(`Row ${number}: there is no such date as ${cut(row[0])}.`);
    if (rowOf.has(day)) {
      throw new Error(`Rows ${rowOf.get(day)} and ${number} are for the same day. Add them up.`);
    }
    rowOf.set(day, number);
    if (row.slice(width).some((cell) => cell !== "")) {
      throw new Error(`Row ${number} has more numbers than there are items.`);
    }
    const sold = names.map((name, k) => {
      const cell = row[k + 1] ?? "";
      const value = toNumber(cell, comma);
      if (!Number.isFinite(value)) throw new Error(`Row ${number}: "${cut(cell)}" is not a number.`);
      if (value < 0) throw new Error(`Row ${number}: ${cut(cell)} is below zero.`);
      return value;
    });
    return { day, sold };
  });
  return { names, rows };
}

export const dayToText = (day) => new Date(day * DAY).toISOString().slice(0, 10);

const quote = (cell) => (/[",\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
export const toCsv = (rows) => rows.map((row) => row.map((c) => quote(String(c))).join(",")).join("\n");
