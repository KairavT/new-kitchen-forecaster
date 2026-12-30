// Black box: what may be in a visitor's CSV, what comes out, and what they are told when it is wrong.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { checkLastWeek, clean, forecastNextWeek, shutWeekdays } from "../../web/forecast.js";
import { dayToText, fromTo, readText, toCsv } from "../../web/table.js";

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
  "a total under the table": "date,soup,pie\n2026-03-14,12,5\n2026-03-15,9,0\nTotal,21,5",
  "a column of weekdays": "date,day,soup,pie\n2026-03-14,Sat,12,5\n2026-03-15,Sunday,9,0",
  "the date in another column": "day,date,soup,pie\nSat,2026-03-14,12,5\nSun,2026-03-15,9,0",
  "months as words": 'date,soup,pie\n"Mar 14, 2026",12,5\n"Sunday, March 15, 2026",9,0',
  "months as words, day first": "date,soup,pie\n14 Mar 2026,12,5\n15. March 2026,9,0",
  "one row per sale": "date,item,quantity\n2026-03-14,soup,8\n2026-03-14,pie,5\n2026-03-14,soup,4\n2026-03-15,soup,9",
  "a till export with more columns than it needs":
    "Order ID,Date,Time,Category,Item Name,Qty,Net Price\n" +
    "101,3/14/2026,11:02,Mains,soup,12,60.00\n102,3/14/2026,12:40,Bakes,pie,5,20.00\n103,3/15/2026,12:41,Mains,soup,9,45.00",
  "sales with the time and a refund":
    "item,sold,date\nsoup,13,3/14/2026 9:05 PM\npie,5,\"3/14/2026, 9:05 PM\"\nsoup,-1,3/14/2026 9:07 PM\nsoup,9,3/15/2026 1:00 PM",
  "sales with names in another language":
    "Datum;Artikel;Menge\n14.03.2026;soup;12\n14.03.2026;pie;5\n15.03.2026;soup;9",
  "sales without column names": "2026-03-14,soup,12\n2026-03-14,pie,5\n2026-03-15,soup,9",
  "a total under the sales": "date,item,qty\n2026-03-14,soup,12\n2026-03-14,pie,5\n2026-03-15,soup,9\n,Total,26",
  "a time after the date": "date,soup,pie\n2026-03-14 21:00,12,5\n2026-03-15T21:00:00Z,9,0",
})) {
  test(`reads ${what}`, () => assert.deepEqual(read(text), same));
}

test("reads numbers with thousands and decimals", () => {
  assert.deepEqual(read('d,a\n2026-03-14,"1,234.5"').rows, [["2026-03-14", 1234.5]]);
  assert.deepEqual(read("d;a\n2026-03-14;1.234,5").rows, [["2026-03-14", 1234.5]]);
  assert.deepEqual(read("d;a\n2026-03-14;0,5").rows, [["2026-03-14", 0.5]]);
});

test("sales are listed from the best seller down, and past 100 items the rest are counted", () => {
  const few = readText("date,item,qty\n2026-03-14,tea,1\n2026-03-14,soup,9\n2026-03-15,pie,4");
  assert.deepEqual([few.names, few.leftOut], [["soup", "pie", "tea"], 0]);
  const many = Array.from({ length: 130 }, (_, i) => `2026-03-14,dish ${i},${i + 1}`).join("\n");
  const { names, leftOut } = readText(`date,item,qty\n${many}`);
  assert.deepEqual([names.length, names[0], names[99], leftOut], [100, "dish 129", "dish 30", 30]);
});

