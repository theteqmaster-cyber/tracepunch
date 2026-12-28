# ⚡ Raspberry Pi LED Controller

Interactive GUI control center for 3 physical LEDs (Green, Blue, Red) wired to a Raspberry Pi.

---

## 📌 Wiring Map

| Component | Breadboard Connection | Raspberry Pi Header | BCM Pin Name |
| :--- | :--- | :--- | :--- |
| **Ground** | Blue Negative Rail (`-`) | **Pin 9** | `GND` |
| 🟢 **Green LED** | Row 8 (+) & Row 9 (-) -> Resistor -> GND | **Pin 11** | `GPIO 17` |
| 🔵 **Blue LED** | Row 14 (+) & Row 15 (-) -> Resistor -> GND | **Pin 13** | `GPIO 27` |
| 🔴 **Red LED** | Row 20 (+) & Row 21 (-) -> Resistor -> GND | **Pin 15** | `GPIO 22` |

---

## 🚀 App Behaviors & Features

1. **Auto Startup Flash:**
   - When the app starts, all 3 LEDs flash 3 times simultaneously.
   - Then settles into **Ready State**: 🟢 Green ON, 🔵 Blue OFF, 🔴 Red OFF.
2. **Individual Toggles:**
   - **GREEN LED Button:** Toggles Green ON / OFF.
   - **BLUE LED Button:** Toggles Blue ON / OFF.
   - **RED LED Button:** Toggles Red ON / OFF.
   - The UI buttons and dashboard badges change color in real-time.
3. **Standby Mode:**
   - **Button:** `STANDBY MODE`
   - Sets: 🟢 Green OFF, 🔴 Red OFF, 🔵 Blue ON (Solid).
4. **Emergency Mode (Police Strobe):**
   - **Button:** `EMERGENCY MODE`
   - Alternates flashing 🔴 Red and 🔵 Blue rapidly.
5. **All Off Button:**
   - Powers down all LEDs.

---

## 💻 Commands on the Raspberry Pi

### Step 1: Install required libraries
```bash
sudo apt update
sudo apt install -y python3-gpiozero python3-tk
```

### Step 2: Run the application
```bash
python3 app.py
```

---

## 📲 Moving Files via Phone / USB Cable

* **Method 1 (File Transfer / MTP):**
  1. Plug your phone into your PC, copy the `pi_led_controller` folder onto phone internal storage or SD card.
  2. Plug phone into Raspberry Pi via USB cable.
  3. Accept "File Transfer" on phone, open Pi file manager, and copy the folder to `/home/pi/Desktop/`.

* **Method 2 (USB Tethering):**
  1. Enable **USB Tethering** on your phone connected to the PC or Pi.
  2. Transfer files directly over SSH or local network.
