"""
LG IR PIN Tester (single-file version)
---------------------------------------
Everything — IR pulse generation, the Android ConsumerIrManager
wrapper, the code table, and the Kivy UI — lives in this one file so
there's only one thing to edit.

WHAT YOU NEED TO DO BEFORE BUILDING:
  Scroll down to the "CODES" dictionary below and fill in the
  address/command values for each digit key, captured from your own
  LG remote. See the README for how to capture them. Leave a value
  as None and that key will be skipped (useful for ENTER if your TV
  doesn't need it).

This file only works once built into an Android APK (it needs
android.hardware.ConsumerIrManager, which isn't available in plain
desktop Python). See the GitHub Actions workflow in this repo for an
automated, no-local-install way to build the APK.
"""

import os
import threading
import time
from typing import List, Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput


# =====================================================================
# FILL THIS IN — your captured IR codes
# =====================================================================
# Each entry is {"address": <hex string or None>, "command": <hex string or None>}.
# Example once captured: "0": {"address": "0x04", "command": "0x98"}
# Leave both as None until you've captured the real values (see README).
FREQUENCY_HZ = 38000

CODES = {
    "0": {"address": None, "command": None},
    "1": {"address": None, "command": None},
    "2": {"address": None, "command": None},
    "3": {"address": None, "command": None},
    "4": {"address": None, "command": None},
    "5": {"address": None, "command": None},
    "6": {"address": None, "command": None},
    "7": {"address": None, "command": None},
    "8": {"address": None, "command": None},
    "9": {"address": None, "command": None},
    # Only needed if your TV's PIN screen requires an explicit OK/Enter
    # after the 4th digit. Leave as None to skip sending it.
    "ENTER": {"address": None, "command": None},
}


# =====================================================================
# NEC-protocol IR pulse generation
# =====================================================================
def _nec_bit_pattern(bit: int) -> List[int]:
    mark = 560
    space = 1690 if bit else 560
    return [mark, space]


def build_nec_pattern(address: int, command: int) -> List[int]:
    """Standard NEC frame: 8-bit address + 8-bit command, each followed
    by its bitwise-inverted complement byte (the usual NEC checksum)."""
    address_inv = (~address) & 0xFF
    command_inv = (~command) & 0xFF

    pattern: List[int] = [9000, 4500]
    for byte in (address, address_inv, command, command_inv):
        for i in range(8):
            bit = (byte >> i) & 1
            pattern.extend(_nec_bit_pattern(bit))
    pattern.append(560)
    return pattern


def pattern_for_key(key: str) -> Optional[List[int]]:
    entry = CODES.get(key)
    if not entry or entry.get("address") is None or entry.get("command") is None:
        return None
    addr = entry["address"]
    cmd = entry["command"]
    address = int(addr, 16) if isinstance(addr, str) else addr
    command = int(cmd, 16) if isinstance(cmd, str) else cmd
    return build_nec_pattern(address, command)


# =====================================================================
# Android ConsumerIrManager wrapper
# =====================================================================
class IRBlaster:
    def __init__(self, frequency_hz: int = FREQUENCY_HZ):
        self.frequency_hz = frequency_hz
        self._cir = None
        self._init_android()

    def _init_android(self):
        from jnius import autoclass  # only importable inside a built Android app

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Context = autoclass("android.content.Context")
        activity = PythonActivity.mActivity
        context = activity.getApplicationContext()
        self._cir = context.getSystemService(Context.CONSUMER_IR_SERVICE)
        if self._cir is None:
            raise RuntimeError("ConsumerIrManager service unavailable on this device.")

    def has_irblaster(self) -> bool:
        return bool(self._cir.hasIrEmitter())

    def transmit(self, pattern: List[int], frequency_hz: int = None):
        freq = frequency_hz or self.frequency_hz
        self._cir.transmit(freq, pattern)


# =====================================================================
# Progress / logging helpers
# =====================================================================
APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRESS_PATH = os.path.join(APP_DIR, "progress.txt")
LOG_PATH = os.path.join(APP_DIR, "attempts.log")


def load_progress(default=0):
    if os.path.exists(PROGRESS_PATH):
        try:
            with open(PROGRESS_PATH, "r") as f:
                return int(f.read().strip())
        except (ValueError, IOError):
            pass
    return default


def save_progress(n):
    with open(PROGRESS_PATH, "w") as f:
        f.write(str(n))


def append_log(line):
    with open(LOG_PATH, "a") as f:
        f.write(line + "\n")