test("a menu that looks like something else is left alone", () => {
  assert.deepEqual(read("date,item,qty\n2026-03-14,Sundae,3\n2026-03-15,Sundae,4").names, ["Sundae"]);
  assert.deepEqual(read("item,date,qty\nTotal breakfast,2026-03-14,3").names, ["Total breakfast"]);
  assert.deepEqual(read("date,Total,Name\n2026-03-14,3,4").names, ["Total", "Name"]);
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
  ["a note under the table", "date,soup\n2026-03-14,4\nAsk Sam,4", /Row 3: "Ask Sam" is not a date/],
  ["a made-up month", "date,soup\n14 Mur 2026,4", /"14 Mur 2026" is not a date/],
  ["dates alone", "date,day\n2026-03-14,Sat", /no sales next to them/],
  ["words next to the day's sales", "date,weather,soup\n2026-03-14,sunny,4\n2026-03-15,rain,5", /"sunny" is not a number/],
  ["sales with only a price", "date,item,price\n2026-03-14,soup,4.5\n2026-03-14,pie,3", /Call it "Quantity"/],
  ["sales with two unknown numbers", "date,item,x,y\n2026-03-14,soup,4,5", /Call it "Quantity"/],
  ["sales with a word for a count", "date,item,qty\n2026-03-14,soup,4\n2026-03-14,pie,lots", /Row 3: "lots" is not a number/],
  ["a sale of nothing in particular", "date,item,qty\n2026-03-14,soup,4\n2026-03-14,,2", /Row 3 does not say which item/],
  ["several places at once", "date,location,item,qty\n2026-03-14,North,soup,4\n2026-03-14,South,soup,2", /from 2 places under "location"/],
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

test("one row per sale gives the same plan as one row per day", () => {
  const sold = (i) => [20 + (i % 7) * 5, 8 + (i % 3)];
  const byDay = `date,soup,pie\n${lines(28, (d, i) => `${d},${sold(i)}`)}`;
  const bySale = lines(28, (d, i) => `${d},soup,${sold(i)[0] - 3}\n${d},pie,${sold(i)[1]}\n${d},soup,3`);
  assert.deepEqual(plan(`date,item,qty\n${bySale}`), plan(byDay));
});

const check = (text) => {
  const { names, rows } = readText(text);
  return checkLastWeek(model, clean(rows, names));
};

test("the check forecasts the last week without looking at it", () => {
  const line = (d, i) => `${d},${20 + (i % 7) * 5}`;
  const steady = check(lines(28, line));
  assert.deepEqual(steady.items[0].amounts, plan(lines(21, line)).items[0].amounts);
  assert.deepEqual([steady.inside, steady.of], [7, 7]);
  const wild = check(lines(28, (d, i) => (i < 21 ? line(d, i) : `${d},900`)));
  assert.deepEqual(wild.items[0].amounts, steady.items[0].amounts);
  assert.deepEqual([wild.inside, wild.of], [0, 7]);
});

test("the check needs two weeks, and skips shut days and items it cannot judge", () => {
  assert.equal(check(lines(13, (d) => `${d},9`)), null);
  assert.equal(check(lines(14, (d) => `${d},9`)).of, 7);
  const shut = check(lines(28, (d, i) => `${d},${i % 7 === 6 ? 0 : 9}`));
  assert.equal(shut.of, 6);
  const menu = check(`date,main,new,gone\n${lines(90, (d, i) => `${d},9,${i > 80 ? 4 : 0},${i < 20 ? 6 : 0}`)}`);
  assert.deepEqual(menu.items.map(({ of }) => of), [7, 0, 0]);
  assert.equal(menu.of, 7);
  assert.equal(check(lines(90, (d, i) => `${d},${i < 5 || i > 84 ? 9 : 0}`)), null);
});

test("a weekday is shut if nothing sold on it for 4 weeks, or for as long as there is", () => {
  const shut = (n, line) => {
    const { names, rows } = readText(`date,soup,pie\n${lines(n, line)}`); // starts on a Monday
    return [...shutWeekdays(clean(rows, names))].sort();
  };
  const without = (...off) => (d, i) => `${d},0,${off.includes(i % 7) ? 0 : 9}`;
  assert.deepEqual(shut(60, without()), []);
  assert.deepEqual(shut(60, without(1, 6)), [1, 6]);
  assert.deepEqual(shut(7, without(3)), [3]);
  assert.deepEqual(shut(60, (d, i) => (i === 57 ? `${d},0,0` : `${d},0,9`)), []); // one day off
  assert.deepEqual(shut(56, (d, i) => (i < 28 ? without() : without(2))(d, i)), [2]); // since 4 weeks
});

test("a saved list survives names with commas, quotes and line breaks", () => {
  assert.equal(toCsv([["a,b", 'say "hi"', 3]]), '"a,b","say ""hi""",3');
});

test("the dates a file covers name both years when they differ", () => {
  const day = (text) => Date.parse(text) / 86400000;
  assert.equal(fromTo(day("2026-03-02"), day("2026-03-29")), "Mar 2 to Mar 29, 2026");
  assert.equal(fromTo(day("2025-12-30"), day("2026-12-27")), "Dec 30, 2025 to Dec 27, 2026");
  assert.equal(fromTo(day("2026-01-01"), day("2026-12-31")), "Jan 1 to Dec 31, 2026");
  assert.equal(fromTo(day("2025-12-31"), day("2026-01-06")), "Dec 31, 2025 to Jan 6, 2026");
});
