from martian_greenhouse_sim.constants import M4_SENSOR_FAULTS, SOL_SECONDS
from martian_greenhouse_sim.simulation import (
    load_student_controller,
    load_student_hardware,
    run_simulation,
)

import math
import matplotlib.pyplot as plt
import pandas as pd

SEEDS = [42, 7, 1234, 67]
DAYS = 30
PLOT_SEED = 42  # Seed used for plots
DAY_SETPOINT = 23           
NIGHT_SETPOINT = 18         
TEMP_BAND = 2               
CO2_LOW = 800               
CO2_HIGH = 1000             


# ---------------------FUNCTIONS---------------------------------
def setpoint_c(time_s):
    """returns the setpoint at the time depending on if it is day or night"""

    if math.sin(2 * math.pi * time_s / SOL_SECONDS - math.pi / 2) > 0:
        return DAY_SETPOINT
    else:
        return NIGHT_SETPOINT


def find_windows(flags, times):
    """returns the start and endpoint of every true value"""
    windows = []
    start = None  
    for i in range(len(flags)):
        if flags[i] == True and start is None:
            start = times[i]  
        elif flags[i] == False and start is not None:
            windows.append((start, times[i - 1]))  
            start = None

    if start is not None:
        windows.append((start, times[-1]))
    return windows

"""Returns a summary of statistics for the missions"""
def summarize_sol(rows):
    
    times = list(rows["time_s"])
    starts = list(rows["interval_start_s"])
    ends = list(rows["interval_end_s"])
    temps = list(rows["t_in_c"])
    co2 = list(rows["co2_ppm"])
    power = list(rows["electrical_w"])
    storm_flags = list(rows["dust_storm_active"])
    k30_flags = list(rows["co2_freeze_active"])
    scd41_flags = list(rows["scd41_drift_active"])

    error_total = 0
    temp_ok_count = 0
    co2_ok_count = 0
    energy_joules = 0
    k30_seconds = 0
    scd41_seconds = 0
    storm = False

    for i in range(len(times)):
        interval = ends[i] - starts[i] 

        
        error = abs(temps[i] - setpoint_c(times[i]))
        error_total = error_total + error
        if error <= TEMP_BAND:
            temp_ok_count = temp_ok_count + 1

        
        if co2[i] >= CO2_LOW and co2[i] <= CO2_HIGH:
            co2_ok_count = co2_ok_count + 1

        
        energy_joules = energy_joules + power[i] * interval

        
        if k30_flags[i] == True:
            k30_seconds = k30_seconds + interval
        if scd41_flags[i] == True:
            scd41_seconds = scd41_seconds + interval
        if storm_flags[i] == True:
            storm = True

    n = len(times)
    metrics = {
        "mean_temp_error_c": error_total / n,
        "pct_temp_in_band": 100 * temp_ok_count / n,
        "pct_co2_in_band": 100 * co2_ok_count / n,
        "energy_kwh": energy_joules / 3600000,  
        "storm": storm,
        "k30_frozen_min": k30_seconds / 60,
        "scd41_drift_min": scd41_seconds / 60,
    }
    return metrics


    

"""Returns each log seperatly"""
def load_logs():
    
    logs = {}
    for seed in SEEDS:
        logs[seed] = pd.read_csv("mission_log_" + str(seed) + ".csv")
    return logs

"""Combines the metrics into a dataframe and writes them into a csv file"""
def build_metrics(logs):
    
    records = []
    for seed in logs:
        log = logs[seed]
        for sol in range(DAYS):
            rows = log[(log["sol"] >= sol) & (log["sol"] < sol + 1)]
            if len(rows) == 0:
                continue

            covered = rows["interval_end_s"].max() - rows["interval_start_s"].min()
            if covered < 0.99 * SOL_SECONDS:
                continue

            record = summarize_sol(rows)
            record["seed"] = seed
            record["sol"] = sol
            records.append(record)

    columns = ["seed", "sol", "mean_temp_error_c", "pct_temp_in_band",
               "pct_co2_in_band", "energy_kwh", "storm", "k30_frozen_min",
               "scd41_drift_min"]
    metrics = pd.DataFrame(records, columns=columns)
    metrics.to_csv("per_sol_metrics.csv", index=False)
    return metrics


# ------------------------PLOTS---------------------------------
"""Shades Columns."""
def shade(log, flag_column, color):
    
    windows = find_windows(list(log[flag_column]), list(log["time_s"]))
    for start, end in windows:
        plt.axvspan(start / SOL_SECONDS, end / SOL_SECONDS, color=color, alpha=0.3)

