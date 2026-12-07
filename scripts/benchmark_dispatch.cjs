/* Reproduce matched historical replay; no monthly or annual extrapolation. */
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { boot } = require("../tests/harness.cjs");
const E = require("../dist/engine.js");
const h = boot({ jointDefault: true });
const dates = JSON.parse(h.run("JSON.stringify(Object.keys(window.EnergyOpsJointForecastData.days).sort())"));
const days = JSON.parse(h.run("JSON.stringify(planningDays())"));
const config = { power: 250, capacity: 600, budget: 5, savingsRetention: 0.5 };
const raw = [];
function metrics(plan) {
  return { cost_cny: plan.rows.reduce((s, r) => s + r.grid * r.price, 0),
    carbon_kg: plan.rows.reduce((s, r) => s + r.grid * r.carbon, 0),
    curtail_kwh: plan.rows.reduce((s, r) => s + r.curtail, 0),
    throughput_kwh: plan.rows.reduce((s, r) => s + r.charge + r.discharge, 0) };
}
for (let i = 0; i < days.length; i++) {
  const d = days[i];
  const actual = { ...d,
    load: d.load.map((v, hour) => v * (1 + 0.045 * Math.sin(hour * 1.7))),
    pv: d.pv.map((v, hour) => v * (0.92 + 0.07 * Math.cos(hour * 1.3))) };
  const timer = E.fixedTimer(actual, config);
  if (!E.verify(timer).ok) throw new Error("Invalid timer " + dates[i]);
  raw.push({ date: dates[i], strategy: "fixed_timer", ...metrics(timer), verified: true });
  for (const method of ["legacy", "lp"]) {
    const plans = method === "legacy" ? E.legacyPlans(d, config) : E.plans(d, config);
    for (const index of [0, 2]) {
      const initial = plans[index];
      if (!E.verify(initial).ok) throw new Error("Invalid initial plan " + dates[i]);
      let feedback = null;
      let infeasibleSteps = 0;
      for (let hour = 0; hour < 24; hour++) {
        feedback = E.advanceSimulation(d, { ...config, optimizer: method }, initial, feedback);
        if (feedback.plan.budgetInfeasible) infeasibleSteps++;
        if (!E.verify(feedback.plan).ok) throw new Error("Invalid rolling plan " + dates[i] + " " + method + " " + hour);
      }
      const plan = { ...feedback.plan, rows: feedback.history.map(r => r.actual) };
      if (!E.verify(plan).ok) throw new Error("Invalid completed replay " + dates[i]);
      raw.push({ date: dates[i], strategy: method + "_" + initial.key, ...metrics(plan), budget_infeasible_steps: infeasibleSteps, verified: true });
    }
  }
}
function summarize(rows) {
  const result = {};
  for (const r of rows) {
    const a = result[r.strategy] ??= { days: 0, cost_cny: 0, carbon_kg: 0, curtail_kwh: 0, throughput_kwh: 0, cost_wins: 0, cost_ties: 0, cost_losses: 0, budget_infeasible_steps: 0 };
    a.days++;
    a.budget_infeasible_steps += r.budget_infeasible_steps || 0;
    for (const key of ["cost_cny", "carbon_kg", "curtail_kwh", "throughput_kwh"]) a[key] += r[key];
    const timer = rows.find(b => b.date === r.date && b.strategy === "fixed_timer");
    const difference = r.cost_cny - timer.cost_cny;
    a[difference < -0.01 ? "cost_wins" : difference > 0.01 ? "cost_losses" : "cost_ties"]++;
  }
  const timer = result.fixed_timer;
  for (const a of Object.values(result)) {
    a.cost_saved_cny = timer.cost_cny - a.cost_cny;
    a.cost_saved_pct = a.cost_saved_cny / timer.cost_cny * 100;
    a.carbon_saved_kg = timer.carbon_kg - a.carbon_kg;
  }
  return result;
}
const inputHash = name => crypto.createHash("sha256").update(fs.readFileSync(path.join(__dirname, "../dist", name))).digest("hex");
const report = { configuration: { ...config, pv_kwp: 6000, eta_charge: 0.95, eta_discharge: 0.95, initial_and_terminal_soc_pct: 50,
  cost_cap: "min(whole-day fixed-timer forecast minus 50% of achievable economic saving, same-state economic forecast * 1.05)",
  feedback: "Unchanged deterministic load/PV perturbations and remaining-forecast update; no future actual values supplied to optimizers",
  scope: "2023 PV / 2025 load cross-year archived replay; illustrative tariff; no extrapolation; purchase costs exclude degradation/investment",
  baseline: "00:00–07:00 charge; 17:00–22:00 discharge; 240 kWh stored-energy transfer with feasible SOC/power and terminal correction",
  data_sha256: inputHash("joint-forecast-data.js"), carbon_sha256: inputHash("carbon-factor-data.js"),
  engine_sha256: inputHash("engine.js"), optimizer_sha256: inputHash("dispatch-optimizer.js") },
  october_16_days: summarize(raw.filter(r => r.date.startsWith("2025-10"))), all_44_days: summarize(raw), daily: raw };
const destination = process.argv[2];
if (destination) fs.writeFileSync(destination, JSON.stringify(report, null, 2) + "\n", "utf8");
console.log(JSON.stringify({ october_16_days: report.october_16_days, all_44_days: report.all_44_days }, null, 2));
