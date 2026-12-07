const assert = require("node:assert/strict");
const O = require("../dist/dispatch-optimizer.js");
const E = require("../dist/engine.js");
const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
// Analytic LP optimum and phase-I infeasibility, independently known values.
const lp = O.linearProgram([[1, 1], [1, 0], [0, 1]], [4, 2, 3], [3, 2]);
near(lp.objective, 10); near(lp.x[0], 2); near(lp.x[1], 2);
assert.throws(() => O.linearProgram([[1], [-1]], [1, -2], [1]), /INFEASIBLE/);
assert.throws(() => O.linearProgram([[-1]], [0], [1]), /UNBOUNDED/);

// Known battery optimum: two free-price hours permit 115 kWh of total stored
// energy transfer. High-price discharge is 115 * .95 = 109.25 kWh.
const data = E.dataset();
data.load.fill(100); data.pv.fill(0); data.price.fill(1); data.carbon.fill(0.5);
data.price[0] = data.price[12] = 0;
const cfg = { capacity: 100, power: 100, budget: 5 };
const plans = E.plans(data, cfg);
near(plans[0].cost, 2200 - 115 * .95);
assert.equal("legacyPlans" in E, false, "only the LP optimizer is exposed");
assert.equal("calculate" in E, false, "no obsolete weighted-rule optimizer");
for (const p of plans) assert.equal(E.verify(p).ok, true);
near(plans[0].terminal, 50);
assert.ok(plans[2].cost <= plans[2].fixedTimerCost + 1e-6);
const retained = plans[2].fixedTimerCost - 0.5 * (plans[2].fixedTimerCost - plans[0].cost);
assert.ok(plans[2].cost <= retained + 1e-6);
assert.ok(plans[2].carbon <= plans[0].carbon + 1e-6);

// Frozen history, limited power, depleted feasibility, and infeasible budgets
// must remain explicit, rather than silently returning an unconstrained result.
const prefix = plans[0].rows;
const limited = E.plans(data, { ...cfg, availableFromHour: 14, availablePower: 3 }, "normal", prefix, 14);
for (const p of limited) {
  assert.deepEqual(p.rows.slice(0, 14), prefix.slice(0, 14));
  assert.equal(E.verify(p).ok, true);
  assert.ok(p.rows.slice(14).every(r => r.charge <= 3 + 1e-6 && r.discharge <= 3 + 1e-6));
}
const impossible = E.plans(data, { ...cfg, dailyFixedTimerCost: 0 })[2];
assert.equal(impossible.budgetInfeasible, true);
assert.ok(impossible.budgetShortfall > 0);
assert.equal(E.verify(impossible).ok, true, "feasible cheapest recovery, with explicit failed budget");
const tampered = E.plans(data, cfg)[2];
tampered.costCap = 0;
assert.equal(E.verify(tampered).ok, false);
assert.throws(() => E.plans({ ...data, price: [NaN] }, cfg), /INVALID_DISPATCH_INPUT/);
console.log("Optimizer checks passed: analytic optimum, feasibility, fixed-timer cap, savings retention, prefix and power feedback.");
