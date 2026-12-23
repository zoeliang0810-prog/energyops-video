/* Continuous hourly storage LP. No forecast or future observation is created here. */
(function (root) {
  "use strict";
  const EPS = 1e-9, ETA = 0.95;

  // Two-phase primal simplex: maximize c*x subject to A*x <= b and x >= 0.
  // Bland's variable-index tie breaks make degenerate storage problems repeatable.
  function linearProgram(A, b, c) {
    const m = b.length, n = c.length;
    const D = Array.from({ length: m + 2 }, () => new Float64Array(n + 2));
    const B = Array.from({ length: m }, (_, i) => n + i);
    const N = Array.from({ length: n + 1 }, (_, i) => i);
    for (let i = 0; i < m; i++) {
      D[i].set(A[i]); D[i][n] = -1; D[i][n + 1] = b[i];
    }
    for (let j = 0; j < n; j++) D[m][j] = -c[j];
    N[n] = -1; D[m + 1][n] = 1;
    let iterations = 0;
    function pivot(r, s) {
      const inv = 1 / D[r][s];
      for (let i = 0; i < m + 2; i++) if (i !== r) {
        const factor = D[i][s] * inv;
        for (let j = 0; j < n + 2; j++) if (j !== s) D[i][j] -= D[r][j] * factor;
      }
      for (let j = 0; j < n + 2; j++) if (j !== s) D[r][j] *= inv;
      for (let i = 0; i < m + 2; i++) if (i !== r) D[i][s] *= -inv;
      D[r][s] = inv;
      [B[r], N[s]] = [N[s], B[r]];
    }
    function simplex(phase) {
      const row = phase === 1 ? m + 1 : m;
      while (++iterations <= 10000) {
        let s = -1;
        for (let j = 0; j <= n; j++) {
          if (phase === 2 && N[j] === -1) continue;
          if (s < 0 || D[row][j] < D[row][s] - EPS ||
              (Math.abs(D[row][j] - D[row][s]) <= EPS && N[j] < N[s])) s = j;
        }
        if (D[row][s] >= -EPS) return true;
        let r = -1;
        for (let i = 0; i < m; i++) if (D[i][s] > EPS) {
          const ratio = D[i][n + 1] / D[i][s];
          const best = r < 0 ? Infinity : D[r][n + 1] / D[r][s];
          if (ratio < best - EPS || (Math.abs(ratio - best) <= EPS && B[i] < B[r])) r = i;
        }
        if (r < 0) return false;
        pivot(r, s);
      }
      throw new Error("DISPATCH_LP_ITERATION_LIMIT");
    }
    let r = 0;
    for (let i = 1; i < m; i++) if (D[i][n + 1] < D[r][n + 1]) r = i;
    if (D[r][n + 1] < -EPS) {
      pivot(r, n);
      if (!simplex(1) || Math.abs(D[m + 1][n + 1]) > 1e-7) throw new Error("DISPATCH_LP_INFEASIBLE");
      r = B.indexOf(-1);
      if (r >= 0) {
        let s = 0;
        for (let j = 1; j <= n; j++) if (Math.abs(D[r][j]) > Math.abs(D[r][s])) s = j;
        if (Math.abs(D[r][s]) > EPS) pivot(r, s);
      }
    }
    if (!simplex(2)) throw new Error("DISPATCH_LP_UNBOUNDED");
    const x = new Float64Array(n);
    for (let i = 0; i < m; i++) if (B[i] < n) x[B[i]] = D[i][n + 1];
    let residual = 0;
    for (let i = 0; i < m; i++) residual = Math.max(residual, A[i].reduce((v, a, j) => v + a * x[j], 0) - b[i]);
    if (residual > 1e-6 || x.some(v => v < -1e-6 || !Number.isFinite(v))) throw new Error("DISPATCH_LP_RESIDUAL");
    return { x, objective: D[m][n + 1], iterations, residual };
  }

  function context(data, config, state, prefix, frozenHours) {
    const capacity = Number(config.capacity), power = Number(config.power);
    if (!(capacity > 0 && power >= 0) || !Number.isFinite(capacity + power)) throw new Error("INVALID_DISPATCH_ASSETS");
    for (const key of ["load", "pv", "price", "carbon"]) {
      if (data[key]?.length !== 24 || data[key].some(v => !Number.isFinite(v) || v < 0)) throw new Error("INVALID_DISPATCH_INPUT_" + key);
    }
    const history = prefix ? prefix.slice(0, frozenHours).map(r => ({ ...r })) : [];
    const initial = capacity * 0.5, start = history.at(-1)?.energy ?? initial;
    const limits = data.load.map((_, h) => {
      let p = h >= 14 && state === "failed" ? 0 : h >= 14 && state === "partial" ? power * 0.35 : power;
      if (h >= (config.availableFromHour ?? 24)) p = Math.min(p, config.availablePower);
      return p;
    });
    if (limits.some(p => !Number.isFinite(p) || p < 0)) throw new Error("INVALID_AVAILABLE_POWER");
    const dischargeLimits = limits.map((p, h) => Math.min(p, Math.max(0, data.load[h] - data.pv[h])));
    const begin = history.length;
    const reachableMin = start - dischargeLimits.slice(begin).reduce((s, p) => s + p / ETA, 0);
    const reachableMax = start + limits.slice(begin).reduce((s, p) => s + p * ETA, 0);
    const target = Math.max(capacity * 0.15, Math.min(capacity * 0.9, Math.max(reachableMin, Math.min(initial, reachableMax))));
    return { data, config, state, capacity, power, initial, start, begin, history, limits, dischargeLimits, target };
  }
  function row(ctx, h, energy, charge, discharge, reason) {
    const { data, capacity, limits } = ctx;
    const next = energy + charge * ETA - discharge / ETA;
    const net = data.load[h] - data.pv[h] + charge - discharge;
    return { h, load: data.load[h], pv: data.pv[h], price: data.price[h], carbon: data.carbon[h],
      charge, discharge, grid: Math.max(0, net), curtail: Math.max(0, -net),
      powerLimit: limits[h], startSoc: energy / capacity * 100, energy: next, soc: next / capacity * 100, reason };
  }
  function packagePlan(ctx, rows, metadata = {}) {
    const sum = f => rows.reduce((s, r) => s + f(r), 0);
    return { rows, cost: sum(r => r.grid * r.price), carbon: sum(r => r.grid * r.carbon),
      grid: sum(r => r.grid), curtail: sum(r => r.curtail), throughput: sum(r => r.charge + r.discharge),
      capacity: ctx.capacity, power: ctx.power, initial: ctx.initial, terminal: rows.at(-1).energy,
      terminalTarget: ctx.target, terminalRelaxed: Math.abs(ctx.target - ctx.initial) > 1e-6,
      state: ctx.state, availableFromHour: ctx.config.availableFromHour, availablePower: ctx.config.availablePower,
      ...metadata };
  }
  function timer(ctx) {
    const rows = ctx.history.slice(); let energy = ctx.start;
    const transfer = Math.min(ctx.capacity * 0.4, ctx.power * 7 * ETA, ctx.power * 5 / ETA);
    for (let h = ctx.begin; h < 24; h++) {
      let charge = h < 7 ? Math.min(ctx.limits[h], transfer / (7 * ETA)) : 0;
      let discharge = h >= 17 && h < 22 ? Math.min(ctx.dischargeLimits[h], transfer * ETA / 5) : 0;
      const futureCharge = ctx.limits.slice(h + 1).reduce((s, p) => s + p * ETA, 0);
      const futureDischarge = ctx.dischargeLimits.slice(h + 1).reduce((s, p) => s + p / ETA, 0);
      const lower = Math.max(ctx.capacity * 0.15, energy - ctx.dischargeLimits[h] / ETA, ctx.target - futureCharge);
      const upper = Math.min(ctx.capacity * 0.9, energy + ctx.limits[h] * ETA, ctx.target + futureDischarge);
      const next = Math.max(lower, Math.min(upper, energy + charge * ETA - discharge / ETA));
      charge = Math.max(0, next - energy) / ETA;
      discharge = Math.max(0, energy - next) * ETA;
      const r = row(ctx, h, energy, charge, discharge, "fixed_timer"); rows.push(r); energy = r.energy;
    }
    return packagePlan(ctx, rows, { solver: "fixed-timer", key: "timer", name: "固定充放电" });
  }
  function solve(ctx, objective, cap = null) {
    const count = 24 - ctx.begin;
    if (!count) return packagePlan(ctx, ctx.history, { solver: "hourly-lp-v1" });
    const vars = count * 3, A = [], b = [], c = new Float64Array(vars);
    const add = (terms, rhs) => { const a = new Float64Array(vars); for (const [j, v] of terms) a[j] = v; A.push(a); b.push(rhs); };
    const cumulative = [];
    for (let i = 0; i < count; i++) {
      const h = ctx.begin + i;
      add([[i, 1]], ctx.limits[h]);
      add([[count + i, 1]], ctx.dischargeLimits[h]);
      cumulative.push([i, ETA], [count + i, -1 / ETA]);
      add(cumulative, ctx.capacity * 0.9 - ctx.start);
      add(cumulative.map(([j, v]) => [j, -v]), ctx.start - ctx.capacity * 0.15);
      add([[i, 1], [count + i, -1], [2 * count + i, -1]], ctx.data.pv[h] - ctx.data.load[h]);
      c[2 * count + i] = -(objective === "cost" ? ctx.data.price[h] : ctx.data.carbon[h]);
    }
    add(cumulative, ctx.target - ctx.start);
    add(cumulative.map(([j, v]) => [j, -v]), ctx.start - ctx.target);
    if (cap !== null) {
      const pastCost = ctx.history.reduce((s, r) => s + r.grid * r.price, 0);
      add(Array.from({ length: count }, (_, i) => [2 * count + i, ctx.data.price[ctx.begin + i]]), cap - pastCost);
    }
    const result = linearProgram(A, b, c), rows = ctx.history.slice(); let energy = ctx.start;
    for (let i = 0; i < count; i++) {
      const h = ctx.begin + i;
      let charge = Math.max(0, result.x[i]), discharge = Math.max(0, result.x[count + i]);
      // Remove simultaneous operation while preserving stored energy. With nonnegative
      // prices/factors and PV curtailment allowed this cannot worsen either objective.
      const overlap = Math.min(charge, discharge / (ETA * ETA));
      charge -= overlap; discharge -= overlap * ETA * ETA;
      if (charge < 1e-8) charge = 0;
      if (discharge < 1e-8) discharge = 0;
      const reason = ctx.limits[h] === 0 ? "unavailable" : charge > 0 ? "optimized_charge" : discharge > 0 ? "optimized_discharge" : "hold";
      const r = row(ctx, h, energy, charge, discharge, reason); rows.push(r); energy = r.energy;
    }
    return packagePlan(ctx, rows, { solver: "hourly-lp-v1", iterations: result.iterations, residual: result.residual });
  }
  function plans(data, config, state = "normal", prefix = null, frozenHours = 14) {
    const ctx = context(data, config, state, prefix, frozenHours), baseline = timer(ctx);
    const budget = Number(config.budget ?? 5);
    if (!Number.isFinite(budget) || budget < 0 || budget > 30) throw new Error("INVALID_COST_BUDGET");
    const economic = solve(ctx, "cost"), green = solve(ctx, "carbon");
    const referenceCost = config.dailyFixedTimerCost ?? baseline.cost;
    // Preserve half of the forecast economic saving by default, leaving the
    // remainder available for carbon reduction. This is a policy, not a fitted
    // degradation cost or a guarantee against unbounded forecast errors.
    const savingsRetention = Number(config.savingsRetention ?? 0.5);
    if (!(savingsRetention >= 0 && savingsRetention <= 1)) throw new Error("INVALID_SAVINGS_RETENTION");
    const savingsCap = referenceCost - savingsRetention * Math.max(0, referenceCost - economic.cost);
    const cap = Math.min(savingsCap, economic.cost * (1 + budget / 100));
    // An unexpected observation can make an earlier forecast budget unattainable.
    // Return the cheapest feasible recovery and expose the shortfall explicitly.
    const budgetInfeasible = economic.cost > cap + 1e-6;
    const balanced = budgetInfeasible ? { ...economic } : solve(ctx, "carbon", cap);
    if (!budgetInfeasible && balanced.cost > cap + 1e-6) throw new Error("DISPATCH_COST_CAP_VIOLATION");
    return [economic, green, balanced].map((p, i) => ({ ...p,
      key: ["economic", "green", "balanced"][i], name: ["经济优先", "低碳优先", "成本约束低碳"][i],
      fixedTimerCost: referenceCost, costCap: i === 2 && !budgetInfeasible ? cap : null,
      requestedCostCap: i === 2 ? cap : null, budgetInfeasible: i === 2 && budgetInfeasible,
      budgetShortfall: i === 2 ? Math.max(0, economic.cost - cap) : 0,
      savingsRetention, costCapReference: "min(fixed_timer_minus_retained_savings,economic_budget)" }));
  }
  const api = { plans, linearProgram, fixedTimer: (data, config, state = "normal", prefix = null, frozenHours = 14) => timer(context(data, config, state, prefix, frozenHours)) };
  root.DispatchOptimizer = api;
  if (typeof module !== "undefined") module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
