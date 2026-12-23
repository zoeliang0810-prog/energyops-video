"""Shared NASA POWER fetch and transparent weather-to-PV conversion."""

from __future__ import annotations

import json
import statistics
import urllib.parse
import urllib.request
from datetime import UTC, datetime

NASA_POWER_ENDPOINT = "https://power.larc.nasa.gov/api/temporal/hourly/point"
PV_MODEL_VERSION = "pv-model-v1"
SYSTEM_LOSS_FRACTION = 0.14
NOCT_C = 45.0
TEMPERATURE_COEFFICIENT_PER_C = -0.004
POWER_LIMIT_PER_KWP_KW = 1.0


def fetch_power_json(
    *,
    latitude: float,
    longitude: float,
    start: str,
    end: str,
    timeout_seconds: int = 300,
) -> tuple[str, bytes, dict]:
    query = urllib.parse.urlencode(
        {
            "parameters": "ALLSKY_SFC_SW_DWN,T2M,WS10M",
            "community": "RE",
            "longitude": longitude,
            "latitude": latitude,
            "start": start,
            "end": end,
            "format": "JSON",
            "time-standard": "UTC",
        }
    )
    url = f"{NASA_POWER_ENDPOINT}?{query}"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "EnergyOps-campus-weather-fixture/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read()
    except Exception as error:
        raise RuntimeError(
            f"NASA POWER hourly request failed for {start}-{end}: {type(error).__name__}: {error}"
        ) from error
    return url, raw, json.loads(raw)


def pv_power_per_kwp(
    ghi_w_m2: float,
    air_temperature_c: float,
    *,
    system_loss_fraction: float = SYSTEM_LOSS_FRACTION,
    noct_c: float = NOCT_C,
    temperature_coefficient_per_c: float = TEMPERATURE_COEFFICIENT_PER_C,
) -> tuple[float, float]:
    """Transparent PVWatts-style proxy using horizontal irradiance.

    Tilt, azimuth, shading, module and inverter details are unavailable, so the
    output is a planning profile rather than measured or bankable production.
    """
    if ghi_w_m2 <= 0:
        return 0.0, air_temperature_c
    cell_temperature_c = air_temperature_c + (noct_c - 20.0) / 800.0 * ghi_w_m2
    temperature_factor = max(
        0.0, 1.0 + temperature_coefficient_per_c * (cell_temperature_c - 25.0)
    )
    dc_per_kwp = ghi_w_m2 / 1000.0 * temperature_factor
    ac_per_kwp = min(POWER_LIMIT_PER_KWP_KW, dc_per_kwp * (1.0 - system_loss_fraction))
    return ac_per_kwp, cell_temperature_c


def parse_hourly_records(payload: dict) -> list[dict[str, float | datetime]]:
    parameters = payload["properties"]["parameter"]
    irradiance = parameters["ALLSKY_SFC_SW_DWN"]
    temperature = parameters["T2M"]
    wind = parameters["WS10M"]
    rows: list[dict[str, float | datetime]] = []
    for key, ghi_value in irradiance.items():
        timestamp_utc = datetime.strptime(key, "%Y%m%d%H").replace(tzinfo=UTC)
        values = (float(ghi_value), float(temperature[key]), float(wind[key]))
        if any(value <= -900 for value in values):
            raise ValueError(f"NASA POWER fill value encountered at {key}")
        per_kwp, cell_temperature = pv_power_per_kwp(values[0], values[1])
        rows.append(
            {
                "timestamp_utc": timestamp_utc,
                "ghi_w_m2": values[0],
                "air_temperature_c": values[1],
                "wind_speed_10m_m_s": values[2],
                "estimated_cell_temperature_c": cell_temperature,
                "pv_power_per_kwp_kw": per_kwp,
            }
        )
    return rows


def capacity_from_specific_yields(
    annual_pv_energy_target_kwh: float,
    specific_yields_kwh_per_kwp: list[float],
) -> dict[str, float | dict[str, float]]:
    if annual_pv_energy_target_kwh <= 0:
        raise ValueError("annual_pv_energy_target_kwh must be positive")
    if not specific_yields_kwh_per_kwp:
        raise ValueError("specific yields are required")
    median_yield = float(statistics.median(specific_yields_kwh_per_kwp))
    min_yield = min(specific_yields_kwh_per_kwp)
    max_yield = max(specific_yields_kwh_per_kwp)
    derived = annual_pv_energy_target_kwh / median_yield
    calibrated = derived * median_yield
    error_ratio = abs(calibrated - annual_pv_energy_target_kwh) / annual_pv_energy_target_kwh
    return {
        "min_specific_yield_kwh_per_kwp": float(min_yield),
        "median_specific_yield_kwh_per_kwp": median_yield,
        "max_specific_yield_kwh_per_kwp": float(max_yield),
        "derived_capacity_kwp": derived,
        "derived_capacity_range_kwp": {
            "from_max_yield": annual_pv_energy_target_kwh / max_yield,
            "from_median_yield": derived,
            "from_min_yield": annual_pv_energy_target_kwh / min_yield,
        },
        "calibrated_annual_energy_kwh": calibrated,
        "calibration_error_ratio": error_ratio,
    }


def pv_model_metadata() -> dict[str, float | str]:
    return {
        "irradiance_basis": "ALLSKY_SFC_SW_DWN horizontal irradiance proxy",
        "system_loss_fraction": SYSTEM_LOSS_FRACTION,
        "noct_c": NOCT_C,
        "temperature_coefficient_per_c": TEMPERATURE_COEFFICIENT_PER_C,
        "power_limit_per_kwp_kw": POWER_LIMIT_PER_KWP_KW,
        "model_version": PV_MODEL_VERSION,
    }
