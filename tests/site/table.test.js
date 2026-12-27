// Black box: what may be in a visitor's CSV, what comes out, and what they are told when it is wrong.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { clean, forecastNextWeek } from "../../web/forecast.js";
import { dayToText, readText, toCsv } from "../../web/table.js";

const model = JSON.parse(readFileSync(new URL("../../web/model.json", import.meta.url)));
const lines = (n, line, start = "2026-03-02") =>
  Array.from({ length: n }, (_, i) => line(dayToText(Date.parse(start) / 86400000 + i), i)).join("\n");
const read = (text) => {
  const { names, rows } = readText(text);
  return { names, rows: rows.map(({ day, sold }) => [dayToText(day), ...sold]) };
};
const plan = (text) => {
  const { names, rows } = readText(text);
  return forecastNextWeek(model, clean(rows, names));
};

const same = { names: ["soup", "pie"], rows: [["2026-03-14", 12, 5], ["2026-03-15", 9, 0]] };
for (const [what, text] of Object.entries({
  "commas": "date,soup,pie\n2026-03-14,12,5\n2026-03-15,9,0",
  "tabs from a spreadsheet": "date\tsoup\tpie\n2026-03-14\t12\t5\n2026-03-15\t9\t0",
  "semicolons": "date;soup;pie\n2026-03-14;12;5\n2026-03-15;9;0",
  "Windows line ends, a byte order mark and blank lines":
    "\uFEFFdate,soup,pie\r\n2026-03-14,12,5\r\n\r\n2026-03-15,9,0\r\n,,\r\n",
  "quotes": '"date","soup","pie"\n"2026-03-14","12","5"\n"2026-03-15","9","0"',
  "spaces": " date , soup , pie \n 2026-03-14 , 12 , 5 \n 2026-03-15 , 9 , 0 ",
  "an empty cell for nothing sold": "date,soup,pie\n2026-03-14,12,5\n2026-03-15,9,",
  "a short row": "date,soup,pie\n2026-03-14,12,5\n2026-03-15,9",
  "month first dates": "date,soup,pie\n3/14/2026,12,5\n3/15/2026,9,0",
  "day first dates": "date,soup,pie\n14/03/2026,12,5\n15/03/2026,9,0",
  "dots and a two digit year": "date,soup,pie\n14.3.26,12,5\n15.3.26,9,0",
  "a title above the column names": "March sales\n\ndate,soup,pie\n2026-03-14,12,5\n2026-03-15,9,0",
  "empty columns on the right": "date,soup,pie,,\n2026-03-14,12,5,,\n2026-03-15,9,0,,",
  "a time after the date": "date,soup,pie\n2026-03-14 21:00,12,5\n2026-03-15T21:00:00Z,9,0",
})) {
  test(`reads ${what}`, () => assert.deepEqual(read(text), same));
}

test("reads numbers with thousands and decimals", () => {
  assert.deepEqual(read('d,a\n2026-03-14,"1,234.5"').rows, [["2026-03-14", 1234.5]]);
  assert.deepEqual(read("d;a\n2026-03-14;1.234,5").rows, [["2026-03-14", 1234.5]]);
  assert.deepEqual(read("d;a\n2026-03-14;0,5").rows, [["2026-03-14", 0.5]]);
});

test("column names are optional", () => {
  assert.deepEqual(read("2026-03-14,12").names, ["Sales"]);
  assert.deepEqual(read("2026-03-14,12,3").names, ["Item 1", "Item 2"]);
});

test("a name may run over two lines", () => {
  const { names, rows } = read('date,"soup\n(large)"\n2026-03-14,1');
  assert.deepEqual([names, rows], [["soup (large)"], [["2026-03-14", 1]]]);
});

test("a name may hold a comma or a quote", () => {
  assert.deepEqual(read('date,"soup, hot","6"" pie"\n2026-03-14,1,2').names, ["soup, hot", '6" pie']);
});

