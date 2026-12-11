"""Sensor-fusion risk engine (Python port of the SafetyAI Copilot web page).

Input: one reading per second from the ESP32
    {"gas": int, "flame": 0/1, "vib": 0/1, "hum": float|None, "temp": float|None}
Output: a risk score 0-100, a level and a list of hazards.

Rules in plain words
  * Gas is judged against a baseline learned in clean air, not a fixed number.
  * Flame alone is a fire. Flame + high gas is an explosion risk.
  * Vibration counts only when it repeats (3+ of the last 10 readings).
  * Scores rise at once and fall slowly, so a short quiet moment does not clear an alarm.
"""
from dataclasses import dataclass, field
from statistics import median

LEVELS = [("safe", 0), ("watch", 25), ("warning", 50), ("danger", 75), ("critical", 90)]

# hazard id -> name used in the incident database (matches the names in copilot_engine.py)
DB_NAMES = {
    "explosion": "Fire",
    "fire": "Fire",
    "gasleak": "Gas Leakage",
    "gashigh": "Gas Leakage",
    "machine": "Abnormal Vibration",
    "leakvib": "Gas Leakage",
    "overheat": "Overheating",
    "zonedanger": "Person in Hazard Zone",
    "zonenear": "Person Near Hazard Zone",
}
# "ppe" is not listed: PPE violations are already stored by the camera branch as No Helmet / No Vest.

LEVEL_RANK = {"safe": 0, "watch": 1, "warning": 2, "danger": 3, "critical": 4}


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def level_of(score):
    name = LEVELS[0][0]
    for n, m in LEVELS:
        if score >= m:
            name = n
    return name


@dataclass
class Config:
    gas_warn: float = 300      # ADC counts above baseline
    gas_danger: float = 700
    temp_warn: float = 40.0    # deg C
    temp_danger: float = 55.0


@dataclass
class Analysis:
    score: int
    level: str
    hazards: list = field(default_factory=list)   # dicts: id, name, sev, why
    evidence: list = field(default_factory=list)
    faults: list = field(default_factory=list)


