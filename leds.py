"""LED control for the GHU-2 greenhouse (percent intensity, 0 to 100).

Owner: Derek Netter
"""

from .helpers import _clamp

def control_leds(readings, setpoints, dt, state) -> float:
    """Return the LED intensity for this tick, a number in [0, 100].

    Parameters
    ----------
    readings : SensorReadings
        temperature_c, rh_pct, co2_ppm_primary (K30), co2_ppm_backup (SCD41),
        soil_vwc, par_umol_m2_s.
    setpoints : Setpoints
        temperature_c (day and night aware), co2_ppm, rh_pct, soil_vwc,
        is_daytime.
    dt : float
        The length of this tick in seconds (60 by default).
    state : dict
        A plain dictionary you may use to remember values between ticks.
        All four actuator files share this one dictionary, so start every
        key you use with this file's name (for example, state["leds_total"]).
        Two files that both write state["total"] overwrite each other.

    Returns
    -------
    float
        LED intensity percent, from 0 to 100.
    """

    #parameters
    light_target = 100
    active_output = 50

    #logic
    u = 0
    if (readings.par_umol_m2_s > light_target):
        u = 0
    else:
        u = active_output
    # TODO: Replace this stub with your Milestone 3 LED design.
    # Your M3 flowchart is the specification. Keep each command in range
    # before you return it:
    #   1. At the top of this file, add "from .helpers import _clamp".
    #   2. Return "_clamp(u, 0.0, 100.0)", where u is your command.
    return _clamp(u, 0.0, 100.0)
