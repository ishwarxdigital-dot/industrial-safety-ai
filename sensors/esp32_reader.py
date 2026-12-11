"""Reads the ESP32 over USB serial (115200 baud) in a background thread.

The sketch prints two lines every second:
    Gas:1915 Flame:0 Vib:1 Hum:58.20% Temp:25.00C | HAZARD:YES
    {"flame":0,"gas":1919,"vibration":1,"humidity":58.40}
Temperature is only in the text line, so it is remembered and added to the JSON reading.

Flame polarity: the main sketch should send flame = 1 when fire is seen.
Use flame_active_low=True if your sketch sends the raw module value (0 = fire).
"""
import json
import re
import threading
import time

TEMP_RE = re.compile(r"Temp:\s*(-?\d+(?:\.\d+)?)")


def parse_line(line, pending_temp=None, flame_active_low=False):
    """Return (reading_or_None, new_pending_temp). Pure function, easy to test."""
    line = line.strip()
    if not line:
        return None, pending_temp
    if line.startswith("{"):
        try:
            o = json.loads(line)
        except ValueError:
            return None, pending_temp
        flame = 1 if o.get("flame") else 0
        if flame_active_low:
            flame = 1 - flame
        hum = o.get("humidity", o.get("hum"))
        temp = o.get("temp", o.get("temperature", pending_temp))
        return {"gas": o.get("gas", 0), "flame": flame,
                "vib": 1 if o.get("vibration", o.get("vib")) else 0,
                "hum": hum, "temp": temp}, None
    m = TEMP_RE.search(line)
    if m:
        return None, float(m.group(1))
    if "read_failed" in line:
        return None, None
    return None, pending_temp


class ESP32Reader:
    def __init__(self, port, baud=115200, flame_active_low=False):
        self.port, self.baud, self.flame_active_low = port, baud, flame_active_low
        self.latest = None
        self.latest_at = 0.0
        self.error = None
        self._stop = threading.Event()
        self._ser = None
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def send_risk(self, rank, score):
        """Tell the ESP32 the fused risk (rank 0-4, score 0-100): it drives the buzzer and OLED.
        Sent as one line:  RISK:3,78\n   Returns True if it was written."""
        line = f"RISK:{int(rank)},{int(score)}\n".encode()
        with self._lock:
            if self._ser is None:
                return False
            try:
                self._ser.write(line)
                return True
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                return False

    def age(self):
        return time.time() - self.latest_at if self.latest_at else None

    def _run(self):
        import serial  # pip install pyserial
        pending = None
        while not self._stop.is_set():
            try:
                with serial.Serial(self.port, self.baud, timeout=1, write_timeout=1) as ser:
                    self.error = None
                    with self._lock:
                        self._ser = ser
                    while not self._stop.is_set():
                        raw = ser.readline().decode("utf-8", errors="ignore")
                        reading, pending = parse_line(raw, pending, self.flame_active_low)
                        if reading:
                            self.latest, self.latest_at = reading, time.time()
            except Exception as e:  # port busy, unplugged ...
                self.error = f"{type(e).__name__}: {e}"
                time.sleep(2)
            finally:
                with self._lock:
                    self._ser = None
