// Open whatever a visitor picks. What it is goes by its first bytes, not by its name.

import { readCells, readText } from "./table.js";
import { readXlsx } from "./xlsx.js";

const LARGEST = 5_000_000;
const startsWith = (bytes, ...first) => first.every((byte, i) => bytes[i] === byte);

function decode(bytes) {
  if (startsWith(bytes, 0xff, 0xfe)) return new TextDecoder("utf-16le").decode(bytes);
  if (startsWith(bytes, 0xfe, 0xff)) return new TextDecoder("utf-16be").decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    // what Excel on Windows writes when asked for a plain CSV
    return new TextDecoder("windows-1252").decode(bytes);
  }
}

/** { names, rows, sheet, text } or an Error to show as it is. `text` is only there for CSV. */
export async function readFile(bytes) {
  if (bytes.length > LARGEST) {
    throw new Error("That file is over 5 MB. Daily sales should be far smaller. Is it the right one?");
  }
  if (startsWith(bytes, 0x50, 0x4b)) {
    const { rows, sheet } = await readXlsx(bytes);
    return { ...readCells(rows), sheet };
  }
  if (startsWith(bytes, 0xd0, 0xcf, 0x11, 0xe0)) {
    throw new Error("That is an old .xls file or has a password. Save it as .xlsx without one.");
  }
  const text = decode(bytes);
  if (text.includes("\0") || text.startsWith("%PDF")) {
    throw new Error("That is not an Excel or CSV file.");
  }
  return { ...readText(text), sheet: null, text };
}
