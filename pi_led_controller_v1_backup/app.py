#!/usr/bin/env python3
"""
Raspberry Pi LED Controller App
--------------------------------
Controls Green, Blue, and Red LEDs with interactive GUI buttons:
- On Startup: All LEDs flash 3 times simultaneously, then Green turns ON (Ready state).
- Green / Blue / Red buttons: Toggle individual LEDs ON/OFF with live UI status.
- EMERGENCY button: Red and Blue LEDs flash alternately (police strobe effect).
- STANDBY button: Green OFF, Red OFF, Blue ON solid.

Pins used:
  Green LED -> GPIO 17 (Pin 11)
  Blue LED  -> GPIO 27 (Pin 13)
  Red LED   -> GPIO 22 (Pin 15)
  Ground    -> Pin 9
"""

import time
import threading
import tkinter as tk

# ----------------- GPIO SETUP WITH PC FALLBACK -----------------
IS_PI = True
try:
    from gpiozero import LED
    green_pin = LED(17)
    blue_pin = LED(27)
    red_pin = LED(22)
except Exception as e:
    IS_PI = False
    print(f"[NOTE] Not running on Raspberry Pi GPIO ({e}). Using Simulation Mode.")
    class DummyLED:
        def __init__(self, pin):
            self.pin = pin
            self.state = False
        def on(self):
            self.state = True
            print(f"[VIRTUAL] LED GPIO {self.pin} -> ON")
        def off(self):
            self.state = False
            print(f"[VIRTUAL] LED GPIO {self.pin} -> OFF")
        @property
        def is_lit(self):
            return self.state

    green_pin = DummyLED(17)
    blue_pin = DummyLED(27)
    red_pin = DummyLED(22)

