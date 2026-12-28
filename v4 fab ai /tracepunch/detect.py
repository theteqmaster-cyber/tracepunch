"""Run the TracePunch model on the Pi camera.

A detection lights the matching LED and is saved with the humidity reading.

  Green  GPIO 17  pin 11  fertiliser_bag
  Blue   GPIO 27  pin 13  pesticide_container
  Red    GPIO 22  pin 15  sprayer
  DHT data GPIO 4 pin 7, power pin 1 (3.3V), ground pin 6

Usage on the Pi:
  python3 detect.py          one photo, saved as detected.jpg
  python3 detect.py --live   window on the Pi monitor, Ctrl+C to quit
"""

import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# SSH has no screen. Point Qt at the Pi desktop so --live opens on the monitor.
os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
os.environ.setdefault("QT_QPA_PLATFORM", "wayland")

import cv2
import numpy as np
from picamera2 import Picamera2

from records import consume_issue, farm, has_open_issue

HERE = Path(__file__).resolve().parent
MODEL = HERE / "best.onnx"
EVIDENCE = HERE / "evidence"
SIZE = 416
DHT_PIN = 4
HOLD_SECONDS = 2.0
NAMES = ["fertiliser_bag", "pesticide_container", "sprayer"]
COLOURS = [(80, 220, 80), (220, 180, 40), (40, 140, 255)]  # BGR
LED_PINS = {0: 17, 1: 27, 2: 22}


def letterbox(image):
    h, w = image.shape[:2]
    scale = min(SIZE / h, SIZE / w)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(image, (nw, nh))
    canvas = np.full((SIZE, SIZE, 3), 114, dtype=np.uint8)
    top, left = (SIZE - nh) // 2, (SIZE - nw) // 2
    canvas[top:top + nh, left:left + nw] = resized
    return canvas, scale, left, top


def decode(output, scale, left, top, shape):
    arr = np.asarray(output)
    pred = arr[0].T if arr.ndim == 3 else arr.T  # (anchors, 7): cx cy w h + 3 class scores
    scores = pred[:, 4:]
    conf = scores.max(axis=1)
    cls = scores.argmax(axis=1)
    keep = conf > 0.45
    pred, conf, cls = pred[keep], conf[keep], cls[keep]
    if len(pred) == 0:
        return []
    cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
    x1 = (cx - bw / 2 - left) / scale
    y1 = (cy - bh / 2 - top) / scale
    x2 = (cx + bw / 2 - left) / scale
    y2 = (cy + bh / 2 - top) / scale
    h, w = shape[:2]
    boxes = np.stack([x1, y1, x2 - x1, y2 - y1], axis=1)
    indices = cv2.dnn.NMSBoxes(boxes.tolist(), conf.tolist(), 0.45, 0.5)
    found = []
    if len(indices) == 0:
        return found
    for i in np.array(indices).reshape(-1):
        xa = int(np.clip(x1[i], 0, w - 1))
        ya = int(np.clip(y1[i], 0, h - 1))
        xb = int(np.clip(x2[i], 0, w - 1))
        yb = int(np.clip(y2[i], 0, h - 1))
        found.append((int(cls[i]), float(conf[i]), xa, ya, xb, yb))
    return found