class RiskEngine:
    def __init__(self, cfg: Config = None):
        self.cfg = cfg or Config()
        self.hist = []          # last readings
        self.cal = []           # first clean readings for the baseline
        self.baseline = None
        self.prev = 0

    # ---- baseline ---------------------------------------------------------
    def _update_baseline(self, r):
        g = r["gas"]
        if not (5 < g < 4090):
            return
        if len(self.cal) < 15:
            self.cal.append(g)
            self.baseline = median(self.cal)
            return
        if level_of(self.prev) == "safe" and not r["flame"]:
            d = g - self.baseline
            if d < -40:
                self.baseline += d * 0.05
            elif abs(d) < self.cfg.gas_warn * 0.4:
                self.baseline += d * 0.003

    @property
    def calibrating(self):
        return len(self.cal) < 15

    # ---- main -------------------------------------------------------------
    def update(self, r, vision=None) -> Analysis:
        r = {"gas": r.get("gas") or 0, "flame": 1 if r.get("flame") else 0,
             "vib": 1 if r.get("vib") else 0, "hum": r.get("hum"), "temp": r.get("temp")}
        if r["hum"] is not None and r["hum"] < 0:
            r["hum"] = None
        self.hist.append(r)
        self.hist = self.hist[-300:]
        self._update_baseline(r)
        base = self.baseline if self.baseline is not None else r["gas"]
        c, hist = self.cfg, self.hist
        faults, evidence, hazards = [], [], []

        gas_fault = not r["gas"] > 5
        if gas_fault:
            faults.append("MQ-2 reads 0. Check its A0 wire on D4 and its power wires.")
        sat = r["gas"] >= 4090
        delta = 0 if gas_fault else r["gas"] - base
        trend = 0
        if len(hist) >= 8:
            a = [x["gas"] for x in hist[-3:]]
            b = [x["gas"] for x in hist[-8:-3]]
            trend = sum(a) / len(a) - sum(b) / len(b)
        rg = 0 if gas_fault else clamp(delta / c.gas_danger, 0, 1)
        if sat:
            rg = 1
        if not gas_fault and trend > 120 and delta > c.gas_warn * 0.3:
            rg = clamp(rg + 0.12, 0, 1)
        if gas_fault:
            gas_lvl = "fault"
        elif sat or delta >= c.gas_danger:
            gas_lvl = "danger"
        elif delta >= c.gas_warn:
            gas_lvl = "warning"
        elif delta >= c.gas_warn * 0.4:
            gas_lvl = "watch"
        else:
            gas_lvl = "safe"

        fire = r["flame"] == 1
        win = hist[-10:]
        vib_n = sum(x["vib"] for x in win)
        rv = clamp(vib_n / 6, 0, 1)
        vib_lvl = "danger" if vib_n >= 6 else "warning" if vib_n >= 3 else "watch" if vib_n >= 1 else "safe"

        temp, hum = r["temp"], r["hum"]
        if hum is None:
            faults.append("DHT11 read failed. Check its OUT wire on D5 and its + and - wires.")
        rise = 0
        if temp is not None and len(hist) >= 21 and hist[-21]["temp"] is not None:
            rise = temp - hist[-21]["temp"]
        rt = 0 if temp is None else clamp((temp - c.temp_warn) / (c.temp_danger - c.temp_warn), 0, 1)
        if rise >= 4:
            rt = max(rt, 0.3)
        if temp is None:
            temp_lvl = "fault" if hum is None else "safe"
        elif temp >= c.temp_danger:
            temp_lvl = "danger"
        elif temp >= c.temp_warn:
            temp_lvl = "warning"
        elif rise >= 4:
            temp_lvl = "watch"
        else:
            temp_lvl = "safe"

        p = 1 - (1 - 0.85 * fire) * (1 - 0.75 * rg) * (1 - 0.55 * rv) * (1 - 0.6 * rt)
        gas_high = gas_lvl in ("warning", "danger")

        def hz(i, name, sev, why):
            hazards.append({"id": i, "name": name, "sev": sev, "why": why})

        if fire and gas_high:
            hz("explosion", "Explosion risk", 4, "Flame and combustible gas are present together.")
            p = max(p, 0.97)
        elif fire:
            hz("fire", "Fire", 4, "The flame sensor sees a flame.")
            p = max(p, 0.9)
        if not fire or not gas_high:
            if gas_lvl == "danger":
                hz("gasleak", "Gas leak", 3, "Gas is far above its normal level.")
            elif gas_lvl == "warning":
                hz("gashigh", "Gas level high", 2, "Gas is well above its normal level.")
        if gas_lvl == "danger":
            p = max(p, 0.78)
        elif gas_lvl == "warning":
            p = max(p, 0.55)
        if vib_lvl == "danger":
            hz("machine", "Machine fault", 3, "Strong, repeated vibration.")
            p = max(p, 0.65)
        elif vib_lvl == "warning":
            hz("machine", "Abnormal vibration", 2, "Repeated vibration in the last 10 readings.")
            p = max(p, 0.52)
        if vib_n >= 3 and gas_high:
            hz("leakvib", "Leak near vibrating equipment", 3, "Gas rose while the equipment is shaking.")
            p = min(1, p + 0.1)
        if temp_lvl == "danger":
            hz("overheat", "Overheating", 3, "Temperature is above the danger limit.")
            p = max(p, 0.72)
        elif temp_lvl == "warning":
            hz("overheat", "High temperature", 2, "Temperature is above the warning limit.")
            p = max(p, 0.5)
        if gas_high and rt > 0.25:
            p = min(1, p + 0.08)

        # ---- camera branch (only real camera data counts; simulated data is ignored) ----
        sensor_p = p
        if vision and vision.get("mode") == "real":
            miss = vision["missing_helmet"] + vision["missing_vest"]
            if miss:
                what = " and ".join(n for n, c in (("helmet", vision["missing_helmet"]),
                                                    ("vest", vision["missing_vest"])) if c)
                hz("ppe", "PPE violation", 2, f"Camera sees a person without a {what}.")
                p = 1 - (1 - p) * (1 - 0.4 * min(miss, 2) / 2)           # weighted into the score
                p = max(p, 0.5)
                if sensor_p >= 0.5:                                      # PPE missing while a hazard is active
                    p = min(1, max(p, sensor_p + 0.15))
            if vision.get("unsafe_posture"):
                hz("posture", "Unsafe posture", 2, "Camera sees a person leaning or bending past the posture limit (shoulders vs hips).")
                p = max(p, 0.5)
                if sensor_p >= 0.5:
                    p = min(1, max(p, sensor_p + 0.1))
            if sensor_p >= 0.5 and vision.get("zone_set"):
                if vision["inside"]:
                    hz("zonedanger", "Person in hazard zone", 4,
                       "A person is standing inside the hazard zone while sensors report a hazard.")
                    p = max(p, 0.9)
                elif vision["near"]:
                    hz("zonenear", "Person near hazard zone", 3,
                       "A person is close to the hazard zone while sensors report a hazard.")
                    p = max(p, 0.8)
        hazards.sort(key=lambda h: -h["sev"])

        raw = round(clamp(p, 0, 1) * 100)
        score = raw if raw >= self.prev else round(self.prev * 0.8 + raw * 0.2)
        self.prev = score

        if not gas_fault:
            evidence.append(f"Gas {round(r['gas'])} ({delta:+.0f} vs baseline {round(base)})")
        evidence.append("Flame sensor: flame detected" if fire else "Flame sensor: no flame")
        evidence.append(f"Vibration in {vib_n} of the last {len(win)} readings" if vib_n else "No vibration")
        if vision and vision.get("mode") == "real":
            evidence.append(f"Camera: {vision['people']} person(s), {vision['missing_helmet']} without helmet, "
                            f"{vision['missing_vest']} without vest, {vision.get('unsafe_posture', 0)} bending unsafely"
                            + (f", {vision['inside']} in zone, {vision['near']} near zone" if vision.get("zone_set") else ""))
        if temp is not None:
            evidence.append(f"Temperature {temp:.1f} C" + (f", humidity {hum:.0f}%" if hum is not None else ""))
        return Analysis(score, level_of(score), hazards, evidence, faults)


def severity_for(level: str) -> str:
    """Map a fusion level to the HIGH / MEDIUM / LOW values used by the incident database."""
    return {"critical": "HIGH", "danger": "HIGH", "warning": "MEDIUM"}.get(level, "LOW")
