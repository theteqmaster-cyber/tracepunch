#!/usr/bin/env python3
import time
import sys
from gpiozero import LED, DigitalInputDevice

LEDS = [
    ("1. Green (Power / ON)", 17, 11),
    ("2. Blue 1 (Video Feed)", 27, 13),
    ("3. Red 1 (Motion Alert)", 22, 15),
    ("4. Yellow 1 (Water Alert 1)", 23, 16),
    ("5. Yellow 2 (Water Alert 2)", 24, 18),
    ("6. White 1 (Temp Status)", 5, 29),
    ("7. White 2 (Humidity Status)", 6, 31),
    ("8. Red 2 (Fast Flashing Beacon)", 18, 12),
    ("9. Blue 2 (Fast Flashing Beacon)", 16, 36),
]

def main():
    print("========================================================")
    print("  TracePunch 9-LED & Moisture Sensor Diagnostic Tool    ")
    print("========================================================")
    
    # 1. Test Moisture Sensor
    print("")
    print("[STEP 1] Testing Moisture Sensor (GPIO 4 / Physical Pin 7)...")
    sensor = DigitalInputDevice(4, pull_up=False)
    state = "WET / MOISTURE DETECTED (1)" if sensor.value == 1 else "DRY (0)"
    print("  -> Current Sensor State: " + state)
    
    # 2. Sequential LED Walkthrough
    print("")
    print("[STEP 2] Individual LED Walkthrough (1 second each):")
    print("Watch your breadboard to verify each LED lights up in order:")
    
    led_objs = {}
    for name, bcm, phys in LEDS:
        led = LED(bcm)
        led_objs[bcm] = led
        print(f"  [+] Lighting: {name:28s} (GPIO {bcm:2d} / Pin {phys:2d}) ...", end="", flush=True)
        led.on()
        time.sleep(0.9)
        led.off()
        time.sleep(0.15)
        print(" OK")
        
    # 3. All 9 LEDs Flash Test (Power-on Sequence)
    print("")
    print("[STEP 3] Power-On Sequence Simulation:")
    print("  -> Flashing ALL 9 LEDs together 3 times...")
    for i in range(3):
        for led in led_objs.values():
            led.on()
        time.sleep(0.2)
        for led in led_objs.values():
            led.off()
        time.sleep(0.2)
    print("  -> All 9 LEDs flash test complete!")
    
    # 4. Simplified Operational Pattern Test (Running for 8 seconds)
    print("")
    print("[STEP 4] Live Operational Pattern Test (Running for 8 seconds):")
    print("  - Green: Solid ON (Power / No Dim)")
    print("  - Blue 1: Solid ON (Video Feed)")
    print("  - White 1 & 2: Solid ON (Climate Status - No Flashing)")
    print("  - Yellow 1 & 2: Solid ON if Wet, OFF if Dry")
    print("  - Red 2 & Blue 2: Fast Flashing Beacon (No Delays)")
    
    led_objs[17].on()  # Green
    led_objs[27].on()  # Blue 1
    led_objs[5].on()   # White 1
    led_objs[6].on()   # White 2
    
    start = time.time()
    while time.time() - start < 8.0:
        now = time.time()
        # Water sensor live check: Solid ON if wet, OFF if dry
        is_wet = (sensor.value == 1)
        if is_wet:
            led_objs[23].on(); led_objs[24].on()
        else:
            led_objs[23].off(); led_objs[24].off()
            
        # Red 2 & Blue 2: Fast flashing (no delays)
        rb_phase = (now % 0.4) < 0.2
        if rb_phase:
            led_objs[18].on(); led_objs[16].off()
        else:
            led_objs[18].off(); led_objs[16].on()
            
        time.sleep(0.05)
        
    print("")
    print("[COMPLETE] Shutting down all LEDs cleanly.")
    for led in led_objs.values():
        led.off()
        led.close()
    sensor.close()
    print("All GPIO lines released successfully!")

if __name__ == "__main__":
    main()
