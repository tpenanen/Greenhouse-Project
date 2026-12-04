from martian_greenhouse_sim.constants import M4_SENSOR_FAULTS, SOL_SECONDS
from martian_greenhouse_sim.simulation import (
    load_student_controller,
    load_student_hardware,
    run_simulation,
)
import math
"""returns the setpoint at the time depending on if it is day or night"""
def setpoint_c(time_s):
    if math.sin(2 * math.pi * time_s / SOL_SECONDS - math.pi / 2) > 0:
        return 23
    else:
        return 18
"""returns the start and endpoint of every true value"""
def find_windows(flags, times):
    

controller = load_student_controller(search_dirs=["."])
hardware = load_student_hardware(search_dirs=["."])
for seed in (42, 7, 1234, 67):
    result = run_simulation(days=30, seed=seed, controller_cls=controller,
                            hardware=hardware, log_records=True,
                            sensor_overrides=M4_SENSOR_FAULTS)
    with open(f"mission_log_{seed}.csv", "w") as f:
        f.write(result.to_csv())