"""Interior temperature vs. sol including dust storm and setpoints."""
def plot_temperature(log, seed):
    
    setpoints = []
    for t in log["time_s"]:
        setpoints.append(setpoint_c(t))
    upper = [s + TEMP_BAND for s in setpoints]
    lower = [s - TEMP_BAND for s in setpoints]

    plt.figure(figsize=(10, 4))
    plt.plot(log["sol"], log["t_in_c"], label="Indoor temperature")
    plt.plot(log["sol"], setpoints, "k", label="Setpoint")
    plt.plot(log["sol"], upper, "g--", label="±2 °C band")
    plt.plot(log["sol"], lower, "g--")
    shade(log, "dust_storm_active", "brown")
    plt.title("Interior Temperature Vs. Sols for Seed " + str(seed) + " (brown region = dust storm)")
    plt.xlabel("Time (Sol)")
    plt.ylabel("Temperature (°C)")
    plt.legend()
    plt.tight_layout() 
    plt.savefig("plot_temperature.png")
    plt.close()

"""Actual co2, both sensor readings and fault indicators."""
def plot_co2(log, seed):
    
    plt.figure(figsize=(10, 4))
    plt.plot(log["sol"], log["co2_k30_reading"], label="K30 reading")
    plt.plot(log["sol"], log["co2_scd41_reading"], label="SCD41 reading")
    plt.plot(log["sol"], log["co2_ppm"], "k", label="Actual CO2")
    shade(log, "co2_freeze_active", "blue")
    shade(log, "scd41_drift_active", "orange")
    plt.title("CO2 Sensor Readings Vs. Sols for Seed " + str(seed) + " (blue region = K30 freeze, orange region = SCD41 drift)")
    plt.xlabel("Time (Sol)")
    plt.ylabel("CO2 (ppm)")
    plt.legend()
    plt.tight_layout() 
    plt.savefig("plot_co2.png")
    plt.close()

"""Heater output throughout the mission."""
def plot_effort(log, seed):

    plt.figure(figsize=(10, 4))
    plt.plot(log["sol"], log["heater_pct"], label="Heater command")
    shade(log, "dust_storm_active", "brown")
    plt.title("Heater Effort Vs. Sols for Seed " + str(seed) + " (brown region = dust storm)")
    plt.xlabel("Time (Sol)")
    plt.ylabel("Heater command (%)")
    plt.legend()
    plt.tight_layout() 
    plt.savefig("plot_effort.png")
    plt.close()

"""Per sol comparison for temp."""
def plot_comparison(metrics):
    
    plt.figure(figsize=(8, 4))
    for seed in metrics["seed"].unique():
        mine = metrics[metrics["seed"] == seed]
        plt.plot(mine["sol"], mine["pct_temp_in_band"], label="Seed " + str(seed))
    plt.title("Per-Sol Temperature Accuracy for Each Mission")
    plt.xlabel("Time (Sol)")
    plt.ylabel("Time within ±2 °C of setpoint (%)")
    plt.legend()
    plt.tight_layout() 
    plt.savefig("plot_comparison.png")
    plt.close()


# -----------------------SCOREBOARD--------------------------------
"""Print one line per mission and the worst value of each metric."""
def print_scoreboard(metrics):
    print("\nSCOREBOARD (averaged over all sols, from the mission logs)")
    temp_errors = []
    co2_percents = []
    energies = []
    for seed in metrics["seed"].unique():
        mine = metrics[metrics["seed"] == seed]
        temp_error = mine["mean_temp_error_c"].mean()
        co2_percent = mine["pct_co2_in_band"].mean()
        energy = mine["energy_kwh"].mean()
        temp_errors.append(temp_error)
        co2_percents.append(co2_percent)
        energies.append(energy)
        print("Seed", seed, "| temp error:", round(temp_error, 2), "C",
              "| CO2 in band:", round(co2_percent, 1), "%",
              "| energy per sol:", round(energy, 1), "kWh")

    print("WORST     | temp error:", round(max(temp_errors), 2), "C",
          "| CO2 in band:", round(min(co2_percents), 1), "%",
          "| energy per sol:", round(max(energies), 1), "kWh")


def main():
    from martian_greenhouse_sim.constants import M4_SENSOR_FAULTS
    from martian_greenhouse_sim.simulation import (
        load_student_controller,
        load_student_hardware,
        run_simulation,
        )
    
    controller = load_student_controller(search_dirs=["."])
    hardware = load_student_hardware(search_dirs=["."])
    for seed in (42, 7, 1234, 67):
        result = run_simulation(days=30, seed=seed, controller_cls=controller,
                                hardware=hardware, log_records=True,
                                sensor_overrides=M4_SENSOR_FAULTS)
        with open(f"mission_log_{seed}.csv", "w") as f:
            f.write(result.to_csv())


    logs = load_logs()
    metrics = build_metrics(logs)

    plot_temperature(logs[PLOT_SEED], PLOT_SEED)
    plot_co2(logs[PLOT_SEED], PLOT_SEED)
    plot_effort(logs[PLOT_SEED], PLOT_SEED)
    plot_comparison(metrics)
    print_scoreboard(metrics)


main()
