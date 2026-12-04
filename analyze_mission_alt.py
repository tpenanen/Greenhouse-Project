"""analyze_mission.py - per-sol analysis of Martian greenhouse missions.

Run from the sandbox folder:

    python analyze_mission.py              # fly the missions, then analyze
    python analyze_mission.py --skip-run   # reuse saved mission_log_<seed>.csv

Outputs: mission_log_<seed>.csv, per_sol_metrics.csv, and four PNG plots.

Log columns used (from mission_log_<seed>.csv):
    time_s, interval_start_s, interval_end_s, sol, t_in_c, co2_ppm,
    co2_k30_reading, co2_scd41_reading, heater_pct, electrical_w,
    dust_storm_active, co2_freeze_active, scd41_drift_active
"""

import math
import os
import sys

import matplotlib

matplotlib.use("Agg")  # save figures without opening windows
import matplotlib.pyplot as plt
import pandas as pd

try:
    from martian_greenhouse_sim.constants import SOL_SECONDS
except ImportError:  # lets --skip-run work outside the sandbox folder
    SOL_SECONDS = 88775

# ---------------------------------------------------------------- CONFIG
SEEDS = (42, 7, 1234)
DAYS = 30
PLOT_SEED = 42  # mission used for the single-mission plots

DAY_SETPOINT_C = 23.0
NIGHT_SETPOINT_C = 18.0
TEMP_BAND_C = 2.0
CO2_LOW_PPM = 800
CO2_HIGH_PPM = 1000
JOULES_PER_KWH = 3_600_000

# ASSUMED attribute names on the object returned by run_simulation().
# Check with print(dir(result)) and fix any that come back as nan.
HEADLINE_ATTRS = {
    "mean_temp_error_c": "mean_temp_error",
    "pct_co2_in_band": "co2_in_band_pct",
    "sols_survived": "sols_survived",
    "launch_mass_kg": "launch_mass_kg",
}

METRIC_COLUMNS = [
    "seed", "sol", "mean_temp_error_c", "pct_temp_in_band", "pct_co2_in_band",
    "energy_kwh", "storm", "k30_frozen_min", "scd41_drift_min",
]


# ------------------------------------------------------------- FUNCTIONS
def setpoint_c(time_s):
    """Return the temperature setpoint (deg C) at a mission time.

    Uses the simulator's day rule: it is day when
    sin(2*pi*t/SOL_SECONDS - pi/2) > 0. Day is 23 C and night is 18 C.

    Args:
        time_s: Time since mission start, in seconds.

    Returns:
        23.0 during the day, 18.0 at night.
    """
    is_day = math.sin(2 * math.pi * time_s / SOL_SECONDS - math.pi / 2) > 0
    return DAY_SETPOINT_C if is_day else NIGHT_SETPOINT_C


def find_windows(flags, times):
    """Return (start, end) times for every run of True values.

    A run's end is the time of its last True row. A run still active at the
    final row is closed at the final time.

    Args:
        flags: Sequence of booleans, one per log row.
        times: Sequence of times in seconds, same length as flags.

    Returns:
        List of (start_time, end_time) tuples in time order.
    """
    windows = []
    start = None
    for flag, time_s in zip(flags, times):
        if flag and start is None:
            start = time_s  # a window opens
        elif not flag and start is not None:
            windows.append((start, previous))  # a window closes
            start = None
        previous = time_s
    if start is not None:  # still open at the last row
        windows.append((start, previous))
    return windows


def interval_seconds(rows):
    """Return each row's interval length in seconds (end minus start)."""
    return rows["interval_end_s"] - rows["interval_start_s"]


def summarize_sol(rows):
    """Compute the per-sol metrics for one complete sol of one mission.

    Args:
        rows: DataFrame slice holding every log row of the sol.

    Returns:
        Dict with mean_temp_error_c, pct_temp_in_band, pct_co2_in_band,
        energy_kwh, storm, k30_frozen_min, and scd41_drift_min.
    """
    dt = interval_seconds(rows)
    setpoints = rows["time_s"].apply(setpoint_c)
    temp_error = (rows["t_in_c"] - setpoints).abs()
    co2_ok = rows["co2_ppm"].between(CO2_LOW_PPM, CO2_HIGH_PPM)
    return {
        "mean_temp_error_c": temp_error.mean(),
        "pct_temp_in_band": 100 * (temp_error <= TEMP_BAND_C).mean(),
        "pct_co2_in_band": 100 * co2_ok.mean(),
        "energy_kwh": (rows["electrical_w"] * dt).sum() / JOULES_PER_KWH,
        "storm": bool(rows["dust_storm_active"].any()),
        "k30_frozen_min": (rows["co2_freeze_active"] * dt).sum() / 60,
        "scd41_drift_min": (rows["scd41_drift_active"] * dt).sum() / 60,
    }


