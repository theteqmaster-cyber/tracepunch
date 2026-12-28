# 🛡️ Raspberry Pi Sentinel - CCTV Surveillance & Optical Motion Engine (v3.0)

Hardware-accelerated security surveillance dashboard, automated optical motion sensing engine, and physical GPIO controller.

---

## 🌟 What's New in v3.0 (Optical Motion Engine)

1. **Intelligent Presence & Motion Detection:**
   - Ultra-lightweight optical motion engine analyzes pixel delta changes on downscaled frames (< 1% Pi CPU usage).
   - Detects when a person walks into frame or moves.

2. **Cinematic Hardware Alert State:**
   - **🟢 Green LED:** Dims / turns OFF immediately when motion is detected.
   - **🔵 Blue LED:** Locks **SOLID ON** (indicating target sensor lock).
   - **🔴 Red LED:** Rapid **alarm pulse strobe** (fast alert flicker).
   - **CCTV Viewport:** Dynamic tactical tracking reticle locks onto moving targets with `TARGET ACQUIRED` box and top banner `⚠️ MOTION ENGAGED`.

3. **3-Second Graceful Cooldown (Presence Memory):**
   - When the person steps out of frame or sits completely still:
   - System holds a watchful **3.0-second cooldown** countdown.
   - When the cooldown expires with no new movement:
     - 🔴 Red LED gracefully turns OFF.
     - 🟢 Green LED turns back ON (Perimeter Secure).
     - 🔵 Blue LED resumes its gentle 2-second camera heartbeat flicker!

4. **Native Raspberry Pi Camera Support:**
   - Fully compatible with modern Raspberry Pi OS `libcamera` via **`Picamera2`** (and legacy V4L2 webcams).
   - Instant startup (< 0.4s) with asynchronous background camera detection.

5. **3 Top-Corner Physical LED Mirror Boxes:**
   - Real-time digital replica of the physical LEDs at the top corner of the screen:
     - `[ G ]` Green LED status
     - `[ B ]` Blue LED status (tracks heartbeat & motion sensor lock)
     - `[ R ]` Red LED status (tracks rapid alarm pulse)

---

## 📌 Wiring Map

| Component | Breadboard Connection | Raspberry Pi Header | BCM Pin Name |
| :--- | :--- | :--- | :--- |
| **Ground** | Blue Negative Rail (`-`) | **Pin 9** | `GND` |
| 🟢 **Green LED** | Row 8 (+) & Row 9 (-) -> Resistor -> GND | **Pin 11** | `GPIO 17` |
| 🔵 **Blue LED** | Row 14 (+) & Row 15 (-) -> Resistor -> GND | **Pin 13** | `GPIO 27` |
| 🔴 **Red LED** | Row 20 (+) & Row 21 (-) -> Resistor -> GND | **Pin 15** | `GPIO 22` |

---

## 🚀 Running on Raspberry Pi

```bash
# 1. Install packages (one-time setup)
sudo apt update
sudo apt install -y python3-gpiozero python3-tk python3-opencv python3-picamera2

# 2. Run the application
cd ~/Desktop/pi_led_controller
python3 app.py

# (Or launch with the compatibility shim if preferred:)
libcamerify python3 app.py
```
