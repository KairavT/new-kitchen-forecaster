// Whole files, as a visitor would pick them: workbooks written by three programs, workbooks made
// here for what those did not cover, and files that are broken or something else.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { crc32, deflateRawSync } from "node:zlib";

import { readFile } from "../../web/file.js";
import { dayToText } from "../../web/table.js";

const open = (path) => new Uint8Array(readFileSync(new URL(path, import.meta.url)));
const bytes = (text) => new TextEncoder().encode(text);
const read = async (file) => {
  const { names, rows, sheet } = await readFile(file);
  return { names, rows: rows.map(({ day, sold }) => [dayToText(day), ...sold]), sheet };
};

/** A zip of { name: text }. */
function zip(parts, method = 8) {
  const local = [];
  const directory = [];
  let offset = 0;
  for (const [name, text] of Object.entries(parts)) {
    const raw = Buffer.from(text);
    const data = method ? deflateRawSync(raw) : raw;
    const sizes = Buffer.alloc(12);
    sizes.writeUInt32LE(crc32(raw), 0);
    sizes.writeUInt32LE(data.length, 4);
    sizes.writeUInt32LE(raw.length, 8);
    const common = Buffer.concat([Buffer.from([20, 0, 0, 0, method, 0, 0, 0, 0, 0]), sizes, Buffer.from([name.length, 0, 0, 0])]);
    const at = Buffer.alloc(14);
    at.writeUInt32LE(offset, 10);
    local.push(Buffer.from("PK\x03\x04"), common, Buffer.from(name), data);
    directory.push(Buffer.from("PK\x01\x02\x14\x00"), common, at, Buffer.from(name));
    offset += 4 + common.length + name.length + data.length;
  }
  const middle = Buffer.concat(directory);
  const end = Buffer.alloc(18);
  end.writeUInt16LE(Object.keys(parts).length, 4);
  end.writeUInt16LE(Object.keys(parts).length, 6);
  end.writeUInt32LE(middle.length, 8);
  end.writeUInt32LE(offset, 12);
  return new Uint8Array(Buffer.concat([...local, middle, Buffer.from("PK\x05\x06"), end]));
}

/** A workbook with one sheet, whose rows are given as XML. Style 1 is a date. */
function workbook(rows, { extra = {}, book = "", method = 8, format = "yyyy\\-mm\\-dd" } = {}) {
  return zip(
    {
      "xl/workbook.xml": `<workbook>${book}<sheets><sheet name="A" sheetId="1" r:id="rId1"/></sheets></workbook>`,
      "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
      "xl/styles.xml": `<styleSheet><numFmts count="1"><numFmt numFmtId="164" formatCode="${format}"/></numFmts><cellStyleXfs><xf numFmtId="14"/></cellStyleXfs><cellXfs><xf numFmtId="0"/><xf numFmtId="164"><alignment/></xf></cellXfs></styleSheet>`,
      "xl/worksheets/sheet1.xml": `<worksheet><cols><col min="1"/></cols><sheetData>${rows}</sheetData></worksheet>`,
      ...extra,
    },
    method,
  );
}
const head = '<row r="1"><c r="A1" t="inlineStr"><is><t>date</t></is></c><c r="B1" t="inlineStr"><is><t>soup</t></is></c></row>';
const line = (cells) => workbook(`${head}<row r="2">${cells}</row>`);
const soup = (value) => ({ names: ["soup"], rows: [["2026-03-14", value]], sheet: null });
const day = '<c r="A2" s="1"><v>46095</v></c>';

const sample = await read(open("../../web/sample.csv"));
for (const program of ["xlsxwriter", "openpyxl", "numbers"]) {
  test(`a workbook from ${program} reads the same as the CSV`, async () => {
    const { sheet, ...rest } = await read(open(`files/${program}.xlsx`));
    assert.deepEqual({ ...rest, sheet: null }, sample);
    // that file starts with a hidden sheet and ends with an empty one
    assert.equal(sheet, program === "openpyxl" ? "Till export" : null);
  });
}