# =====================================================================
# UI
# =====================================================================
class PinTesterRoot(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", padding=12, spacing=8, **kwargs)

        self.running = False
        self.worker = None
        self.blaster = None

        self.status_label = Label(text="Not started", size_hint_y=None, height=40)
        self.add_widget(self.status_label)

        self.pin_label = Label(text="PIN: ----", font_size=28, size_hint_y=None, height=50)
        self.add_widget(self.pin_label)

        row = BoxLayout(size_hint_y=None, height=50, spacing=8)
        row.add_widget(Label(text="Start at:"))
        self.start_input = TextInput(text=str(load_progress(0)), multiline=False, input_filter="int")
        row.add_widget(self.start_input)
        self.add_widget(row)

        delay_row = BoxLayout(size_hint_y=None, height=50, spacing=8)
        delay_row.add_widget(Label(text="Delay (sec):"))
        self.delay_slider = Slider(min=0.3, max=5.0, value=1.5)
        delay_row.add_widget(self.delay_slider)
        self.delay_value_label = Label(text="1.5", size_hint_x=None, width=50)
        delay_row.add_widget(self.delay_value_label)
        self.delay_slider.bind(value=self._on_delay_change)
        self.add_widget(delay_row)

        btn_row = BoxLayout(size_hint_y=None, height=60, spacing=8)
        self.start_btn = Button(text="Start")
        self.start_btn.bind(on_release=self.on_start)
        self.stop_btn = Button(text="Stop", disabled=True)
        self.stop_btn.bind(on_release=self.on_stop)
        self.unlocked_btn = Button(text="TV Unlocked!", disabled=True)
        self.unlocked_btn.bind(on_release=self.on_unlocked)
        btn_row.add_widget(self.start_btn)
        btn_row.add_widget(self.stop_btn)
        btn_row.add_widget(self.unlocked_btn)
        self.add_widget(btn_row)

        self.log_label = Label(text="", size_hint_y=None, valign="top", halign="left")
        self.log_label.bind(texture_size=self._update_log_height)
        scroll = ScrollView()
        scroll.add_widget(self.log_label)
        self.add_widget(scroll)

        self._log_lines = []

    def _update_log_height(self, instance, size):
        instance.height = size[1]
        instance.text_size = (instance.width, None)

    def _on_delay_change(self, instance, value):
        self.delay_value_label.text = f"{value:.1f}"

    def log(self, msg):
        self._log_lines.append(msg)
        self._log_lines = self._log_lines[-200:]
        self.log_label.text = "\n".join(self._log_lines)
        append_log(msg)

    def on_start(self, *_):
        missing = [k for k, v in CODES.items() if v.get("address") is None and k != "ENTER"]
        if missing:
            self.log(f"ERROR: these keys still need codes filled in: {', '.join(missing)}")
            return

        try:
            self.blaster = IRBlaster()
            if not self.blaster.has_irblaster():
                self.log("ERROR: This device reports no IR blaster hardware.")
                return
        except Exception as e:
            self.log(f"ERROR initializing IR blaster: {e}")
            return

        try:
            start_n = int(self.start_input.text or "0")
        except ValueError:
            start_n = 0
        start_n = max(0, min(9999, start_n))

        self.running = True
        self.start_btn.disabled = True
        self.stop_btn.disabled = False
        self.unlocked_btn.disabled = False
        self.status_label.text = "Running..."

        self.worker = threading.Thread(target=self._run_sweep, args=(start_n,), daemon=True)
        self.worker.start()

    def on_stop(self, *_):
        self.running = False
        self.status_label.text = "Stopped"
        self.start_btn.disabled = False
        self.stop_btn.disabled = True

    def on_unlocked(self, *_):
        self.running = False
        self.status_label.text = "Marked unlocked — check log for the PIN that worked"
        self.start_btn.disabled = False
        self.stop_btn.disabled = True
        self.unlocked_btn.disabled = True

    def _send_digit(self, digit_char, delay_between_signals=0.08):
        pattern = pattern_for_key(digit_char)
        if pattern is None:
            return  # e.g. ENTER not configured — skip silently
        self.blaster.transmit(pattern)
        time.sleep(delay_between_signals)

    def _run_sweep(self, start_n):
        for n in range(start_n, 10000):
            if not self.running:
                break
            pin_str = f"{n:04d}"

            Clock.schedule_once(lambda dt, p=pin_str: setattr(self.pin_label, "text", f"PIN: {p}"))

            try:
                for ch in pin_str:
                    self._send_digit(ch)
                self._send_digit("ENTER")
            except Exception as e:
                Clock.schedule_once(lambda dt, err=str(e): self.log(f"ERROR at {pin_str}: {err}"))
                Clock.schedule_once(lambda dt: self.on_stop())
                return

            save_progress(n + 1)
            Clock.schedule_once(lambda dt, p=pin_str: self.log(f"Tried {p}"))

            time.sleep(self.delay_slider.value)

        if self.running:
            Clock.schedule_once(lambda dt: self.log("Swept all remaining combinations (0000-9999)."))
            Clock.schedule_once(lambda dt: self.on_stop())


class PinTesterApp(App):
    def build(self):
        return PinTesterRoot()


if __name__ == "__main__":
    PinTesterApp().run()
