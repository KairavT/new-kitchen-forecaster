// Read the cells of an Excel workbook. An .xlsx file is a zip of XML files, and browsers can
// already unpack those, so this needs no library.

import { dayToText } from "./table.js";

// far more than daily sales need, so a small file cannot unpack into something enormous
const LARGEST_PART = 60_000_000;
const DAMAGED = "That workbook could not be read, it may be damaged. Save it again, or save it as CSV.";

/** Where each file in the zip is, from the directory at its end. */
function listZip(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error(DAMAGED);
  const parts = new Map();
  let at = view.getUint32(end + 16, true);
  for (let i = view.getUint16(end + 10, true); i > 0; i--) {
    if (view.getUint32(at, true) !== 0x02014b50) throw new Error(DAMAGED);
    const nameLength = view.getUint16(at + 28, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength));
    const local = view.getUint32(at + 42, true);
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
    parts.set(name, {
      packed: view.getUint16(at + 10, true) !== 0,
      bytes: bytes.subarray(start, start + view.getUint32(at + 20, true)),
    });
    at += 46 + nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }
  return parts;
}

async function unpack(part) {
  if (!part.packed) return new TextDecoder().decode(part.bytes);
  if (typeof DecompressionStream === "undefined") {
    throw new Error("This browser is too old to open Excel files. Save the sheet as CSV instead.");
  }
  const stream = new Blob([part.bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return text + decoder.decode();
    size += value.length;
    if (size > LARGEST_PART) {
      await reader.cancel();
      throw new Error("That workbook is too large. Copy the daily sales into one of their own.");
    }
    text += decoder.decode(value, { stream: true });
  }
}

const ENTITIES = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };
const unescape = (text) =>
  text.replace(/&(?:#x([\da-f]+)|#(\d+)|(\w+));/gi, (all, hex, decimal, name) => {
    if (name) return ENTITIES[name] ?? all;
    return String.fromCodePoint(hex ? Number.parseInt(hex, 16) : Number(decimal));
  });

/** Every <name> element in some XML as { attributes, inside }. Elements of a name never nest here. */
function* elements(xml, name) {
  const pattern = `<(?:\\w+:)?${name}(?=[\\s/>])([^>]*?)(?:/>|>([\\s\\S]*?)</(?:\\w+:)?${name}\\s*>)`;
  for (const [, attributes, inside] of xml.matchAll(new RegExp(pattern, "g"))) {
    yield { attributes, inside: inside ?? "" };
  }
}

function attribute(attributes, name) {
  const found = attributes.match(new RegExp(`(?:^|\\s)(?:\\w+:)?${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`));
  return found ? unescape(found[1] ?? found[2]) : null;
}

/** The text of a cell or shared string: all its <t> runs, but not the reading aids in <rPh>. */
const textOf = (xml) =>
  [...elements(xml.replace(/<(?:\w+:)?rPh[\s\S]*?<\/(?:\w+:)?rPh>/g, ""), "t")]
    .map(({ inside }) => unescape(inside))
    .join("");

/** For each cell style, whether it shows its number as a date. */
function dateStyles(xml) {
  const isDate = new Map();
  for (const id of [14, 15, 16, 17, 22, 27, 28, 29, 30, 31, 34, 35, 36]) isDate.set(id, true);
  for (let id = 50; id <= 58; id++) isDate.set(id, true);
  for (const { attributes } of elements(xml, "numFmt")) {
    const code = attribute(attributes, "formatCode") ?? "";
    // what is left without "quoted text", escaped letters and [colours] is the pattern itself
    const pattern = code.replace(/"[^"]*"|\\.|_.|\[[^\]]*\]/g, "");
    isDate.set(Number(attribute(attributes, "numFmtId")), /[dy]/i.test(pattern));
  }
  const [formats] = elements(xml, "cellXfs");
  return [...elements(formats?.inside ?? "", "xf")].map(({ attributes }) => {
    return isDate.get(Number(attribute(attributes, "numFmtId"))) ?? false;
  });
}