for (const [what, file, expected] of [
  ["a date and a number", line(`${day}<c r="B2"><v>12.5</v></c>`), soup(12.5)],
  ["a time of day with the date", line('<c r="A2" s="1"><v>46095.99</v></c><c r="B2"><v>1</v></c>'), soup(1)],
  ["a date just under midnight from rounding", line('<c r="A2" s="1"><v>46094.99999999999</v></c><c r="B2"><v>1</v></c>'), soup(1)],
  ["dates typed as text", line('<c r="A2" t="inlineStr"><is><t>14.03.2026</t></is></c><c r="B2"><v>1</v></c>'), soup(1)],
  ["ISO date cells", line('<c r="A2" t="d"><v>2026-03-14T00:00:00</v></c><c r="B2"><v>1</v></c>'), soup(1)],
  ["a formula with its saved result", line(`${day}<c r="B2"><f>SUM(C2:D2)</f><v>7</v></c>`), soup(7)],
  ["an empty cell", line(`${day}<c r="B2" s="0"/>`), soup(0)],
  ["cells without references", workbook(`${head.replace(/ r="\w+"/g, "")}<row><c s="1"><v>46095</v></c><c><v>3</v></c></row>`), soup(3)],
  ["a workbook that is not compressed", workbook(`${head}<row r="2">${day}<c r="B2"><v>4</v></c></row>`, { method: 0 }), soup(4)],
  ["tags with a prefix", workbook(`${head}<row r="2">${day}<c r="B2"><v>4</v></c></row>`.replace(/<(\/?)/g, "<$1x:")), soup(4)],
  [
    "dates counted from 1904",
    workbook(`${head}<row r="2"><c r="A2" s="1"><v>44633</v></c><c r="B2"><v>1</v></c></row>`, { book: '<workbookPr date1904="1"/>' }),
    soup(1),
  ],
  [
    "shared strings with colours, reading aids and symbols",
    workbook(`<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="2">${day}<c r="B2"><v>1</v></c></row>`, {
      extra: { "xl/sharedStrings.xml": "<sst><si><t>date</t></si><si><r><t>Fish &amp; </t></r><r><rPr/><t>chips &#x1F35F;</t></r><rPh><t>no</t></rPh></si></sst>" },
    }),
    { ...soup(1), names: ["Fish & chips 🍟"] },
  ],
]) {
  test(`reads ${what}`, async () => assert.deepEqual(await read(file), expected));
}

test("reads a workbook with one row per sale", async () => {
  const text = (at, value) => `<c r="${at}" t="inlineStr"><is><t>${value}</t></is></c>`;
  const sale = (r, serial, item, qty) =>
    `<row r="${r}">${text(`A${r}`, item)}<c r="B${r}" s="1"><v>${serial}</v></c><c r="C${r}"><v>${qty}</v></c></row>`;
  const rows = [sale(2, 46095.5, "soup", 8), sale(3, 46095.7, "pie", 5), sale(4, 46095.8, "soup", 4), sale(5, 46096.5, "soup", 9)];
  const file = workbook(`<row r="1">${text("A1", "Product")}${text("B1", "Sold at")}${text("C1", "Qty")}</row>${rows.join("")}`);
  const sold = [["2026-03-14", 12, 5], ["2026-03-15", 9, 0]];
  assert.deepEqual(await read(file), { names: ["soup", "pie"], rows: sold, sheet: null });
});

test("reads a date format with words and colours, and tells it from one without a date", async () => {
  const cells = `${head}<row r="2">${day}<c r="B2"><v>4</v></c></row>`;
  assert.deepEqual(await read(workbook(cells, { format: "[Red]dddd&quot; the &quot;d" })), soup(4));
  await assert.rejects(read(workbook(cells, { format: "0.0&quot; days&quot;" })), /"46095" is not a date/);
});

for (const [what, text] of [
  ["UTF-8", bytes("date,crème\n2026-03-14,4")],
  ["UTF-8 with a mark", bytes("\uFEFFdate,crème\n2026-03-14,4")],
  ["Windows", Uint8Array.from("date,crème\n2026-03-14,4", (c) => c.charCodeAt(0))],
  ["UTF-16", new Uint8Array(Buffer.from("\uFEFFdate\tcrème\n2026-03-14\t4", "utf16le"))],
]) {
  test(`reads a ${what} CSV`, async () => {
    assert.deepEqual(await read(text), { ...soup(4), names: ["crème"] });
  });
}

const real = open("files/xlsxwriter.xlsx");
for (const [what, file, reason] of [
  ["a formula without a result", line(`${day}<c r="B2"><f>1+1</f></c>`), /Cell B2 is a formula without a saved result/],
  ["a formula error", line(`${day}<c r="B2" t="e"><v>#REF!</v></c>`), /Row 2: "#REF!" is not a number/],
  ["a tick box", line(`${day}<c r="B2" t="b"><v>1</v></c>`), /"TRUE" is not a number/],
  ["a date in place of an amount", line(`${day}<c r="B2" s="1"><v>5</v></c>`), /is not a number/],
  ["a negative amount", line(`${day}<c r="B2"><v>-2</v></c>`), /Row 2: -2 is below zero/],
  ["an empty workbook", workbook(""), /nothing in that workbook/],
  ["a workbook cut short", real.slice(0, 4000), /may be damaged/],
  ["a workbook with a hole in it", real.map((b, i) => (i > 1500 && i < 3000 ? 0 : b)), /may be damaged/],
  ["another kind of zip", zip({ "word/document.xml": "<w/>" }), /not an Excel workbook/],
  ["an old or locked workbook", new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 0xa1]), /old .xls file or has a password/],
  ["a PDF", bytes("%PDF-1.7 ..."), /not an Excel or CSV file/],
  ["a picture", new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0, 0, 0]), /not an Excel or CSV file/],
  ["an empty file", new Uint8Array(), /nothing in that file/],
  ["a huge file", new Uint8Array(5_000_001), /over 5 MB/],
  ["a small file that unpacks to 70 MB", workbook(" ".repeat(70_000_000)), /too large/],
]) {
  test(`refuses ${what} and says why`, () => assert.rejects(read(file), { message: reason }));
}
