# 🛰️ TracePunch Sentinel v4 (`tracepunchtest4`)
### CCTV Surveillance, Optical Motion Sensing, Live GPS Telemetry & Actionable Farm Event Logging

TracePunch Sentinel v4 combines real-time optical motion sensing, hardware GPIO LED automation, live GPS positioning, and autonomous agricultural action logging.

---

## 🌟 Key Features

1. **📊 Options Side Panel & Interactive Modals:**
   - **`📊 DATA`**: Opens a dedicated Farm Telemetry window featuring:
     - Real-time Metric Cards: Total Events, Garden Waterings, Farmer Visits, Harare Climate.
     - Interactive `ttk.Treeview` Action Table with color-coded tags and click-to-inspect detail card.
     - Live Raw JSON Viewer inspecting `data/farm_events.json` directly from disk.
     - Refresh, Log Test Event, and Clear Log action buttons.
   - **`⚙️ SETTINGS`**: Adjust continuous motion thresholds (default: 10s) and water debounce intervals (default: 8s).
   - **`ℹ️ ABOUT`**: Explains the zero-video edge AI philosophy and Raspberry Pi 4 node specifications.
   - **`❓ HELP`**: Complete 9-LED breadboard wiring table, sensor pins, and keybindings.
   - **Live Telemetry Chips**: Live counts of logged events, farmer tracking status (`IDLE` / `Xs/10s` / `IN GARDEN`), and soil status (`DRY` / `WET`).

2. **🌱 Autonomous Action Logging (Zero Video Stored on Disk):**
   - **Zero SD-Card Footprint:** Rather than burning SD card endurance by saving heavy continuous video footage, TracePunch runs optical frame analysis and sensor fusion in real time.
   - **`GARDEN_WATERED` ("Garden Watered"):** Automatically logged whenever the soil moisture sensor detects wetness.
   - **`FARMER_IN_GARDEN` ("Farmer in Garden"):** Automatically logged whenever optical motion/target presence is sustained continuously for **10 seconds**.
   - **Every Event Records:** ISO timestamp, GPS coordinates (or Harare Base fallback), live Harare temperature and humidity, sensor source, and human-readable action notes.
   - Saved to: `data/farm_events.json`.

3. **🛰️ Live GPS Telemetry Overlay:**
   - Auto-detects and activates onboard **SIMCom SIM7600G-H** module via AT commands (`AT+CGPS=1,1` on `/dev/ttyUSB2`).
   - Streams and decodes live NMEA sentences from `/dev/ttyUSB1` (`$GPGGA`).
   - Overlays real-time coordinates on video feed and attaches them to every logged event.

4. **🚨 Complete 9-LED Hardware Architecture (Raspberry Pi):**
   - **Startup Sequence:** All 9 LEDs flash 3 times simultaneously; Green stays solid ON, rest take positions.
   - 🟩 **Green (GPIO 17 / Pin 11):** System Power / ON (Solid ON).
   - 🟦 **Blue 1 (GPIO 27 / Pin 13):** Video Feed (PWM Dim 15% on synthetic feed; Solid 100% on real camera).
   - 🟥 **Red 1 (GPIO 22 / Pin 15):** Motion Alarm (Rapid strobe pulse during motion).
   - 🟨🟨 **Yellow 1 & 2 (GPIO 23 & 24 / Pins 16 & 18):** Soil Moisture (Dim 12% when dry; 1.0s alternating when wet).
   - ⬜⬜ **White 1 & 2 (GPIO 5 & 6 / Pins 29 & 31):** Harare Climate (OFF for first 4s boot, then alternate every 2.0s).
   - 🟥🟦 **Red 2 & Blue 2 (GPIO 18 & 16 / Pins 12 & 36):** Beacon Pair (Continuous 3.0s alternating cycle).

5. **💧 Live Moisture Sensing (GPIO 4 / Physical Pin 7):**
   - Monitors physical moisture probe in real time.
   - Triggers `WET / MOISTURE DETECTED` HUD banner and logs `GARDEN_WATERED` event.
   - Simulator key `W` allows testing wet/dry transitions without wetting physical probes.

6. **🌐 Zero-Lag HTTP Network Mirror (Port 5000):**
   - High-speed MJPEG stream at `http://<PI_IP>:5000/`.

---

## 🚀 How to Run

### On the Raspberry Pi:
```bash
cd ~/tracepunchtest4
./run.sh
```
Or directly:
```bash
python3 app.py
```

### Keyboard Shortcuts:
- `F11` or Double-Click Video: Edge-to-Edge Fullscreen
- `Escape`: Exit Fullscreen
- `W`: Toggle Moisture Sensor Simulator (Dry <-> Wet)
- `DATA` button in UI: Open Farm Events Data Viewer