def is_complete(rows):
    """Return True if a sol's rows cover (nearly) a full sol of time."""
    return interval_seconds(rows).sum() >= 0.99 * SOL_SECONDS


# --------------------------------------------------------------- MISSIONS
def run_missions():
    """Fly every seed with the Milestone 4 faults and save each log.

    Returns:
        Dict mapping seed to the run_simulation result object.
    """
    from martian_greenhouse_sim.constants import M4_SENSOR_FAULTS
    from martian_greenhouse_sim.simulation import (
        load_student_controller,
        load_student_hardware,
        run_simulation,
    )

    controller = load_student_controller(search_dirs=["."])
    hardware = load_student_hardware(search_dirs=["."])
    results = {}
    for seed in SEEDS:
        result = run_simulation(
            days=DAYS, seed=seed, controller_cls=controller,
            hardware=hardware, log_records=True,
            sensor_overrides=M4_SENSOR_FAULTS,
        )
        with open(f"mission_log_{seed}.csv", "w") as log_file:
            log_file.write(result.to_csv())
        results[seed] = result
    return results


def load_logs():
    """Load saved mission logs into a dict of DataFrames keyed by seed.

    Seeds whose log file is missing are skipped with a warning.
    """
    logs = {}
    for seed in SEEDS:
        path = f"mission_log_{seed}.csv"
        if os.path.exists(path):
            logs[seed] = pd.read_csv(path)
        else:
            print(f"Warning: {path} not found, skipping seed {seed}")
    return logs


def build_metrics(logs):
    """Compute per-sol metrics for every mission and save the CSV.

    Args:
        logs: Dict mapping seed to its mission-log DataFrame.

    Returns:
        DataFrame with one row per complete sol of each mission.
    """
    records = []
    for seed, log in logs.items():
        sol_number = log["sol"].astype(int)  # whole sol each row belongs to
        for sol in sorted(sol_number.unique()):
            rows = log[sol_number == sol]
            if not is_complete(rows):
                continue  # skip a trailing partial sol
            record = {"seed": seed, "sol": int(sol)}
            record.update(summarize_sol(rows))
            records.append(record)
    metrics = pd.DataFrame(records, columns=METRIC_COLUMNS)
    metrics.to_csv("per_sol_metrics.csv", index=False)
    return metrics


# ------------------------------------------------------------------ PLOTS
def shade_windows(ax, log, flag_col, color, label):
    """Shade every True run of flag_col on ax (x axis in sols)."""
    windows = find_windows(log[flag_col], log["time_s"])
    for i, (start, end) in enumerate(windows):
        ax.axvspan(start / SOL_SECONDS, end / SOL_SECONDS, color=color,
                   alpha=0.2, label=label if i == 0 else None)


def plot_temperature(log, seed):
    """Plot indoor temperature, setpoints, +/-2 C band, and storm window."""
    setpoints = log["time_s"].apply(setpoint_c)
    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.fill_between(log["sol"], setpoints - TEMP_BAND_C,
                    setpoints + TEMP_BAND_C, color="tab:green", alpha=0.2,
                    label="±2 °C band")
    ax.plot(log["sol"], log["t_in_c"], lw=0.6, label="Indoor temperature")
    ax.plot(log["sol"], setpoints, "k--", lw=0.8,
            label="Setpoint (23 °C day / 18 °C night)")
    shade_windows(ax, log, "dust_storm_active", "tab:brown", "Dust storm")
    ax.set(title=f"Temperature Tracking (Seed {seed})",
           xlabel="Time (sol)", ylabel="Temperature (°C)")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig("plot_temperature.png", dpi=150)
    plt.close(fig)


