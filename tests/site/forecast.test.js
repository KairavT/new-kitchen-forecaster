// White box: the browser's forecaster against Python's answers for 51 made-up kitchens.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { clean, forecastNextWeek, ownRidge, weekday } from "../../web/forecast.js";

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const model = read("../../web/model.json");
const toDay = (text) => Date.parse(`${text}T00:00:00Z`) / 86400000;

function fromTable({ dates, items }) {
  const names = Object.keys(items);
  return clean(dates.map((d, i) => ({ day: toDay(d), sold: names.map((n) => items[n][i]) })), names);
}

test("matches Python on every made-up kitchen", () => {
  const cases = read("expected.json");
  let compared = 0;
  let worst = 0;
  const off = [];
  for (const [k, { sales, plan }] of cases.entries()) {
    const ours = forecastNextWeek(model, fromTable(sales));
    for (const { name, amounts } of ours.items) {
      const theirs = plan[name];
      if (amounts === null) {
        assert.ok(theirs.flat().every((v) => v === null), `case ${k} ${name}`);
        continue;
      }
      amounts.forEach((row, d) =>
        row.forEach((value, q) => {
          const gap = Math.abs(value - theirs[d][q]) / Math.max(Math.abs(theirs[d][q]), 1);
          worst = Math.max(worst, gap);
          compared += 1;
          if (gap > 1e-6) off.push(`case ${k} ${name} day ${d} q${q}: ${value} vs ${theirs[d][q]}`);
        }),
      );
    }
  }
  console.log(`compared ${compared} amounts, ${off.length} differ, worst gap ${worst}`);
  assert.deepEqual(off.slice(0, 5), []);
  assert.ok(compared > 3000);
});

test("weekday counts from Monday", () => {
  assert.equal(weekday(toDay("2026-03-02")), 0);
  assert.equal(weekday(toDay("2026-03-08")), 6);
  assert.equal(weekday(toDay("1969-12-31")), 2);
});

test("a kitchen that sold nothing gets a zero ridge, not a division by zero", () => {
  const days = [0, 1, 2, 3, 4, 5, 6];
  assert.deepEqual(ownRidge(days, days.map(() => 0), days.map(() => true), [7, 8]), [0, 0]);
});