/** "B7" is column 1, counted from 0. */
const columnOf = (reference) =>
  [...reference.match(/^[A-Z]+/)[0]].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1;

function readSheet(xml, { strings, isDate, epoch }) {
  const rows = [];
  let number = 0;
  for (const { attributes, inside } of elements(xml, "row")) {
    number = Number(attribute(attributes, "r") ?? number + 1);
    const row = [];
    let column = -1;
    for (const cell of elements(inside, "c")) {
      const reference = attribute(cell.attributes, "r");
      column = reference ? columnOf(reference) : column + 1;
      const type = attribute(cell.attributes, "t") ?? "n";
      const [value] = elements(cell.inside, "v");
      let text = unescape(value?.inside ?? "").trim();
      if (type === "s") text = strings[Number(text)] ?? "";
      else if (type === "inlineStr") text = textOf(cell.inside);
      else if (type === "b") text = text === "1" ? "TRUE" : "FALSE";
      else if (type === "n" && text !== "" && isDate[Number(attribute(cell.attributes, "s") ?? 0)]) {
        // days since the end of 1899, or since 1904 in some workbooks from older Macs
        text = dayToText(Math.floor(Number(text) + 1e-6) - epoch);
      }
      if (!value && type !== "inlineStr" && /<(?:\w+:)?f[\s/>]/.test(cell.inside)) {
        const name = reference ?? `in row ${number}`;
        throw new Error(`Cell ${name} is a formula without a saved result. Open the file in Excel and save it.`);
      }
      if (text.trim() !== "") row[column] = text.trim();
    }
    if (row.length) rows.push({ row: Array.from(row, (cell) => cell ?? ""), number });
  }
  return rows;
}

async function readWorkbook(bytes) {
  const parts = listZip(bytes);
  const path = [...parts.keys()].find((name) => /(^|\/)workbook\.xml$/.test(name));
  if (!path) throw new Error("That is not an Excel workbook. Save it as .xlsx or CSV and open that.");
  const folder = path.slice(0, -"workbook.xml".length);
  const read = async (name) => (parts.has(name) ? unpack(parts.get(name)) : "");

  const [book, links, styles, shared] = await Promise.all(
    ["workbook.xml", "_rels/workbook.xml.rels", "styles.xml", "sharedStrings.xml"].map((name) => {
      return read(folder + name);
    }),
  );
  const targets = new Map(
    [...elements(links, "Relationship")].map(({ attributes }) => {
      const target = attribute(attributes, "Target");
      return [attribute(attributes, "Id"), target.startsWith("/") ? target.slice(1) : folder + target];
    }),
  );
  const [settings] = elements(book, "workbookPr");
  const from1904 = ["1", "true"].includes(attribute(settings?.attributes ?? "", "date1904"));
  const context = {
    strings: [...elements(shared, "si")].map(({ inside }) => textOf(inside)),
    isDate: dateStyles(styles),
    epoch: from1904 ? 24107 : 25569,
  };
  const sheets = [...elements(book, "sheet")]
    .map(({ attributes }) => attributes)
    .filter((sheet) => ["visible", null].includes(attribute(sheet, "state")));
  for (const sheet of sheets) {
    const rows = readSheet(await read(targets.get(attribute(sheet, "id"))), context);
    if (rows.length) return { rows, sheet: sheets.length > 1 ? attribute(sheet, "name") : null };
  }
  throw new Error("There is nothing in that workbook.");
}

/**
 * The first sheet with anything in it, as { rows: [{ row: [text, ...], number }], sheet }. `sheet`
 * is its name if there were others to choose from.
 */
export async function readXlsx(bytes) {
  try {
    return await readWorkbook(bytes);
  } catch (error) {
    // our own errors are written to be read, anything else means the file is not what it should be
    throw error.constructor === Error ? error : new Error(DAMAGED);
  }
}