def draw(image, found):
    for cls, conf, x1, y1, x2, y2 in found:
        colour = COLOURS[cls]
        cv2.rectangle(image, (x1, y1), (x2, y2), colour, 3)
        label = f"{NAMES[cls]} {conf:.2f}"
        cv2.putText(image, label, (x1, max(24, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2)
    return image


class ActivityLights:
    """One LED per activity. Stays lit briefly after the object leaves the frame."""

    def __init__(self):
        from gpiozero import LED

        self.leds = {cls: LED(pin) for cls, pin in LED_PINS.items()}
        self.hold_until = {cls: 0.0 for cls in LED_PINS}
        self.lit = set()

    def update(self, found, verified):
        now = time.time()
        for cls, _conf, *_ in found:
            self.hold_until[cls] = now + HOLD_SECONDS
        lit = {cls for cls, until in self.hold_until.items() if now < until}
        changed = lit != self.lit
        self.lit = lit
        blink_off = int(now * 4) % 2 == 0
        for cls, led in self.leds.items():
            if cls not in lit:
                led.off()
            elif cls in verified:
                led.on()
            elif blink_off:
                led.off()
            else:
                led.on()
        if changed and lit:
            for cls in sorted(lit):
                state = "verified" if cls in verified else "unverified"
                print(state, NAMES[cls], flush=True)
        return lit

    def close(self):
        for led in self.leds.values():
            led.off()
            led.close()


def _decode_dht(bits):
    if len(bits) < 40:
        return None
    data = []
    for i in range(5):
        value = 0
        for bit in bits[i * 8:(i + 1) * 8]:
            value = (value << 1) | bit
        data.append(value)
    if (sum(data[:4]) & 0xFF) != data[4]:
        return None
    humidity = ((data[0] << 8) | data[1]) / 10
    temperature = (((data[2] & 0x7F) << 8) | data[3]) / 10
    if data[2] & 0x80:
        temperature = -temperature
    if not (0 <= humidity <= 100 and -40 <= temperature <= 80):
        humidity = float(data[0])
        temperature = float(data[2])
        if data[2] & 0x80:
            temperature = -temperature
    if 0 <= humidity <= 100 and -40 <= temperature <= 80:
        return humidity, temperature
    return None


def read_dht(pin=DHT_PIN):
    """One DHT11/DHT22 reading. Returns (humidity, temperature) or None."""
    import lgpio

    handle = lgpio.gpiochip_open(0)
    samples = []
    try:
        lgpio.gpio_claim_output(handle, pin, 1)
        lgpio.gpio_write(handle, pin, 0)
        time.sleep(0.018)
        lgpio.gpio_write(handle, pin, 1)
        lgpio.gpio_free(handle, pin)
        lgpio.gpio_claim_input(handle, pin, lgpio.SET_PULL_UP)
        deadline = time.perf_counter() + 0.008
        while time.perf_counter() < deadline:
            samples.append((time.perf_counter_ns(), lgpio.gpio_read(handle, pin)))
    except Exception:
        return None
    finally:
        try:
            lgpio.gpio_free(handle, pin)
        except Exception:
            pass
        lgpio.gpiochip_close(handle)

    if len(samples) < 20:
        return None
    edges = []
    level = samples[0][1]
    start = samples[0][0]
    for stamp, value in samples[1:]:
        if value != level:
            edges.append((level, stamp - start))
            level = value
            start = stamp
    highs = []
    seen = False
    for value, width in edges:
        microseconds = width / 1000
        if not seen:
            if value == 0 and 40 < microseconds < 160:
                seen = True
            continue
        if value == 1 and 10 < microseconds < 140:
            highs.append(1 if microseconds > 50 else 0)
    return _decode_dht(highs)


class Climate:
    def __init__(self):
        self.humidity = None
        self.temperature = None
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop:
            reading = read_dht()
            if reading is not None:
                humidity, temperature = reading
                if (humidity, temperature) != (self.humidity, self.temperature):
                    self.humidity = humidity
                    self.temperature = temperature
                    print(f"humidity {humidity:.0f}%  {temperature:.1f}C", flush=True)
            time.sleep(3)

    def text(self):
        if self.humidity is None:
            return "humidity --"
        return f"humidity {self.humidity:.0f}%  {self.temperature:.0f}C"

    def close(self):
        self._stop = True


def save_evidence(image, found, climate, saved_at):
    now = time.time()
    fresh = []
    for item in found:
        cls = item[0]
        if now - saved_at.get(cls, 0) < 10:
            continue
        saved_at[cls] = now
        fresh.append(item)
    if not fresh:
        return
    EVIDENCE.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = EVIDENCE / "handling.csv"
    if not log.exists():
        log.write_text(
            "time,farm_id,plot_id,crop,activity,product_name,barcode,verified,"
            "humidity_pct,temperature_c,photo\n"
        )
    profile = farm()
    humidity = "" if climate.humidity is None else f"{climate.humidity:.0f}"
    temperature = "" if climate.temperature is None else f"{climate.temperature:.1f}"
    with log.open("a") as handle:
        for cls, conf, *_ in fresh:
            name = NAMES[cls]
            purchase = consume_issue(name)
            verified = "yes" if purchase else "no"
            product = purchase["product_name"] if purchase else ""
            barcode = purchase["barcode"] if purchase else ""
            photo = EVIDENCE / f"{stamp}_{name}.jpg"
            cv2.imwrite(str(photo), image)
            handle.write(
                f"{stamp},{profile['farm_id']},{profile['plot_id']},{profile['crop']},"
                f"{name},{product},{barcode},{verified},{humidity},{temperature},{photo.name}\n"
            )
            print(f"saved {photo.name}  verified {verified}  {climate.text()}", flush=True)


def main():
    live = "--live" in sys.argv
    try:
        lights = ActivityLights()
    except Exception as error:
        lights = None
        print("LEDs unavailable:", error)
    climate = Climate()
    net = cv2.dnn.readNetFromONNX(str(MODEL))
    camera = Picamera2()
    camera.configure(camera.create_preview_configuration(main={"size": (1280, 960), "format": "RGB888"}))
    camera.start()
    time.sleep(1)
    window = "TracePunch"
    saved_at = {}
    if live:
        cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    try:
        while True:
            frame = camera.capture_array()
            blob, scale, left, top = letterbox(frame)
            tensor = blob.transpose(2, 0, 1)[None].astype(np.float32) / 255
            net.setInput(tensor)
            output = net.forward()
            found = decode(output, scale, left, top, frame.shape)
            verified = {cls for cls, *_rest in found if has_open_issue(NAMES[cls])}
            if lights is not None:
                lights.update(found, verified)
            view = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            draw(view, found)
            status = climate.text()
            if found:
                states = ["verified" if cls in verified else "scan first" for cls, *_rest in found]
                status = f"{status}  {states[0]}"
            cv2.putText(view, status, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            save_evidence(view, found, climate, saved_at)
            if not live:
                out = HERE / "detected.jpg"
                cv2.imwrite(str(out), view)
                print("saved", out)
                for item in found:
                    print(NAMES[item[0]], f"{item[1]:.2f}")
                if not found:
                    print("nothing detected")
                time.sleep(HOLD_SECONDS)
                return
            cv2.imshow(window, view)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                return
    finally:
        camera.stop()
        cv2.destroyAllWindows()
        if lights is not None:
            lights.close()
        climate.close()


if __name__ == "__main__":
    main()
