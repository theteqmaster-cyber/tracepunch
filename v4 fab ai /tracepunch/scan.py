"""Scan a barcode on a product the farmer purchased.

Usage on the Pi, after stopping the live camera:
  python3 scan.py pesticide_container
  python3 scan.py fertiliser_bag
  python3 scan.py sprayer

Hold the barcode flat to the camera. Ctrl+C stops the scan.
"""

import os
import sys
import time

os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("QT_QPA_PLATFORM", "wayland")

import cv2
from gpiozero import LED
from picamera2 import Picamera2

from records import activity_name, issue_purchase

LED_PINS = {"fertiliser_bag": 17, "pesticide_container": 27, "sprayer": 22}


def read_codes(frame, qr, bars):
    bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    found = []
    data, _, _ = qr.detectAndDecode(bgr)
    if data and data.strip():
        found.append(data.strip())
    height, width = bgr.shape[:2]
    crop = bgr[height // 6 : height * 5 // 6, width // 6 : width * 5 // 6]
    enlarged = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    for image in (bgr, enlarged):
        info, _kind, _points = bars.detectAndDecode(image)
        if isinstance(info, str) and info.strip():
            found.append(info.strip())
    return bgr, found


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python3 scan.py pesticide_container")
    activity = activity_name(sys.argv[1])
    led = LED(LED_PINS[activity])
    qr = cv2.QRCodeDetector()
    bars = cv2.barcode.BarcodeDetector()
    camera = Picamera2()
    camera.configure(camera.create_preview_configuration(main={"size": (1280, 960), "format": "RGB888"}))
    camera.start()
    time.sleep(1)
    window = "TracePunch scan"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    seen = {}
    print(f"scanning for {activity}. Hold the barcode up to the camera.", flush=True)
    try:
        while True:
            frame = camera.capture_array()
            view, codes = read_codes(frame, qr, bars)
            message = f"scan {activity}"
            for code in codes:
                if time.time() - seen.get(code, 0) < 8:
                    message = f"already scanned {code}"
                    continue
                seen[code] = time.time()
                row, created = issue_purchase(code, activity)
                led.on()
                if created:
                    message = f"issued {row['activity']} {code}"
                    print(message, flush=True)
                else:
                    message = f"already issued {code}"
                    print(message, flush=True)
            cv2.putText(view, message, (16, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            cv2.imshow(window, view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                return
            if codes:
                time.sleep(1.2)
                led.off()
    finally:
        led.off()
        led.close()
        camera.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
