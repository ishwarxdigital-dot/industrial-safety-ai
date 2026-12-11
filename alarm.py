"""Laptop alarm: same beep patterns as the ESP32 buzzer.
Warning (>=50) one short beep, Danger (>=75) one long beep, Critical (>=90) three quick beeps.
Runs in a background thread so the live loop never waits for a beep. Windows uses winsound;
elsewhere it falls back to the terminal bell."""
import sys
import threading
import time

PATTERNS = {"warning": [(100, 0)], "danger": [(300, 0)], "critical": [(120, 80), (120, 80), (120, 0)]}


def pattern_for(score):
    if score >= 90:
        return PATTERNS["critical"]
    if score >= 75:
        return PATTERNS["danger"]
    if score >= 50:
        return PATTERNS["warning"]
    return []


def _beep(ms, freq=2000):
    try:
        import winsound
        winsound.Beep(freq, ms)
    except Exception:
        sys.stdout.write("\a")
        sys.stdout.flush()
        time.sleep(ms / 1000)


class Alarm:
    def __init__(self):
        self._busy = threading.Lock()

    def sound(self, score):
        steps = pattern_for(score)
        if not steps or not self._busy.acquire(blocking=False):
            return False                      # calm, or the last pattern is still playing

        def play():
            try:
                for ms, gap in steps:
                    _beep(ms)
                    if gap:
                        time.sleep(gap / 1000)
            finally:
                self._busy.release()

        threading.Thread(target=play, daemon=True).start()
        return True
