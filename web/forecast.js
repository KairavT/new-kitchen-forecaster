// The forecaster from src/new_kitchen/anywhere.py, for the browser. Nothing here touches the page.
// tests/site checks it against Python's own answers.
//
// Days are whole numbers counted from 1 January 1970. Sales are { days, items: [{ name, sold }] }
// with one entry per day and no gaps, which is what clean() returns.

const DAY = 86400000;
const NOTHING = Number.NaN;

export const weekday = (day) => (((day + 3) % 7) + 7) % 7; // 0 is Monday
const month = (day) => new Date(day * DAY).getUTCMonth() + 1;
const sum = (values) => values.reduce((a, b) => a + b, 0);

/** Put rows in date order, fill missing days with zeros and refuse what cannot be forecast. */
export function clean(rows, names, fewestDays = 7) {
  if (!rows.length || !names.length || !rows.some((r) => r.sold.some((v) => v > 0))) {
    throw new Error("There are no sales in there to learn from.");
  }
  const sorted = [...rows].sort((a, b) => a.day - b.day);
  const first = sorted.find((r) => r.sold.some((v) => v > 0)).day;
  const last = sorted[sorted.length - 1].day;
  if (last - sorted[0].day > 20000) {
    throw new Error("The dates are more than 50 years apart. Check the years for a typo.");
  }
  const length = last - first + 1;
  if (length < fewestDays) {
    const have = length === 1 ? "1 day" : `${length} days`;
    throw new Error(`It takes at least ${fewestDays} days of sales. This has ${have} from the first sale on.`);
  }
  const items = names.map((name) => ({ name, sold: new Array(length).fill(0) }));
  for (const row of sorted) {
    if (row.day < first) continue;
    row.sold.forEach((value, i) => (items[i].sold[row.day - first] = value));
  }
  if (!items.some((item) => item.sold.slice(-7).some((v) => v > 0))) {
    throw new Error("Nothing was sold in the last 7 days, so there is no recent level to go on.");
  }
  return { days: Array.from({ length }, (_, i) => first + i), items };
}

/** Solve a small symmetric system for several right-hand sides, by elimination. */
function solve(matrix, right) {
  const n = matrix.length;
  const a = matrix.map((row, i) => [...row, ...right[i]]);
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const share = a[j][i] / a[i][i];
      for (let k = i; k < a[j].length; k++) a[j][k] -= share * a[i][k];
    }
  }
  for (let i = n - 1; i >= 0; i--) {
    for (let k = n; k < a[i].length; k++) {
      for (let j = i + 1; j < n; j++) a[i][k] -= a[i][j] * a[j][k];
      a[i][k] /= a[i][i];
    }
  }
  return a.map((row) => row.slice(n));
}

function median(values) {
  const v = [...values].sort((a, b) => a - b);
  const middle = (v.length - 1) / 2;
  return (v[Math.floor(middle)] + v[Math.ceil(middle)]) / 2;
}

/** The kitchen's own ridge regression: a level and a weekday shape, recent days first. */
export function ownRidge(days, sold, open, ahead) {
  // the last column is the temperature, which is a constant -1 when there is no weather
  const describe = (day) => {
    const x = new Array(8).fill(0);
    x[weekday(day)] = 1;
    x[7] = -1;
    return x;
  };
  const seen = days.map((day, i) => i).filter((i) => open[i]);
  const x = seen.map((i) => describe(days[i]));
  const y = seen.map((i) => sold[i]);
  const weight = seen.map((i) => 0.5 ** ((days.length - i) / 112));
  const level = sum(y.map((v, i) => v * weight[i])) / sum(weight);
  if (level === 0) return ahead.map(() => 0);
  const target = y.map((v) => v / level - 1);

  const gram = Array.from({ length: 8 }, (_, a) =>
    Array.from({ length: 8 }, (_, b) => {
      return sum(x.map((row, i) => row[a] * row[b] * weight[i])) + (a === b ? 1 : 0);
    }),
  );
  const identity = gram.map((_, a) => gram.map((_, b) => (a === b ? 1 : 0)));
  const inverse = solve(gram, identity);
  const moment = gram.map((_, a) => sum(x.map((row, i) => row[a] * target[i] * weight[i])));
  const coef = inverse.map((row) => sum(row.map((v, b) => v * moment[b])));
  const fit = (row) => sum(row.map((v, a) => v * coef[a]));
  // each day's error had it been left out, without refitting
  const errors = x.map((row, i) => {
    const leverage = sum(row.map((v, a) => v * sum(inverse[a].map((u, b) => u * row[b])))) * weight[i];
    return (target[i] - fit(row)) / Math.max(1 - leverage, 0.05);
  });
  const shift = median(errors) * (errors.length / (errors.length + 28));
  return ahead.map((day) => level * Math.max(1 + fit(describe(day)) + shift, 0));
}

function runTrees(trees, x) {
  let total = trees.base;
  for (const root of trees.start) {
    let node = root;
    while (trees.feature[node] >= 0) {
      const value = x[trees.feature[node]];
      const goLeft = Number.isNaN(value) ? trees.blankLeft[node] : value <= trees.cut[node];
      node = root + (goLeft ? trees.left[node] : trees.right[node]);
    }
    total += trees.cut[node];
  }
  return total;
}

