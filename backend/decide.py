"""The watering decision for one plant. Rules are checked in order and the
first one that matches wins. Each answer says which rule was used, so the
dashboard and the plant chat can show exactly why.

  R1 Check sensor   - bad soil reading            -> never water
  R2 Cooling down   - watered < 10 min ago        -> wait
  R3 Critically dry - soil < 15%                  -> water 20 s (even if rain)
  R4 Rain coming    - rain likely in next 6 h     -> skip
  R5 Dry            - soil below plant's level    -> water (AI need sets time)
  R6 Top-up         - nearly dry and AI says High -> short watering
  R7 Moist enough   - otherwise                   -> no water
"""
import math

from .config import RULES
from .util import now_utc, parse_iso, clean_num, round_half_up

RULE_NAMES = {
    "R1": "Check sensor", "R2": "Cooling down", "R3": "Critically dry", "R4": "Rain coming",
    "R5": "Soil dry", "R6": "Top-up", "R7": "Moist enough", "R0": "No AI prediction",
}


def decide_zone(zone, soil, prediction=None, weather=None, last_watered_at=None, now=None):
    """zone: settings; soil: result of check_soil(); prediction: {label, confidence} or None;
    weather: forecast dict or None; last_watered_at: ISO text/datetime or None."""
    now = now or now_utc()
    need = prediction["label"] if prediction else None
    base = {"id": zone["id"], "name": zone["name"], "crop": zone["crop"], "soil": soil["percent"],
            "raw": soil["raw"], "need": need, "confidence": prediction["confidence"] if prediction else None}

    def result(rule, water, seconds, reason):
        status = "check_sensor" if rule == "R1" else ("water" if water else "ok")
        secs = min(round_half_up(seconds), RULES["maxSeconds"]) if water else 0
        return dict(base, status=status, rule=rule, ruleName=RULE_NAMES[rule], water=water,
                    seconds=secs, reason=reason)

    if not soil["ok"]:
        return result("R1", False, 0, "Check sensor: %s" % soil["problem"])

    s = soil["percent"]
    if last_watered_at:
        minutes = (now - parse_iso(last_watered_at)).total_seconds() / 60
        if 0 <= minutes < RULES["cooldownMinutes"]:
            wait = math.ceil(RULES["cooldownMinutes"] - minutes)
            return result("R2", False, 0, "Watered %d min ago - waiting %d more min for water to soak in"
                          % (math.floor(minutes), wait))

    if s < RULES["criticalBelow"]:
        return result("R3", True, RULES["seconds"]["High"], "Soil critically dry (%s%%)" % s)

    rain_coming = bool(weather) and (weather.get("rainChanceNext6h") or 0) >= RULES["rainSkipChance"] \
        and (weather.get("rainNext6hMm") or 0) >= RULES["rainSkipMm"]
    if rain_coming and s < zone["dryBelow"] + 10:
        return result("R4", False, 0, "Rain expected (%s%% chance, %s mm in 6 h) - letting the rain do it"
                      % (clean_num(weather["rainChanceNext6h"]), clean_num(weather["rainNext6hMm"])))

    if s < zone["dryBelow"]:
        secs = RULES["seconds"].get(need, RULES["seconds"]["Medium"])
        return result("R5", True, secs, "Soil dry (%s%% < %s%%), AI need %s" % (s, zone["dryBelow"], need or "unknown"))
    if need == "High" and s < zone["dryBelow"] + 10:
        return result("R6", True, RULES["seconds"]["High"] / 2, "Nearly dry (%s%%) and AI need High - short top-up" % s)
    return result("R7", False, 0, "Moist enough (%s%%), AI need %s" % (s, need or "unknown"))
