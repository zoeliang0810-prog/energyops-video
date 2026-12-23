(() => {
  const el = id => document.getElementById(id);
  const bundle = window.EnergyOpsJointForecastData;
  const asset = { capacity: 320, power: 60, budget: 5 };
  const number = (v, digits) => v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const hourLabel = h => String(h).padStart(2, "0") + ":00";
  const metric = (label, value) => '<div><span>' + label + '</span><strong>' + value + '</strong></div>';
  function owner() {
    const [, , unused, kWh] = sizingCases.find(([solar, storage]) => solar === Number(el("solar").value) && storage === Number(el("storage").value));
    el("sizing-result").innerHTML = metric("Potential solar left unused", number(unused, 1) + "%") + metric("Unused solar energy", number(kWh / 1000, 2) + " MWh");
  }
  function action(row) {
    const kW = row.charge - row.discharge;
    if (Math.abs(kW) < 0.05) return "Idle";
    return (kW > 0 ? "Charge " : "Discharge ") + number(Math.abs(kW), 1) + " kW";
  }
  function operations() {
    const key = el("day").value, hour = Number(el("hour").value);
    const raw = bundle.days[key], day = Engine.dataset("sunny");
    // Match the full workbench’s default Guangdong carbon profile for forecast replays.
    const factors = window.ENERGYOPS_CARBON_FACTORS;
    day.carbon = factors.profiles.find(profile => profile.id === factors.default_id).centroid.slice();
    day.load = EnergyOpsLoadForecast.hourly(raw.load_kw);
    day.pv = EnergyOpsLoadForecast.hourly(raw.pv_kw).map(p => p * 6000 / bundle.pv_kwp);
    const plan = Engine.plans(day, asset)[Number(el("goal").value)];
    el("ops-result").innerHTML = metric(hourLabel(hour) + " battery action", action(plan.rows[hour])) + metric("Day’s grid electricity cost", "¥" + number(plan.cost, 0));
    el("bars").innerHTML = plan.rows.map((r, i) => '<i class="' + (r.discharge > r.charge ? "draw " : "") + (i === hour ? "focus" : "") + '" style="height:' + Math.abs(r.charge - r.discharge) / asset.power * 100 + '%"></i>').join("");
    el("schedule").innerHTML = plan.rows.map((r,h) => '<tr><td>' + hourLabel(h) + '</td><td>' + action(r) + '</td><td>' + number(day.price[h],2) + '</td><td>' + number(day.carbon[h]*1000,0) + '</td></tr>').join("");
  }
  function manager() {
    const [base,,capped] = Engine.plans(Engine.dataset("sunny"), { ...asset, budget: Number(el("budget").value) });
    el("budget-result").innerHTML = metric("Extra electricity cost", "¥" + number(Math.max(0,capped.cost - base.cost),2)) + metric("Grid emissions avoided", number(Math.max(0,base.carbon - capped.carbon),2) + " kg CO₂");
  }
  const roles = {owner,operations,manager};
  function show() {
    const hash = location.hash.slice(1);
    const role = Object.hasOwn(roles, hash) ? hash : "owner";
    for (const btn of document.querySelectorAll("[data-role]")) {
      const selected = btn.dataset.role === role;
      btn.setAttribute("aria-pressed", String(selected));
      el(btn.dataset.role).hidden = !selected;
    }
    roles[role]();
  }
  for (const date of Object.keys(bundle.days).sort()) el("day").add(new Option(date,date));
  el("day").value = "2025-09-25";
  for (let h=0;h<24;h++) el("hour").add(new Option(hourLabel(h),String(h)));
  el("hour").value = "10";
  document.querySelector("nav").addEventListener("click", e => {
    const button=e.target.closest("[data-role]");
    if (button) location.hash = button.dataset.role;
  });
  document.querySelector("main").addEventListener("change", e => {
    const section=e.target.closest("section");
    if (section) roles[section.id]();
  });
  window.addEventListener("hashchange",show);
  show();
})();