/** Amounts to prepare of one item: a row for each day ahead, a column for each quantile. */
function forecastItem(model, days, sold, open) {
  const n = days.length;
  const ahead = Array.from({ length: model.horizon }, (_, i) => days[0] + n + i);
  const pattern = (day) =>
    Math.max(
      model.patternBase + model.patternWeekday[weekday(day)] + model.patternMonth[month(day) - 1],
      0.1,
    );
  const normal = days.map(pattern);
  const over = (from, value) => {
    let total = 0;
    for (let i = Math.max(from, 0); i < n; i++) total += value(i);
    return total;
  };
  const busy = (length) => {
    const expected = over(n - length, (i) => (open[i] ? normal[i] : 0));
    return expected > 0 ? over(n - length, (i) => sold[i]) / expected : NOTHING;
  };

  const level = busy(model.levelDays);
  const openDays = over(n - model.levelDays, (i) => (open[i] ? 1 : 0));
  const scaled = (i) => (open[i] ? sold[i] / normal[i] : 0);
  const mean = over(n - model.levelDays, scaled) / Math.max(openDays, 1);
  const square = over(n - model.levelDays, (i) => scaled(i) ** 2) / Math.max(openDays, 1);
  const spread = openDays > 1 ? Math.sqrt(Math.max(square - mean ** 2, 0)) / level : NOTHING;
  const own = ownRidge(days, sold, open, ahead);

  return ahead.map((day, step) => {
    let soldThen = 0;
    let normalThen = 0;
    let seen = 0;
    let latest = NOTHING;
    for (let week = model.weeksBack; week > 0; week--) {
      const i = n + step - 7 * week;
      if (i < 0 || !open[i]) continue;
      soldThen += sold[i];
      normalThen += normal[i];
      seen += 1;
      latest = sold[i] / normal[i] / level;
    }
    // same order as ChainModel.features
    const x = [
      n,
      openDays,
      Math.log(level / model.typicalLevel),
      busy(7) / level,
      busy(28) / level,
      busy(364) / level,
      spread,
      0,
      seen > 0 ? soldThen / normalThen / level : NOTHING,
      seen,
      latest,
      own[step] / level,
      pattern(day),
      weekday(day),
      Math.sin((2 * Math.PI * month(day)) / 12),
      Math.cos((2 * Math.PI * month(day)) / 12),
      ...[0, 0, 0, 0, 0, 0, 0], // holidays, promotions and weather, which are not known here
      step,
    ].map((value) => Math.round(value * 1e9) / 1e9);
    let floor = 0;
    return model.trees.map((trees) => {
      floor = Math.max(floor, runTrees(trees, x));
      return floor * level * pattern(day);
    });
  });
}

/**
 * Amounts to prepare of every item on each of the 7 days after the last one in `sales`.
 * An item sold for fewer than 7 days gets null, and one not sold for 8 weeks gets zeros.
 */
export function forecastNextWeek(model, sales) {
  const { days, items } = sales;
  const open = days.map((_, i) => items.some((item) => item.sold[i] > 0));
  const last = days[days.length - 1];
  const plan = items.map(({ name, sold }) => {
    if (!sold.slice(-model.levelDays).some((v) => v > 0)) {
      const none = Array.from({ length: model.horizon }, () => model.quantiles.map(() => 0));
      return { name, amounts: none };
    }
    // an item new to the menu starts its history at its first sale, like a new kitchen
    const start = Math.max(sold.findIndex((v) => v > 0), sold.length - model.mostDays);
    if (sold.length - start < model.fewestDays) return { name, amounts: null };
    const [d, s, o] = [days, sold, open].map((list) => list.slice(start));
    return { name, amounts: forecastItem(model, d, s, o) };
  });
  return { days: Array.from({ length: model.horizon }, (_, i) => last + 1 + i), items: plan };
}

/** The weekdays on which nothing at all was sold in the last 4 weeks, so the kitchen is shut then. */
export function shutWeekdays({ days, items }) {
  const shut = new Set(days.slice(-7).map(weekday));
  days.forEach((day, i) => {
    if (i >= days.length - 28 && items.some(({ sold }) => sold[i] > 0)) shut.delete(weekday(day));
  });
  return shut;
}

/**
 * Forecast the last 7 days from the ones before and count how many landed in the likely range.
 * Leaves out days the kitchen was shut and items it had no recent sales of. Null if there is too
 * little before that week.
 */
export function checkLastWeek(model, { days, items }) {
  const week = model.horizon;
  const before = items.map(({ name, sold }) => ({ name, sold: sold.slice(0, -week) }));
  const recent = before.map(({ sold }) => sold.slice(-model.levelDays).some((v) => v > 0));
  if (days.length - week < model.fewestDays || !recent.includes(true)) return null;
  const plan = forecastNextWeek(model, { days: days.slice(0, -week), items: before });
  const real = items.map(({ sold }) => sold.slice(-week));
  const open = Array.from({ length: week }, (_, i) => real.some((sold) => sold[i] > 0));
  const checked = plan.items.map(({ name, amounts }, k) => {
    if (!amounts || !recent[k]) return { name, amounts: null, inside: 0, of: 0 };
    const hit = (v, i) => open[i] && v >= amounts[i][0] && v <= amounts[i][model.quantiles.length - 1];
    return { name, amounts, inside: real[k].filter(hit).length, of: open.filter(Boolean).length };
  });
  return { items: checked, open, inside: sum(checked.map((c) => c.inside)), of: sum(checked.map((c) => c.of)) };
}