for (const [what, text, reason] of [
  ["nothing", "", /nothing in that file/],
  ["only blank lines", "\n , \n", /nothing in that file/],
  ["only column names", "date,soup", /no sales under them/],
  ["one column", "date\n2026-03-14", /what you sold in the next/],
  ["plain writing", "hello\nthere", /what you sold in the next/],
  ["a word for a date", "date,soup\nyesterday,4", /Row 2: "yesterday" is not a date/],
  ["a word for a number", "date,soup\n2026-03-14,lots", /Row 2: "lots" is not a number/],
  ["a formula error", "date,soup\n2026-03-14,#REF!", /"#REF!" is not a number/],
  ["a negative number", "date,soup\n2026-03-14,-3", /Row 2: -3 is below zero/],
  ["infinity", "date,soup\n2026-03-14,1e999", /is not a number/],
  ["a day that does not exist", "date,soup\n2026-02-30,4", /no such date/],
  ["the same day twice", "date,soup\n2026-03-14,4\n2026-03-14,5", /Rows 2 and 3 are for the same day/],
  ["the same item twice", "date,soup,soup\n2026-03-14,4,5", /both called "soup"/],
  ["dates that could be either", "date,soup\n3/4/2026,4\n3/5/2026,5", /day first or month first/],
  ["dates in both orders", "date,soup\n14/3/2026,4\n3/15/2026,5", /Use one order/],
  ["too many cells", "date,soup\n2026-03-14,4,5", /more numbers than there are items/],
  ["a quote left open", 'date,"soup\n2026-03-14,4', /Row 1 has a quotation mark/],
  ["a total under the table", "date,soup\n2026-03-14,4\nTotal,4", /Row 3: "Total" is not a date/],
  ["a number without a date", "date,soup\n2026-03-14,4\n,5", /Row 3 has no date/],
  ["101 items", `date,${Array.from({ length: 101 }, (_, i) => `i${i}`)}\n2026-03-14,1`, /more than 100/],
  ["six days", lines(6, (d) => `${d},4`), /at least 7 days of sales. This has 6 days/],
  ["one day", "2026-03-14,4", /This has 1 day from/],
  ["no sales", lines(20, (d) => `${d},0`), /no sales in there/],
  ["a shut last week", lines(20, (d, i) => `${d},${i < 12 ? 5 : 0}`), /last 7 days/],
  ["a typo in the year", `${lines(9, (d) => `${d},4`)}\n2206-03-14,4`, /50 years apart/],
]) {
  test(`refuses ${what} and says why`, () => assert.throws(() => plan(text), { message: reason }));
}

test("the plan covers the 7 days after the last date", () => {
  const out = plan(lines(28, (d, i) => `${d},${20 + (i % 7) * 5}`));
  assert.deepEqual(out.days.map(dayToText), lines(7, (d) => d, "2026-03-30").split("\n"));
});

test("a costlier shortage never means preparing less, and nothing is negative", () => {
  for (const n of [7, 9, 28, 100, 400]) {
    const [{ amounts }] = plan(lines(n, (d, i) => `${d},${1 + ((i * 37) % 50)}`)).items;
    for (const row of amounts) {
      assert.ok(row[0] >= 0 && row.every((v, q) => Number.isFinite(v) && (!q || v >= row[q - 1])));
    }
  }
});

test("line order does not matter, and a day left out is the same as a day of zeros", () => {
  const line = (d, i) => `${d},${i % 7 === 6 ? 0 : 10 + (i % 5)}`;
  const text = lines(28, line).split("\n");
  const expected = plan(text.join("\n"));
  assert.deepEqual(plan([...text].reverse().join("\n")), expected);
  assert.deepEqual(plan(text.filter((_, i) => i % 7 !== 6 || i === 27).join("\n")), expected);
});

test("a dish younger than a week waits, a dropped one is zero", () => {
  const out = plan(`date,main,young,gone\n${lines(90, (d, i) => `${d},9,${i > 85 ? 4 : 0},${i < 20 ? 6 : 0}`)}`);
  assert.equal(out.items[1].amounts, null);
  assert.ok(out.items[2].amounts.flat().every((v) => v === 0));
  assert.ok(out.items[0].amounts.flat().every((v) => v > 0));
});

test("a saved list survives names with commas, quotes and line breaks", () => {
  assert.equal(toCsv([["a,b", 'say "hi"', 3]]), '"a,b","say ""hi""",3');
});
