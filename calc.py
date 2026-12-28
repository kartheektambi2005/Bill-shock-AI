"""Deterministic electricity demand calculations for Bill Shock AI."""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Any

DEFAULT_CONTRACT_DEMAND = 100.0
DEFAULT_POWER_FACTOR = 0.9
DEFAULT_DEMAND_RATE = 400.0
DEFAULT_MULTIPLIER = 2.0

REQUIRED_COLUMNS = ("time", "machine", "kw")
TIME_PATTERN = re.compile(r"^(\d{1,2}):(\d{2})$")
FLOAT_TOL = 1e-9


class ValidationError(ValueError):
    """Raised when CSV input or tariff settings are invalid."""


def _check_finite(name: str, value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a valid number.") from exc
    if not math.isfinite(num):
        raise ValidationError(f"{name} must be a finite number.")
    return num


def validate_settings(
    contract_demand: float = DEFAULT_CONTRACT_DEMAND,
    power_factor: float = DEFAULT_POWER_FACTOR,
    demand_rate: float = DEFAULT_DEMAND_RATE,
    multiplier: float = DEFAULT_MULTIPLIER,
) -> dict[str, float]:
    """Validate and return normalized tariff settings."""
    cd = _check_finite("Contract demand", contract_demand)
    pf = _check_finite("Power factor", power_factor)
    rate = _check_finite("Demand rate", demand_rate)
    mult = _check_finite("Multiplier", multiplier)

    if cd <= 0:
        raise ValidationError("Contract demand must be greater than 0 kVA.")
    if pf <= 0 or pf > 1:
        raise ValidationError("Power factor must be greater than 0 and at most 1.0.")
    if rate < 0:
        raise ValidationError("Demand rate cannot be negative.")
    if mult <= 0:
        raise ValidationError("Multiplier must be greater than 0.")

    return {
        "contract_demand": cd,
        "power_factor": pf,
        "demand_rate": rate,
        "multiplier": mult,
    }


def _parse_time(raw: str, row_num: int) -> tuple[int, str]:
    match = TIME_PATTERN.match(raw)
    if not match:
        raise ValidationError(
            f"Row {row_num}: invalid time '{raw}'. Expected 24-hour HH:MM format (e.g. 10:00)."
        )
    hour = int(match.group(1))
    minute = int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValidationError(
            f"Row {row_num}: time '{raw}' is out of range. Expected 00:00 to 23:59."
        )
    return hour * 60 + minute, f"{hour:02d}:{minute:02d}"


def parse_csv(csv_text: str) -> list[dict[str, Any]]:
    """Parse and validate CSV text into chronologically sorted time blocks."""
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValidationError("CSV file is empty.")

    cleaned = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValidationError("CSV file is missing a header row.")

    headers = [h.strip() if h is not None else "" for h in reader.fieldnames]
    reader.fieldnames = headers

    missing = [col for col in REQUIRED_COLUMNS if col not in headers]
    if missing:
        raise ValidationError(
            f"CSV is missing required column(s): {', '.join(missing)}. "
            "Expected columns: time,machine,kw."
        )

    blocks_by_minutes: dict[int, dict[str, Any]] = {}
    seen_pairs: set[tuple[str, str]] = set()
    row_count = 0

    for row_num, row in enumerate(reader, start=2):
        if None in row:
            raise ValidationError(
                f"Row {row_num}: unexpected extra columns. Expected columns: time,machine,kw."
            )

        raw_values = [
            (row.get(col) or "").strip() for col in REQUIRED_COLUMNS
        ]
        if all(val == "" for val in raw_values):
            continue

        raw_time, machine, raw_kw = raw_values
        if not raw_time:
            raise ValidationError(f"Row {row_num}: time is blank.")
        if not machine:
            raise ValidationError(f"Row {row_num}: machine name is blank.")
        if not raw_kw:
            raise ValidationError(f"Row {row_num}: kw is blank.")

        minutes, normalized_time = _parse_time(raw_time, row_num)
        try:
            kw = float(raw_kw)
        except ValueError as exc:
            raise ValidationError(
                f"Row {row_num}: kw '{raw_kw}' is not a valid number."
            ) from exc
        if not math.isfinite(kw):
            raise ValidationError(f"Row {row_num}: kw must be a finite number.")
        if kw < 0:
            raise ValidationError(f"Row {row_num}: kw cannot be negative ({kw}).")

        pair = (normalized_time, machine)
        if pair in seen_pairs:
            raise ValidationError(
                f"Row {row_num}: duplicate entry for machine '{machine}' at {normalized_time}."
            )
        seen_pairs.add(pair)

        if minutes not in blocks_by_minutes:
            blocks_by_minutes[minutes] = {
                "time": normalized_time,
                "machines_map": {},
            }
        blocks_by_minutes[minutes]["machines_map"][machine] = kw
        row_count += 1

    if row_count == 0:
        raise ValidationError("CSV file has headers but no data rows.")

    return [blocks_by_minutes[m] for m in sorted(blocks_by_minutes)]


def _build_recommendation(
    raw_blocks: list[dict[str, Any]],
    peak_idx: int,
    peak_kva: float,
    contract_demand: float,
    power_factor: float,
) -> tuple[dict[str, Any], list[float] | None]:
    if peak_kva <= contract_demand + FLOAT_TOL:
        return (
            {
                "status": "within_limit",
                "machine": None,
                "machine_kw": None,
                "from_time": None,
                "to_time": None,
                "run_blocks": 0,
                "peak_block_kva_before": round(peak_kva, 1),
                "peak_block_kva_after": round(peak_kva, 1),
                "shifted_run_max_kva": None,
                "new_overall_peak_kva": round(peak_kva, 1),
                "message": "Peak demand is within the contract demand limit. No move needed.",
            },
            None,
        )

    peak_block = raw_blocks[peak_idx]
    peak_time = peak_block["time"]
    peak_machines: dict[str, float] = peak_block["machines_map"]

    if peak_idx == 0:
        prev_running: set[str] = set()
    else:
        prev_running = {
            name for name, kw in raw_blocks[peak_idx - 1]["machines_map"].items() if kw > 0
        }

    newly_started = [
        (name, kw)
        for name, kw in peak_machines.items()
        if kw > 0 and name not in prev_running
    ]

    if not newly_started:
        return (
            {
                "status": "no_safe_move",
                "machine": None,
                "machine_kw": None,
                "from_time": peak_time,
                "to_time": None,
                "run_blocks": 0,
                "peak_block_kva_before": round(peak_kva, 1),
                "peak_block_kva_after": None,
                "shifted_run_max_kva": None,
                "new_overall_peak_kva": None,
                "message": (
                    f"No safe move found: no machine newly started at {peak_time}, "
                    "and already-running machines should not be stopped."
                ),
            },
            None,
        )

    # Pick the largest newly started machine by kW (tie-break alphabetically).
    newly_started.sort(key=lambda item: (-item[1], item[0]))
    target_machine, target_peak_kw = newly_started[0]

    # Collect its full contiguous run starting from peak_idx.
    run_kws: list[float] = []
    idx = peak_idx
    while idx < len(raw_blocks):
        kw = raw_blocks[idx]["machines_map"].get(target_machine, 0.0)
        if kw > 0:
            run_kws.append(kw)
            idx += 1
        else:
            break
    run_len = len(run_kws)

    base_total_kws = [sum(b["machines_map"].values()) for b in raw_blocks]

    # Check whether removing the machine brings the peak block at or below the limit.
    freed_peak_kva = (base_total_kws[peak_idx] - target_peak_kw) / power_factor
    if freed_peak_kva > contract_demand + FLOAT_TOL:
        return (
            {
                "status": "no_safe_move",
                "machine": target_machine,
                "machine_kw": round(target_peak_kw, 1),
                "from_time": peak_time,
                "to_time": None,
                "run_blocks": run_len,
                "peak_block_kva_before": round(peak_kva, 1),
                "peak_block_kva_after": round(freed_peak_kva, 1),
                "shifted_run_max_kva": None,
                "new_overall_peak_kva": None,
                "message": (
                    f"No safe move found: delaying {target_machine} ({target_peak_kw:g} kW) "
                    f"still leaves {peak_time} at {freed_peak_kva:.1f} kVA, above the "
                    f"{contract_demand:g} kVA limit."
                ),
            },
            None,
        )

    # Search for the earliest later start where every block of the shifted run fits <= limit.
    for start_idx in range(peak_idx + 1, len(raw_blocks) - run_len + 1):
        sim_kws = list(base_total_kws)
        for offset, kw in enumerate(run_kws):
            sim_kws[peak_idx + offset] -= kw
        for offset, kw in enumerate(run_kws):
            sim_kws[start_idx + offset] += kw

        sim_peak_kva = sim_kws[peak_idx] / power_factor
        shifted_kvas = [
            sim_kws[start_idx + offset] / power_factor for offset in range(run_len)
        ]

        if sim_peak_kva <= contract_demand + FLOAT_TOL and all(
            kva <= contract_demand + FLOAT_TOL for kva in shifted_kvas
        ):
            to_time = raw_blocks[start_idx]["time"]
            max_shifted_kva = max(shifted_kvas)
            after_kvas = [round(kw / power_factor, 1) for kw in sim_kws]
            new_overall_peak = round(max(kw / power_factor for kw in sim_kws), 1)
            return (
                {
                    "status": "move_found",
                    "machine": target_machine,
                    "machine_kw": round(target_peak_kw, 1),
                    "from_time": peak_time,
                    "to_time": to_time,
                    "run_blocks": run_len,
                    "peak_block_kva_before": round(peak_kva, 1),
                    "peak_block_kva_after": round(sim_peak_kva, 1),
                    "shifted_run_max_kva": round(max_shifted_kva, 1),
                    "new_overall_peak_kva": new_overall_peak,
                    "message": (
                        f"Delay {target_machine} ({target_peak_kw:g} kW) from {peak_time} "
                        f"to {to_time}. This brings {peak_time} from {peak_kva:.1f} kVA "
                        f"down to {sim_peak_kva:.1f} kVA and keeps every block of its "
                        f"{run_len}-block run at or below {contract_demand:g} kVA "
                        f"(max {max_shifted_kva:.1f} kVA)."
                    ),
                },
                after_kvas,
            )

    return (
        {
            "status": "no_safe_move",
            "machine": target_machine,
            "machine_kw": round(target_peak_kw, 1),
            "from_time": peak_time,
            "to_time": None,
            "run_blocks": run_len,
            "peak_block_kva_before": round(peak_kva, 1),
            "peak_block_kva_after": round(freed_peak_kva, 1),
            "shifted_run_max_kva": None,
            "new_overall_peak_kva": None,
            "message": (
                f"No safe move found: no later time fits {target_machine}'s full "
                f"{run_len}-block run at or below {contract_demand:g} kVA."
            ),
        },
        None,
    )


def analyze_csv(
    csv_text: str,
    contract_demand: float = DEFAULT_CONTRACT_DEMAND,
    power_factor: float = DEFAULT_POWER_FACTOR,
    demand_rate: float = DEFAULT_DEMAND_RATE,
    multiplier: float = DEFAULT_MULTIPLIER,
) -> dict[str, Any]:
    """Analyze machine load CSV and return deterministic demand metrics and recommendation."""
    settings = validate_settings(
        contract_demand=contract_demand,
        power_factor=power_factor,
        demand_rate=demand_rate,
        multiplier=multiplier,
    )
    cd = settings["contract_demand"]
    pf = settings["power_factor"]
    rate = settings["demand_rate"]
    mult = settings["multiplier"]

    raw_blocks = parse_csv(csv_text)

    blocks_out: list[dict[str, Any]] = []
    peak_idx = 0
    peak_kva = -1.0
    peak_total_kw = 0.0

    for idx, block in enumerate(raw_blocks):
        machines_map: dict[str, float] = block["machines_map"]
        total_kw = sum(machines_map.values())
        kva = total_kw / pf
        over_limit = kva > cd + FLOAT_TOL

        if kva > peak_kva + FLOAT_TOL:
            peak_kva = kva
            peak_total_kw = total_kw
            peak_idx = idx

        machines_list = [
            {"machine": name, "kw": round(kw, 2)}
            for name, kw in sorted(
                machines_map.items(), key=lambda item: (-item[1], item[0])
            )
            if kw > 0
        ]

        blocks_out.append(
            {
                "time": block["time"],
                "total_kw": round(total_kw, 1),
                "kva": round(kva, 1),
                "over_limit": over_limit,
                "machines": machines_list,
            }
        )

    excess_kva = max(0.0, peak_kva - cd)
    if excess_kva <= FLOAT_TOL:
        excess_kva = 0.0
    extra_charge = round(excess_kva * rate * mult)

    if peak_idx == 0:
        prev_running: set[str] = set()
    else:
        prev_running = {
            name for name, kw in raw_blocks[peak_idx - 1]["machines_map"].items() if kw > 0
        }

    newly_started_names = [
        name
        for name, kw in sorted(
            raw_blocks[peak_idx]["machines_map"].items(),
            key=lambda item: (-item[1], item[0]),
        )
        if kw > 0 and name not in prev_running
    ]

    recommendation, after_kvas = _build_recommendation(
        raw_blocks=raw_blocks,
        peak_idx=peak_idx,
        peak_kva=peak_kva,
        contract_demand=cd,
        power_factor=pf,
    )

    for idx, block_out in enumerate(blocks_out):
        block_out["after_kva"] = after_kvas[idx] if after_kvas is not None else None

    return {
        "settings": settings,
        "blocks": blocks_out,
        "peak": {
            "time": blocks_out[peak_idx]["time"],
            "total_kw": round(peak_total_kw, 1),
            "kva": round(peak_kva, 1),
            "excess_kva": round(excess_kva, 1),
            "extra_charge": extra_charge,
            "over_limit": excess_kva > 0,
            "machines": blocks_out[peak_idx]["machines"],
            "newly_started": newly_started_names,
        },
        "recommendation": recommendation,
    }