# ----------------- APP LOGIC & CONTROLLER -----------------
class LEDApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Raspberry Pi - LED Control Center")
        self.root.geometry("460x590")
        self.root.configure(bg="#12141d")
        self.root.resizable(False, False)

        # Thread management for animations
        self.anim_stop_event = threading.Event()
        self.anim_thread = None

        # State tracking
        self.green_state = False
        self.blue_state = False
        self.red_state = False
        self.current_mode = "STARTUP"

        self.setup_ui()

        # Handle window close cleanly
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Run startup sequence in background after window appears
        self.root.after(300, self.run_startup_sequence)

    def stop_active_animation(self):
        """Stops any running flashing animation loop."""
        if self.anim_thread and self.anim_thread.is_alive():
            self.anim_stop_event.set()
            self.anim_thread.join(timeout=0.3)
        self.anim_stop_event.clear()

    # ----------------- HARDWARE CONTROL -----------------
    def set_hardware_leds(self, g, b, r):
        self.green_state = bool(g)
        self.blue_state = bool(b)
        self.red_state = bool(r)

        if g: green_pin.on()
        else: green_pin.off()

        if b: blue_pin.on()
        else: blue_pin.off()

        if r: red_pin.on()
        else: red_pin.off()

        self.root.after(0, self.update_indicators)

    # ----------------- BUTTON ACTIONS -----------------
    def toggle_green(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        new_state = not self.green_state
        if new_state: green_pin.on()
        else: green_pin.off()
        self.green_state = new_state
        self.update_indicators()

    def toggle_blue(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        new_state = not self.blue_state
        if new_state: blue_pin.on()
        else: blue_pin.off()
        self.blue_state = new_state
        self.update_indicators()

    def toggle_red(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        new_state = not self.red_state
        if new_state: red_pin.on()
        else: red_pin.off()
        self.red_state = new_state
        self.update_indicators()

    def set_standby(self):
        """STANDBY: Green OFF, Red OFF, Blue ON."""
        self.stop_active_animation()
        self.current_mode = "STANDBY"
        self.set_hardware_leds(g=False, b=True, r=False)

    def set_emergency(self):
        """EMERGENCY: Alternate flashing between Red and Blue."""
        self.stop_active_animation()
        self.current_mode = "EMERGENCY"
        self.update_indicators()

        def loop():
            # Green OFF during emergency
            green_pin.off()
            self.green_state = False
            while not self.anim_stop_event.is_set():
                # Phase 1: Red ON, Blue OFF
                red_pin.on()
                blue_pin.off()
                self.red_state = True
                self.blue_state = False
                self.root.after(0, self.update_indicators)
                time.sleep(0.18)

                if self.anim_stop_event.is_set():
                    break

                # Phase 2: Red OFF, Blue ON
                red_pin.off()
                blue_pin.on()
                self.red_state = False
                self.blue_state = True
                self.root.after(0, self.update_indicators)
                time.sleep(0.18)

        self.anim_thread = threading.Thread(target=loop, daemon=True)
        self.anim_thread.start()

    def all_off(self):
        """Turns all LEDs off."""
        self.stop_active_animation()
        self.current_mode = "ALL OFF"
        self.set_hardware_leds(g=False, b=False, r=False)

    # ----------------- STARTUP ANIMATION -----------------
    def run_startup_sequence(self):
        """Flashes all LEDs 3 times simultaneously, then sets Green ON, rest OFF."""
        self.status_banner.config(text="STARTUP: Testing LEDs...", fg="#f1c40f")

        def startup_worker():
            for _ in range(3):
                # All ON
                green_pin.on(); blue_pin.on(); red_pin.on()
                self.green_state = True; self.blue_state = True; self.red_state = True
                self.root.after(0, self.update_indicators)
                time.sleep(0.16)

                # All OFF
                green_pin.off(); blue_pin.off(); red_pin.off()
                self.green_state = False; self.blue_state = False; self.red_state = False
                self.root.after(0, self.update_indicators)
                time.sleep(0.16)

            time.sleep(0.1)
            # Default state: Green ON, rest OFF
            self.current_mode = "READY"
            self.set_hardware_leds(g=True, b=False, r=False)

        threading.Thread(target=startup_worker, daemon=True).start()

    # ----------------- UI CREATION -----------------
    def setup_ui(self):
        # Header title
        header_frame = tk.Frame(self.root, bg="#12141d")
        header_frame.pack(fill="x", pady=(18, 10))

        title_lbl = tk.Label(header_frame, text="⚡ PI LED CONTROLLER",
                             font=("Helvetica", 16, "bold"), fg="#ffffff", bg="#12141d")
        title_lbl.pack()

        mode_sub = "Physical GPIO Active" if IS_PI else "Simulation / Virtual Mode"
        mode_color = "#2ecc71" if IS_PI else "#95a5a6"
        sub_lbl = tk.Label(header_frame, text=mode_sub,
                           font=("Helvetica", 10), fg=mode_color, bg="#12141d")
        sub_lbl.pack(pady=2)

        # Status Banner
        self.status_banner = tk.Label(self.root, text="INITIALIZING...",
                                      font=("Helvetica", 12, "bold"), fg="#3498db",
                                      bg="#1b1e2e", height=2, relief="flat")
        self.status_banner.pack(fill="x", padx=20, pady=8)

        # Visual LED Virtual Dashboard (Indicators showing current physical state)
        dash_frame = tk.Frame(self.root, bg="#181a26", bd=1, relief="ridge")
        dash_frame.pack(fill="x", padx=20, pady=10, ipady=8)

        tk.Label(dash_frame, text="PHYSICAL LED STATUS", font=("Helvetica", 9, "bold"),
                 fg="#7f8c8d", bg="#181a26").pack(pady=(4, 6))

        lights_row = tk.Frame(dash_frame, bg="#181a26")
        lights_row.pack()

        # Green Light Badge
        self.g_box = tk.Label(lights_row, text="● GREEN\n(OFF)", font=("Helvetica", 10, "bold"),
                              fg="#555555", bg="#181a26", width=10, justify="center")
        self.g_box.pack(side="left", padx=10)

        # Blue Light Badge
        self.b_box = tk.Label(lights_row, text="● BLUE\n(OFF)", font=("Helvetica", 10, "bold"),
                              fg="#555555", bg="#181a26", width=10, justify="center")
        self.b_box.pack(side="left", padx=10)

        # Red Light Badge
        self.r_box = tk.Label(lights_row, text="● RED\n(OFF)", font=("Helvetica", 10, "bold"),
                              fg="#555555", bg="#181a26", width=10, justify="center")
        self.r_box.pack(side="left", padx=10)

        # Control Buttons Section
        btn_frame = tk.Frame(self.root, bg="#12141d")
        btn_frame.pack(fill="both", expand=True, padx=20, pady=5)

        # Individual Toggles
        btn_grid = tk.Frame(btn_frame, bg="#12141d")
        btn_grid.pack(fill="x", pady=4)

        self.btn_green = tk.Button(btn_grid, text="GREEN LED\n[Toggle]", font=("Helvetica", 11, "bold"),
                                   bg="#1e392a", fg="#2ecc71", activebackground="#2ecc71", activeforeground="#ffffff",
                                   relief="flat", height=2, width=11, bd=0, command=self.toggle_green)
        self.btn_green.pack(side="left", expand=True, padx=4)

        self.btn_blue = tk.Button(btn_grid, text="BLUE LED\n[Toggle]", font=("Helvetica", 11, "bold"),
                                  bg="#1a2e3b", fg="#3498db", activebackground="#3498db", activeforeground="#ffffff",
                                  relief="flat", height=2, width=11, bd=0, command=self.toggle_blue)
        self.btn_blue.pack(side="left", expand=True, padx=4)

        self.btn_red = tk.Button(btn_grid, text="RED LED\n[Toggle]", font=("Helvetica", 11, "bold"),
                                 bg="#3a1d1d", fg="#e74c3c", activebackground="#e74c3c", activeforeground="#ffffff",
                                 relief="flat", height=2, width=11, bd=0, command=self.toggle_red)
        self.btn_red.pack(side="left", expand=True, padx=4)

        # Mode Buttons: Standby & Emergency
        modes_frame = tk.Frame(btn_frame, bg="#12141d")
        modes_frame.pack(fill="x", pady=8)

        # Standby Button
        self.btn_standby = tk.Button(modes_frame, text="🌙 STANDBY MODE\n(Blue ON | Green & Red OFF)",
                                     font=("Helvetica", 11, "bold"), bg="#242b35", fg="#00d2d3",
                                     activebackground="#00d2d3", activeforeground="#12141d",
                                     relief="flat", height=2, bd=0, command=self.set_standby)
        self.btn_standby.pack(fill="x", pady=4)

        # Emergency Button (Police Flasher)
        self.btn_emergency = tk.Button(modes_frame, text="🚨 EMERGENCY MODE\n(Alternate Red & Blue Flash)",
                                       font=("Helvetica", 11, "bold"), bg="#5c1d1d", fg="#ff4757",
                                       activebackground="#ff4757", activeforeground="#ffffff",
                                       relief="flat", height=2, bd=0, command=self.set_emergency)
        self.btn_emergency.pack(fill="x", pady=4)

        # All Off Button
        self.btn_off = tk.Button(modes_frame, text="⚪ ALL OFF",
                                 font=("Helvetica", 10, "bold"), bg="#2c3e50", fg="#bdc3c7",
                                 activebackground="#34495e", activeforeground="#ffffff",
                                 relief="flat", height=1, bd=0, command=self.all_off)
        self.btn_off.pack(fill="x", pady=(4, 0))

    # ----------------- UI REFRESH -----------------
    def update_indicators(self):
        """Updates the status banner and button highlight styles."""
        # Update Green Virtual Light
        if self.green_state:
            self.g_box.config(text="● GREEN\n[ON]", fg="#2ecc71")
            self.btn_green.config(bg="#27ae60", fg="#ffffff")
        else:
            self.g_box.config(text="○ GREEN\n[OFF]", fg="#4b6584")
            self.btn_green.config(bg="#1e392a", fg="#2ecc71")

        # Update Blue Virtual Light
        if self.blue_state:
            self.b_box.config(text="● BLUE\n[ON]", fg="#3498db")
            self.btn_blue.config(bg="#2980b9", fg="#ffffff")
        else:
            self.b_box.config(text="○ BLUE\n[OFF]", fg="#4b6584")
            self.btn_blue.config(bg="#1a2e3b", fg="#3498db")

        # Update Red Virtual Light
        if self.red_state:
            self.r_box.config(text="● RED\n[ON]", fg="#e74c3c")
            self.btn_red.config(bg="#c0392b", fg="#ffffff")
        else:
            self.r_box.config(text="○ RED\n[OFF]", fg="#4b6584")
            self.btn_red.config(bg="#3a1d1d", fg="#e74c3c")

        # Update Status Banner
        if self.current_mode == "EMERGENCY":
            self.status_banner.config(text="🚨 EMERGENCY STROBE ACTIVE", fg="#ff4757")
        elif self.current_mode == "STANDBY":
            self.status_banner.config(text="🌙 SYSTEM STANDBY (Blue Active)", fg="#00d2d3")
        elif self.current_mode == "READY":
            self.status_banner.config(text="✅ READY: Green Active (Normal)", fg="#2ecc71")
        elif self.current_mode == "ALL OFF":
            self.status_banner.config(text="⚪ ALL LEDS POWERED OFF", fg="#95a5a6")
        else:
            # Manual mode
            active_list = []
            if self.green_state: active_list.append("Green")
            if self.blue_state: active_list.append("Blue")
            if self.red_state: active_list.append("Red")
            if active_list:
                self.status_banner.config(text=f"MANUAL: {' + '.join(active_list)} ON", fg="#f1c40f")
            else:
                self.status_banner.config(text="MANUAL: All LEDs OFF", fg="#95a5a6")

    def on_close(self):
        """Cleanup when closing window."""
        self.stop_active_animation()
        try:
            green_pin.off()
            blue_pin.off()
            red_pin.off()
        except Exception:
            pass
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = LEDApp(root)
    root.mainloop()