def plot_co2(log, seed):
    """Plot actual CO2 and both sensor readings with fault windows."""
    fig, ax = plt.subplots(figsize=(11, 4.5))
    ax.plot(log["sol"], log["co2_k30_reading"], lw=0.6, alpha=0.7,
            label="K30 reading")
    ax.plot(log["sol"], log["co2_scd41_reading"], lw=0.6, alpha=0.7,
            label="SCD41 reading")
    ax.plot(log["sol"], log["co2_ppm"], "k", lw=0.9, label="Actual CO2")
    shade_windows(ax, log, "co2_freeze_active", "tab:blue", "K30 freeze")
    shade_windows(ax, log, "scd41_drift_active", "tab:orange", "SCD41 drift")
    ax.set(title=f"CO2 Sensors vs Actual CO2 (Seed {seed})",
           xlabel="Time (sol)", ylabel="CO2 concentration (ppm)")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig("plot_co2.png", dpi=150)
    plt.close(fig)


def plot_effort(log, seed):
    """Plot the heater command over the mission."""
    fig, ax = plt.subplots(figsize=(11, 4))
    ax.plot(log["sol"], log["heater_pct"], lw=0.6, label="Heater command")
    shade_windows(ax, log, "dust_storm_active", "tab:brown", "Dust storm")
    ax.set(title=f"Heater Effort (Seed {seed})",
           xlabel="Time (sol)", ylabel="Heater command (%)")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig("plot_effort.png", dpi=150)
    plt.close(fig)


def plot_comparison(metrics, column="pct_temp_in_band",
                    ylabel="Time within ±2 °C of setpoint (%)"):
    """Plot one per-sol metric against sol, one line per mission."""
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for seed, group in metrics.groupby("seed"):
        ax.plot(group["sol"], group[column], marker="o", ms=3,
                label=f"Seed {seed}")
    ax.set(title="Per-Sol Temperature Performance by Mission",
           xlabel="Sol", ylabel=ylabel)
    ax.legend()
    fig.tight_layout()
    fig.savefig("plot_comparison.png", dpi=150)
    plt.close(fig)


# -------------------------------------------------------------- SCOREBOARD
def headline_from_result(result, seed, metrics):
    """Get headline numbers from result, with log-derived fallbacks.

    Args:
        result: run_simulation result, or None when logs were reloaded.
        seed: Mission seed.
        metrics: Per-sol metrics DataFrame (log-derived).

    Returns:
        Dict with keys from HEADLINE_ATTRS plus two log-derived values.
    """
    out = {}
    for label, attr in HEADLINE_ATTRS.items():
        out[label] = getattr(result, attr, float("nan")) if result else float("nan")
    mine = metrics[metrics["seed"] == seed]
    out["log_mean_temp_error_c"] = mine["mean_temp_error_c"].mean()
    out["log_pct_co2_in_band"] = mine["pct_co2_in_band"].mean()
    return out


def print_scoreboard(results, metrics):
    """Print one line per mission and a worst-case line across missions."""
    rows = []
    print("\nSCOREBOARD (result = simulator headline, log = from mission logs)")
    for seed in sorted(metrics["seed"].unique()):
        res = results.get(seed) if results else None
        h = headline_from_result(res, seed, metrics)
        rows.append(h)
        print(f"seed {seed:>5} | result: temp err {h['mean_temp_error_c']:.2f} C, "
              f"CO2 in band {h['pct_co2_in_band']:.1f}%, "
              f"sols {h['sols_survived']}, mass {h['launch_mass_kg']} kg | "
              f"log: temp err {h['log_mean_temp_error_c']:.2f} C, "
              f"CO2 in band {h['log_pct_co2_in_band']:.1f}%")
    table = pd.DataFrame(rows)
    print(f"WORST      | temp err {table['mean_temp_error_c'].max():.2f} C, "
          f"CO2 in band {table['pct_co2_in_band'].min():.1f}%, "
          f"sols {table['sols_survived'].min()}, "
          f"mass {table['launch_mass_kg'].max()} kg | "
          f"log: temp err {table['log_mean_temp_error_c'].max():.2f} C, "
          f"CO2 in band {table['log_pct_co2_in_band'].min():.1f}%")


# -------------------------------------------------------------------- MAIN
def main():
    """Run (or reload) the missions, then write metrics, plots, scoreboard."""
    if "--skip-run" in sys.argv:
        results = {}
    else:
        results = run_missions()
    logs = load_logs()
    if not logs:
        sys.exit("No mission logs found.")
    metrics = build_metrics(logs)
    plot_seed = PLOT_SEED if PLOT_SEED in logs else next(iter(logs))
    plot_temperature(logs[plot_seed], plot_seed)
    plot_co2(logs[plot_seed], plot_seed)
    plot_effort(logs[plot_seed], plot_seed)
    plot_comparison(metrics)
    print_scoreboard(results, metrics)


if __name__ == "__main__":
    main()
