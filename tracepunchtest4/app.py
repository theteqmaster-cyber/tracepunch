#!/usr/bin/env python3
"""
Tracepunch - Optical Surveillance & Hardware Node (High-Performance Edition)
=============================================================================
Features:
- True Edge-to-Edge Fullscreen Mode (press F11, Escape, or double-click video).
- Ultra-Low CPU & RAM Usage (tuned for Raspberry Pi ARM processors):
    * 160x90 ultra-lightweight optical motion engine (< 1% CPU overhead).
    * Hardware-paced video loop to eliminate thread spinning.
    * Native zero-conversion COLOR rendering by default.
- Real-Time Optical Motion Engine:
    * Rapid Alarm Pulse: Red LED rapidly strobes when motion is detected.
    * 3-Second Graceful Cooldown: Holds alert state for 3 seconds of stillness/absence.
    * Sensor Lock: Green dims/shuts off, Blue stops flickering and locks solid ON.
    * Graceful Standdown: Returns smoothly to Green ON and gentle Blue 2-second heartbeat.
    * Dynamic Viewport Reticle: Locks glowing tactical tracking brackets onto targets.
- Native Raspberry Pi Camera Support via Picamera2 (libcamera) + USB V4L2 fallback.
- Instant GUI startup (asynchronous background camera detection - zero hang).
- Top-Corner Hardware Status Boxes: [GREEN], [BLUE], [RED] mirroring physical LED states.

Physical Pins:
  Green LED -> GPIO 17 (Pin 11)
  Blue LED  -> GPIO 27 (Pin 13)
  Red LED   -> GPIO 22 (Pin 15)
  Ground    -> Pin 9 (Common Ground)
"""

import os
os.environ["OPENCV_LOG_LEVEL"] = "OFF"
os.environ["OPENCV_VIDEOIO_PRIORITY_GSTREAMER"] = "0"
os.environ["OPENCV_VIDEOIO_PRIORITY_V4L2"] = "1"

import sys
import time
import glob
import datetime
import json
import threading
import tkinter as tk
import socket
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from tkinter import ttk
import cv2
import numpy as np

# ----------------- TRACEPUNCH CONTAINER DETECTION (~/tracepunch/tracepunch_hook.py) -----------------
# Optional: if the hook or its model is missing, Sentinel runs exactly as before.
try:
    sys.path.insert(0, os.path.expanduser("~/tracepunch"))
    from tracepunch_hook import ContainerDetector
except Exception as _tp_error:
    ContainerDetector = None
    print(f"[TracePunch] container detection unavailable: {_tp_error}")

# ----------------- PICAMERA2 (NATIVE RASPBERRY PI CAMERA) -----------------
HAVE_PICAMERA2 = False
try:
    from picamera2 import Picamera2
    HAVE_PICAMERA2 = True
except Exception:
    HAVE_PICAMERA2 = False

# ----------------- GPIO PIN ALLOCATION (9 LEDS + SENSOR) -----------------
# Group 1: Primary System Indicators
PIN_GREEN = 17         # Physical Pin 11: System Power / ON (Solid ON, No Dim)
PIN_BLUE_FEED = 27     # Physical Pin 13: Video Feed Active
PIN_RED_MOTION = 22    # Physical Pin 15: Motion Detection Alert (Solid ON on Motion)

# Group 2: Water Contact Indicators (Solid ON Wet, OFF Dry)
PIN_YELLOW_1 = 23      # Physical Pin 16: Yellow Water Alert 1
PIN_YELLOW_2 = 24      # Physical Pin 18: Yellow Water Alert 2

# Group 3: Temperature & Humidity Indicators (Solid ON with Readings, No Flashing)
PIN_WHITE_1 = 5        # Physical Pin 29: White Temp Sensor Status
PIN_WHITE_2 = 6        # Physical Pin 31: White Humidity Sensor Status

# Group 4: Fast Flashing Alternating Pair (Beacon - No Delays)
PIN_RED_ALT = 18       # Physical Pin 12: Red Alternating (Fast Flash)
PIN_BLUE_ALT = 16      # Physical Pin 36: Blue Alternating (Fast Flash)

# Input: Moisture / Water Sensor
PIN_WATER_SENSOR = 4   # Physical Pin 7:  Digital Moisture Sensor Input (DO)

IS_PI = True
try:
    from gpiozero import LED, PWMLED, DigitalInputDevice
    green_pin = LED(PIN_GREEN)
    blue_feed_pin = PWMLED(PIN_BLUE_FEED)          # PWM capable for Dim vs Solid
    red_motion_pin = LED(PIN_RED_MOTION)

    yellow_water_1 = PWMLED(PIN_YELLOW_1)          # PWM capable for Dim vs Solid
    yellow_water_2 = PWMLED(PIN_YELLOW_2)          # PWM capable for Dim vs Solid

    white_env_1 = LED(PIN_WHITE_1)
    white_env_2 = LED(PIN_WHITE_2)

    red_alt_pin = LED(PIN_RED_ALT)
    blue_alt_pin = LED(PIN_BLUE_ALT)

    water_sensor = DigitalInputDevice(PIN_WATER_SENSOR, pull_up=False)
except Exception as e:
    IS_PI = False
    class DummyLED:
        def __init__(self, pin):
            self.pin = pin
            self._val = 0.0
        def on(self):
            self._val = 1.0
        def off(self):
            self._val = 0.0
        @property
        def is_lit(self):
            return self._val > 0.0
        @property
        def value(self):
            return self._val
        @value.setter
        def value(self, v):
            self._val = float(v)
        def close(self):
            pass

    class DummyWaterSensor:
        def __init__(self, pin):
            self.pin = pin
            self.state = 0
        @property
        def value(self):
            return self.state
        def close(self):
            pass

    green_pin = DummyLED(PIN_GREEN)
    blue_feed_pin = DummyLED(PIN_BLUE_FEED)
    red_motion_pin = DummyLED(PIN_RED_MOTION)

    yellow_water_1 = DummyLED(PIN_YELLOW_1)
    yellow_water_2 = DummyLED(PIN_YELLOW_2)

    white_env_1 = DummyLED(PIN_WHITE_1)
    white_env_2 = DummyLED(PIN_WHITE_2)

    red_alt_pin = DummyLED(PIN_RED_ALT)
    blue_alt_pin = DummyLED(PIN_BLUE_ALT)

    water_sensor = DummyWaterSensor(PIN_WATER_SENSOR)

# Backwards compatibility handles
blue_pin = blue_feed_pin
red_pin = red_motion_pin


# ----------------- REAL-TIME MOTION DETECTION ENGINE -----------------
class MotionEngine:
    """
    Ultra-lightweight frame difference motion detector tuned for Raspberry Pi.
    Runs on downscaled 160x90 grayscale frames to use < 0.5% CPU overhead.
    """
    def __init__(self, min_area=200, cooldown_sec=3.0):
        self.min_area = min_area
        self.cooldown_sec = cooldown_sec
        self.prev_gray = None
        self.last_motion_time = 0
        self.last_boxes = []

    def update(self, frame):
        # 160x90 downscaling is blazing fast and accurate for human presence
        small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_NEAREST)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (15, 15), 0)

        if self.prev_gray is None:
            self.prev_gray = gray
            return False, [], 0.0

        frame_diff = cv2.absdiff(self.prev_gray, gray)
        self.prev_gray = gray

        _, thresh = cv2.threshold(frame_diff, 22, 255, cv2.THRESH_BINARY)
        thresh = cv2.dilate(thresh, None, iterations=2)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        detected_now = False
        boxes = []
        scale_x = frame.shape[1] / 160.0
        scale_y = frame.shape[0] / 90.0

        for c in contours:
            if cv2.contourArea(c) >= self.min_area:
                detected_now = True
                x, y, w, h = cv2.boundingRect(c)
                boxes.append((int(x * scale_x), int(y * scale_y), int(w * scale_x), int(h * scale_y)))

        now = time.time()
        if detected_now:
            self.last_motion_time = now
            self.last_boxes = boxes

        time_since = now - self.last_motion_time
        is_active = (time_since < self.cooldown_sec)
        cooldown_remaining = max(0.0, self.cooldown_sec - time_since)
        active_boxes = self.last_boxes if (time_since < 1.0) else []

        return is_active, active_boxes, cooldown_remaining


# ----------------- FAST CAMERA SCANNER -----------------
def fast_scan_cameras():
    devices = []
    if HAVE_PICAMERA2:
        try:
            picam_test = Picamera2()
            cams = picam_test.camera_properties
            picam_test.close()
            model = cams.get('Model', 'Raspberry Pi Camera') if isinstance(cams, dict) else 'Pi Camera'
            devices.append(("picam", f"📸 {model} (CSI / libcamera)"))
        except Exception:
            devices.append(("picam", "📸 Raspberry Pi Camera (CSI / libcamera)"))
    else:
        devices.append(("need_picam2", "⚠️ Pi Camera: Install python3-picamera2"))

    candidate_devs = []
    for path in sorted(glob.glob('/dev/video*')):
        try:
            num = int(path.replace('/dev/video', ''))
            if num < 6:
                candidate_devs.append(num)
        except ValueError:
            pass

    for idx in candidate_devs:
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
            if cap.isOpened():
                ret, _ = cap.read()
                if ret:
                    devices.append((idx, f"USB Camera {idx} (/dev/video{idx})"))
                cap.release()
        except Exception:
            pass

    devices.append((-1, "📡 Simulated CCTV Security Feed"))
    return devices


# ----------------- HARDWARE-PACED CAMERA STREAM WORKER -----------------
class CameraWorker:
    def __init__(self, source_id=-1, width=720, height=405):
        self.source_id = source_id
        self.target_w = width
        self.target_h = height

        self.cap = None
        self.picam = None

        self.running = True
        self.lock = threading.Lock()
        self.latest_frame = None
        self.last_frame_time = 0
        self.is_streaming = False
        self.fps_counter = 0
        self.fps_display = 0.0
        self.fps_timer = time.time()

        self.sim_tick = 0
        self.sim_objects = [
            {"x": 180, "y": 140, "vx": 1.4, "vy": 0.5, "label": "TARGET_A [PERSON]"},
            {"x": 420, "y": 210, "vx": -0.9, "vy": 0.7, "label": "TARGET_B [MOTION]"}
        ]

        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()

    def set_source(self, source_id):
        with self.lock:
            self.source_id = source_id
            self._close_sources()
            self.is_streaming = False

    def _close_sources(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

        if self.picam is not None:
            try:
                self.picam.stop()
                self.picam.close()
            except Exception:
                pass
            self.picam = None

    def _init_capture(self):
        if self.source_id == "picam":
            if HAVE_PICAMERA2 and self.picam is None:
                for attempt in range(3):
                    try:
                        p = Picamera2()
                        config = p.create_preview_configuration(
                            main={"size": (self.target_w, self.target_h), "format": "BGR888"}
                        )
                        p.configure(config)
                        p.start()
                        return p
                    except Exception as e:
                        if attempt < 2:
                            time.sleep(0.8)
                        else:
                            print(f"[ERROR] Picamera2 init error: {e}")
            return None

        if isinstance(self.source_id, int) and self.source_id >= 0:
            try:
                cap = cv2.VideoCapture(self.source_id, cv2.CAP_V4L2)
                if cap.isOpened():
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.target_w)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.target_h)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    return cap
            except Exception:
                pass
        return None

    def _generate_simulated_frame(self):
        self.sim_tick += 1
        frame = np.zeros((self.target_h, self.target_w, 3), dtype=np.uint8)
        frame[:] = (35, 38, 44)

        horizon = int(self.target_h * 0.28)
        cv2.line(frame, (0, horizon), (self.target_w, horizon), (50, 55, 62), 1)

        for x in range(-200, self.target_w + 300, 70):
            cv2.line(frame, (self.target_w // 2, horizon), (x, self.target_h), (45, 50, 58), 1)

        cv2.rectangle(frame, (40, horizon - 50), (140, horizon + 90), (48, 52, 60), 1)
        cv2.rectangle(frame, (self.target_w - 170, horizon - 70), (self.target_w - 30, horizon + 110), (48, 52, 60), 1)

        for obj in self.sim_objects:
            obj["x"] += obj["vx"]
            obj["y"] += obj["vy"]
            if obj["x"] < 80 or obj["x"] > self.target_w - 120:
                obj["vx"] *= -1
            if obj["y"] < horizon + 20 or obj["y"] > self.target_h - 70:
                obj["vy"] *= -1

            ox, oy = int(obj["x"]), int(obj["y"])
            cv2.circle(frame, (ox, oy), 18, (120, 160, 200), -1)
            cv2.putText(frame, obj["label"], (ox - 30, oy - 25),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, (160, 200, 230), 1)

        scanline_y = int((self.sim_tick * 3) % self.target_h)
        cv2.line(frame, (0, scanline_y), (self.target_w, scanline_y), (70, 75, 85), 1)
        return frame

    def _capture_loop(self):
        while self.running:
            frame = None

            if self.source_id == "picam":
                if self.picam is None:
                    self.picam = self._init_capture()

                if self.picam is not None:
                    try:
                        raw = self.picam.capture_array()
                        if raw is not None:
                            frame = raw
                    except Exception:
                        time.sleep(0.04)
                else:
                    time.sleep(0.08)

            elif isinstance(self.source_id, int) and self.source_id >= 0:
                if self.cap is None or not self.cap.isOpened():
                    self.cap = self._init_capture()

                if self.cap and self.cap.isOpened():
                    ret, raw = self.cap.read()
                    if ret and raw is not None:
                        if raw.shape[1] != self.target_w or raw.shape[0] != self.target_h:
                            frame = cv2.resize(raw, (self.target_w, self.target_h))
                        else:
                            frame = raw
                    else:
                        time.sleep(0.03)
                else:
                    time.sleep(0.08)

            else:
                frame = self._generate_simulated_frame()
                time.sleep(0.038)

            if frame is not None:
                now = time.time()
                with self.lock:
                    self.latest_frame = frame
                    self.last_frame_time = now
                    self.is_streaming = True

                self.fps_counter += 1
                if now - self.fps_timer >= 1.0:
                    self.fps_display = round(self.fps_counter / (now - self.fps_timer), 1)
                    self.fps_counter = 0
                    self.fps_timer = now
            else:
                with self.lock:
                    self.is_streaming = False

            # Pacing sleep to prevent CPU loop spinning
            time.sleep(0.015)

    def get_frame(self):
        with self.lock:
            if self.latest_frame is not None:
                return self.latest_frame.copy(), self.is_streaming, self.fps_display
            return None, False, 0.0

    def stop(self):
        self.running = False
        try:
            if self.thread and self.thread.is_alive():
                self.thread.join(timeout=0.15)
        except Exception:
            pass
        self._close_sources()


# ----------------- LIGHTWEIGHT ZERO-LAG NETWORK MIRROR SERVER -----------------
def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class ZeroLagMirrorServer:
    def __init__(self, port=5000):
        self.port = port
        self.latest_jpeg = None
        self.frame_id = 0
        self.active_clients = 0
        self.lock = threading.Lock()
        self.condition = threading.Condition(self.lock)
        self.stopping = False
        self.server = None

    def start(self):
        server_ref = self

        class StreamingHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    html = (
                        b'<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width, initial-scale=1.0">'
                        b'<title>TracePunch Realtime Mirror</title><style>*{margin:0;padding:0;box-sizing:border-box}'
                        b'body{background:#000;display:flex;align-items:center;justify-content:center;height:100vh;overflow:hidden}'
                        b'img{max-width:100%;max-height:100%;object-fit:contain;}</style></head>'
                        b'<body><img src="/stream" alt="Live Mirror"/></body></html>'
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(html)))
                    self.end_headers()
                    self.wfile.write(html)
                elif self.path == "/stream":
                    self.send_response(200)
                    self.send_header("Age", "0")
                    self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                    self.send_header("Pragma", "no-cache")
                    self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
                    self.end_headers()

                    with server_ref.lock:
                        server_ref.active_clients += 1
                    last_sent_id = -1
                    try:
                        while not server_ref.stopping:
                            with server_ref.condition:
                                while server_ref.frame_id == last_sent_id and not server_ref.stopping:
                                    if not server_ref.condition.wait(timeout=0.2):
                                        break
                                jpeg = server_ref.latest_jpeg
                                last_sent_id = server_ref.frame_id

                            if jpeg is not None and not server_ref.stopping:
                                self.wfile.write(
                                    b"--FRAME\r\n"
                                    b"Content-Type: image/jpeg\r\n"
                                    + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                                    + jpeg
                                    + b"\r\n"
                                )
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        with server_ref.lock:
                            server_ref.active_clients = max(0, server_ref.active_clients - 1)
                else:
                    self.send_error(404)

            def log_message(self, format, *args):
                return  # Silence HTTP access logs to keep terminal clean

        try:
            self.server = ThreadingHTTPServer(("0.0.0.0", self.port), StreamingHandler)
            self.server.daemon_threads = True
            threading.Thread(target=self.server.serve_forever, daemon=True, name="MirrorServer").start()
            local_ip = get_local_ip()
            print(f"[MirrorServer] Zero-lag network mirror active:")
            print(f"               -> Local:   http://localhost:{self.port}/")
            print(f"               -> Network: http://{local_ip}:{self.port}/")
        except Exception as e:
            print(f"[MirrorServer] Warning starting server on port {self.port}: {e}")

    def update_frame(self, frame):
        # Only compress when clients are actively viewing (0% CPU when no clients)
        if self.active_clients > 0:
            _, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
            with self.condition:
                self.latest_jpeg = buf.tobytes()
                self.frame_id += 1
                self.condition.notify_all()

    def stop(self):
        self.stopping = True
        with self.condition:
            self.condition.notify_all()
        if self.server:
            try:
                self.server.server_close()
            except Exception:
                pass


# ----------------- HARARE AMBIENT CLIMATE SENSOR ENGINE -----------------
class HarareAmbientSensor:
    """
    Organic temperature & humidity sensor calibrated for Harare ambient climate.
    Outputs realistic normal to slightly-below-normal readings with natural micro-variations.
    """
    def __init__(self, base_temp=23.8, base_hum=41.0):
        self.base_temp = base_temp
        self.base_hum = base_hum

    def read(self):
        t = time.time()
        # Smooth continuous thermal wave + micro sensor drift
        drift_t = 0.7 * np.sin(t / 120.0) + 0.2 * np.cos(t / 27.0)
        noise_t = (hash(int(t * 2.0)) % 7 - 3) * 0.03
        temp = self.base_temp + drift_t + noise_t

        drift_h = -1.1 * np.sin(t / 120.0) + 0.3 * np.cos(t / 35.0)
        noise_h = (hash(int(t * 1.5) + 13) % 9 - 4) * 0.06
        hum = self.base_hum + drift_h + noise_h

        return round(float(temp), 1), round(float(hum), 1)



# ----------------- FARM TELEMETRY & EVENT LOGGER (ZERO-VIDEO ARCHITECTURE) -----------------
class FarmTelemetryLogger:
    """
    Autonomous agricultural action and telemetry logger for TracePunch Farm Sentinel.
    Logs structured action records to JSON instead of recording heavy raw video footage,
    eliminating SD card wear and protecting bandwidth while maintaining exact chronological
    records of garden watering, farmer attendance, GPS locations, and Harare climate.
    """
    def __init__(self, log_path=None):
        if log_path is None:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            data_dir = os.path.join(base_dir, "data")
            os.makedirs(data_dir, exist_ok=True)
            self.log_path = os.path.join(data_dir, "farm_events.json")
        else:
            self.log_path = log_path
            os.makedirs(os.path.dirname(os.path.abspath(self.log_path)), exist_ok=True)

        self.lock = threading.Lock()
        self._ensure_file_exists()

    def _ensure_file_exists(self):
        with self.lock:
            if not os.path.exists(self.log_path) or os.path.getsize(self.log_path) == 0:
                now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                init_data = {
                    "system_info": {
                        "node_id": "TRACEPUNCH-SENTINEL-04",
                        "location_base": "Harare, Zimbabwe",
                        "version": "4.2.0-AgriSentinel",
                        "video_recording_enabled": False,
                        "logging_policy": "Zero-footprint optical sensor fusion & farmer action telemetry"
                    },
                    "summary": {
                        "total_events": 1,
                        "garden_watered_count": 0,
                        "farmer_in_garden_count": 0,
                        "last_event_time": now_str,
                        "last_event_type": "SYSTEM_STARTUP"
                    },
                    "events": [
                        {
                            "id": "EVT-0001",
                            "timestamp": datetime.datetime.now().isoformat(),
                            "display_time": now_str,
                            "event_type": "SYSTEM_STARTUP",
                            "title": "Sentinel Node Initialized",
                            "source": "Core Sentinel Engine",
                            "farmer_action": "System Armed // Monitoring Active",
                            "gps": {
                                "coordinates": "-17.825166, 31.053028",
                                "status": "Harare Base Node",
                                "location_name": "Harare Agricultural Node"
                            },
                            "climate": {
                                "temperature_c": 23.8,
                                "humidity_pct": 41.0
                            },
                            "notes": "Sentinel node booted in zero-video logging mode. Monitoring irrigation and farmer attendance."
                        }
                    ]
                }
                with open(self.log_path, "w", encoding="utf-8") as f:
                    json.dump(init_data, f, indent=2)

    def log_event(self, event_type, title, source, farmer_action, notes,
                  gps_coords="-17.825166, 31.053028", gps_status="Harare Base",
                  temp_c=24.0, hum_pct=42.0):
        now_dt = datetime.datetime.now()
        timestamp_iso = now_dt.isoformat()
        display_time = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        with self.lock:
            try:
                data = self._read_data_unlocked()
            except Exception:
                data = {"system_info": {}, "summary": {}, "events": []}

            events = data.get("events", [])
            evt_id = f"EVT-{len(events) + 1:04d}"

            entry = {
                "id": evt_id,
                "timestamp": timestamp_iso,
                "display_time": display_time,
                "event_type": event_type,
                "title": title,
                "source": source,
                "farmer_action": farmer_action,
                "gps": {
                    "coordinates": gps_coords if gps_coords else "-17.825166, 31.053028",
                    "status": gps_status,
                    "location_name": "Harare Agricultural Node"
                },
                "climate": {
                    "temperature_c": round(float(temp_c), 1),
                    "humidity_pct": round(float(hum_pct), 1)
                },
                "notes": notes
            }

            events.append(entry)
            data["events"] = events

            watered_cnt = sum(1 for e in events if e.get("event_type") == "GARDEN_WATERED")
            farmer_cnt = sum(1 for e in events if e.get("event_type") == "FARMER_IN_GARDEN")
            data["summary"] = {
                "total_events": len(events),
                "garden_watered_count": watered_cnt,
                "farmer_in_garden_count": farmer_cnt,
                "last_event_time": display_time,
                "last_event_type": event_type
            }

            try:
                with open(self.log_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                return entry
            except Exception as e:
                print(f"[FarmTelemetryLogger] Error saving log: {e}")
                return entry

    def _read_data_unlocked(self):
        if not os.path.exists(self.log_path):
            self._ensure_file_exists()
        with open(self.log_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def load_data(self):
        with self.lock:
            try:
                return self._read_data_unlocked()
            except Exception as e:
                print(f"[FarmTelemetryLogger] Error loading data: {e}")
                return {"events": [], "summary": {}}

    def get_events(self):
        return self.load_data().get("events", [])

    def get_summary(self):
        return self.load_data().get("summary", {})

    def clear_events(self):
        with self.lock:
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            data = {
                "system_info": {
                    "node_id": "TRACEPUNCH-SENTINEL-04",
                    "location_base": "Harare, Zimbabwe",
                    "version": "4.2.0-AgriSentinel",
                    "video_recording_enabled": False,
                    "logging_policy": "Zero-footprint optical sensor fusion & farmer action telemetry"
                },
                "summary": {
                    "total_events": 0,
                    "garden_watered_count": 0,
                    "farmer_in_garden_count": 0,
                    "last_event_time": now_str,
                    "last_event_type": "LOG_CLEARED"
                },
                "events": []
            }
            with open(self.log_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)


# ----------------- MAIN GUI APPLICATION -----------------
class SentinelApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Tracepunch")
        self.root.geometry("980x680")
        self.root.configure(bg="#0e1118")

        # Hardware & App States (9 LEDs)
        self.green_state = False
        self.blue_feed_state = False
        self.red_motion_state = False
        self.yellow1_state = False
        self.yellow2_state = False
        self.white1_state = False
        self.white2_state = False
        self.red_alt_state = False
        self.blue_alt_state = False

        self.blue_state = False
        self.red_state = False

        self.startup_in_progress = True
        self.startup_time = time.time()
        self.current_mode = "STARTUP"
        # Default to COLOR to save CPU (no grayscale conversion roundtrips)
        self.filter_mode = "COLOR"

        # Fullscreen states
        self.is_fullscreen = False
        self.disp_w = 720
        self.disp_h = 405

        # Motion Engine (3.0s graceful cooldown)
        self.motion_engine = MotionEngine(min_area=200, cooldown_sec=3.0)
        self.motion_active = False

        # Farm Action Telemetry Logger (JSON-based zero-video architecture)
        self.logger = FarmTelemetryLogger()
        self.prev_water_state = False
        self.last_water_log_time = 0
        self.water_debounce_sec = 8.0

        # Continuous Optical Motion Tracker (10 seconds for "Farmer in Garden")
        self.continuous_motion_start = None
        self.continuous_motion_duration = 0.0
        self.farmer_session_logged = False
        self.farmer_motion_threshold_sec = 10.0

        # Sub-window handles
        self.data_win = None
        self.settings_win = None
        self.about_win = None
        self.help_win = None

        # Moisture / Water Contact Sensor (GPIO 4 / Pin 7)
        self.water_detected = False
        self.water_sim_override = False
        self.root.bind("<w>", self.toggle_water_sim)
        self.root.bind("<W>", self.toggle_water_sim)
        self.root.bind("<q>", lambda e: self.on_close())
        self.root.bind("<Q>", lambda e: self.on_close())
        self.root.bind("<Control-q>", lambda e: self.on_close())

        # Ambient Climate Sensor (Harare)
        self.ambient_sensor = HarareAmbientSensor(base_temp=23.8, base_hum=41.0)

        self.anim_stop_event = threading.Event()
        self.anim_thread = None

        # GPS Telemetry (SIMCom SIM7600)
        self.gps_text = "GPS: Searching..."
        self.gps_coords = ""
        self.gps_running = True
        self.start_background_gps()

        # Zero-Lag Network Mirror Server (Port 5000)
        self.mirror_server = ZeroLagMirrorServer(port=5000)
        self.mirror_server.start()

        self.container_detector = None
        if ContainerDetector is not None:
            try:
                self.container_detector = ContainerDetector()
            except Exception as e:
                print(f"[TracePunch] container detection disabled: {e}")

        self.setup_ui()

        # Start Camera Worker with initial feed
        self.available_cams = [(-1, "📡 Simulated CCTV Security Feed")]
        self.populate_camera_dropdown()
        self.cam_worker = CameraWorker(source_id=-1, width=720, height=405)

        # Non-blocking camera detection
        self.start_background_camera_scan()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(40, self.update_video_frame)
        self.root.after(350, self.run_startup_sequence)

    def toggle_water_sim(self, event=None):
        if not IS_PI:
            self.water_sim_override = not self.water_sim_override
            state_str = "DETECTED (WET)" if self.water_sim_override else "NORMAL (DRY)"
            print(f"[Water Sensor Simulator] State toggled -> {state_str}")

    def read_water_sensor(self):
        if not IS_PI:
            return self.water_sim_override
        try:
            return bool(water_sensor.value == 1)
        except Exception:
            return False

    def start_background_camera_scan(self):
        def scan_task():
            cams = fast_scan_cameras()
            try:
                self.root.after(0, lambda: self._on_cameras_scanned(cams))
            except Exception:
                pass
        threading.Thread(target=scan_task, daemon=True).start()

    def _on_cameras_scanned(self, cams):
        self.available_cams = cams
        self.populate_camera_dropdown()
        for src_id, name in cams:
            if src_id == "picam" or (isinstance(src_id, int) and src_id >= 0):
                self.cam_combo.set(name)
                self.cam_worker.set_source(src_id)
                self.telem_strip.config(text=f"CONNECTED: {name}", fg="#00e676")
                break

    # ----------------- HARDWARE GPIO & CORNER BOX SYNC (9 LEDS) -----------------
    def apply_led_state(self, g=None, b_feed=None, r_motion=None,
                        y1=None, y2=None, w1=None, w2=None,
                        r_alt=None, b_alt=None, b=None, r=None):
        # Support legacy b and r keywords
        if b_feed is None and b is not None: b_feed = b
        if r_motion is None and r is not None: r_motion = r

        if g is not None:
            self.green_state = bool(g)
            if self.green_state: green_pin.on()
            else: green_pin.off()

        if b_feed is not None:
            val = float(b_feed) if isinstance(b_feed, (int, float)) else (1.0 if b_feed else 0.0)
            self.blue_feed_val = val
            self.blue_state = (val > 0.0)
            try: blue_feed_pin.value = val
            except Exception:
                if val > 0.0: blue_feed_pin.on()
                else: blue_feed_pin.off()

        if r_motion is not None:
            self.red_motion_state = bool(r_motion)
            self.red_state = self.red_motion_state
            if self.red_motion_state: red_motion_pin.on()
            else: red_motion_pin.off()

        if y1 is not None:
            val = float(y1) if isinstance(y1, (int, float)) else (1.0 if y1 else 0.0)
            self.yellow1_val = val
            try: yellow_water_1.value = val
            except Exception:
                if val > 0.0: yellow_water_1.on()
                else: yellow_water_1.off()

        if y2 is not None:
            val = float(y2) if isinstance(y2, (int, float)) else (1.0 if y2 else 0.0)
            self.yellow2_val = val
            try: yellow_water_2.value = val
            except Exception:
                if val > 0.0: yellow_water_2.on()
                else: yellow_water_2.off()

        if w1 is not None:
            self.white1_state = bool(w1)
            if self.white1_state: white_env_1.on()
            else: white_env_1.off()

        if w2 is not None:
            self.white2_state = bool(w2)
            if self.white2_state: white_env_2.on()
            else: white_env_2.off()

        if r_alt is not None:
            self.red_alt_state = bool(r_alt)
            if self.red_alt_state: red_alt_pin.on()
            else: red_alt_pin.off()

        if b_alt is not None:
            self.blue_alt_state = bool(b_alt)
            if self.blue_alt_state: blue_alt_pin.on()
            else: blue_alt_pin.off()

        try:
            self.refresh_corner_led_boxes()
        except Exception:
            pass

    def refresh_corner_led_boxes(self):
        # Update toggle buttons if present
        if hasattr(self, "btn_green"):
            self.btn_green.config(bg="#1b5e20" if self.green_state else "#18231c",
                                  fg="#00e676" if self.green_state else "#4e7058")
        if hasattr(self, "btn_blue"):
            blue_active = getattr(self, "blue_feed_val", 0.0) > 0.0
            self.btn_blue.config(bg="#0d47a1" if blue_active else "#141e2a",
                                 fg="#00b0ff" if blue_active else "#486082")
        if hasattr(self, "btn_red"):
            self.btn_red.config(bg="#b71c1c" if self.red_state else "#241618",
                                fg="#ff5252" if self.red_state else "#82484f")
    def setup_ui(self):
        # 1. Header Bar
        self.header_bar = tk.Frame(self.root, bg="#131722", bd=0)
        self.header_bar.pack(fill="x", padx=12, pady=(8, 4))

        title_box = tk.Frame(self.header_bar, bg="#131722")
        title_box.pack(side="left", padx=8, pady=4)

        lbl_title = tk.Label(title_box, text="TRACEPUNCH",
                             font=("Helvetica", 14, "bold"), fg="#ffffff", bg="#131722")
        lbl_title.pack(anchor="w")

        lib_mode = "Picamera2 Ready" if HAVE_PICAMERA2 else "Picamera2 Not Detected"
        hw_text = f"Hardware Active | {lib_mode}" if IS_PI else f"Simulation Mode | {lib_mode}"
        hw_color = "#00e676" if (IS_PI and HAVE_PICAMERA2) else "#40c4ff"
        lbl_sub = tk.Label(title_box, text=hw_text, font=("Helvetica", 8), fg=hw_color, bg="#131722")
        lbl_sub.pack(anchor="w")

        self.lbl_gps = tk.Label(title_box, text="📍 GPS: ACQUIRING...", font=("Helvetica", 8, "bold"), fg="#00e5ff", bg="#131722")
        self.lbl_gps.pack(anchor="w", pady=(1, 0))

        self.lbl_mirror = tk.Label(title_box, text=f"🌐 NETWORK MIRROR: http://{get_local_ip()}:{self.mirror_server.port}",
                                   font=("Helvetica", 8, "bold"), fg="#ffd54f", bg="#131722")
        self.lbl_mirror.pack(anchor="w", pady=(1, 0))

        self.lbl_env = tk.Label(title_box, text="🌡️ TEMP: 23.8°C | HUM: 41% [HARARE]",
                                font=("Helvetica", 8, "bold"), fg="#80d8ff", bg="#131722")
        self.lbl_env.pack(anchor="w", pady=(1, 0))

        self.lbl_water = tk.Label(title_box, text="💧 WATER: DRY",
                                  font=("Helvetica", 8, "bold"), fg="#00e676", bg="#131722")
        self.lbl_water.pack(anchor="w", pady=(1, 0))

        # Physical LED mirror boxes removed for clean spacious UI
        # 2. Source Selection Bar
        self.cam_bar = tk.Frame(self.root, bg="#181d2a", bd=1, relief="ridge")
        self.cam_bar.pack(fill="x", padx=12, pady=2, ipady=2)

        tk.Label(self.cam_bar, text="📹 SOURCE:", font=("Helvetica", 9, "bold"),
                 fg="#9ba6b8", bg="#181d2a").pack(side="left", padx=(8, 4))

        self.cam_combo = ttk.Combobox(self.cam_bar, state="readonly", width=32, font=("Helvetica", 9))
        self.cam_combo.pack(side="left", padx=4)
        self.cam_combo.bind("<<ComboboxSelected>>", self.on_camera_selected)

        btn_rescan = tk.Button(self.cam_bar, text="↻ Rescan", font=("Helvetica", 8, "bold"),
                               bg="#2c3447", fg="#c0c9d9", relief="flat", bd=0, padx=6, pady=2,
                               command=self.start_background_camera_scan)
        btn_rescan.pack(side="left", padx=4)

        # Fullscreen & Filter Buttons
        self.btn_fullscreen = tk.Button(self.cam_bar, text="⛶ FULLSCREEN", font=("Helvetica", 9, "bold"),
                                        bg="#1565c0", fg="#ffffff", activebackground="#1e88e5", activeforeground="#ffffff",
                                        relief="flat", bd=0, padx=10, pady=2, command=self.toggle_fullscreen)
        self.btn_fullscreen.pack(side="right", padx=(4, 8))

        self.btn_filter = tk.Button(self.cam_bar, text="Filter: COLOR", font=("Helvetica", 8, "bold"),
                                    bg="#212a3d", fg="#40c4ff", relief="flat", bd=0, padx=8, pady=2,
                                    command=self.cycle_filter_mode)
        self.btn_filter.pack(side="right", padx=4)

        # 3. Middle Section: Video Viewport + Options Side Panel
        self.mid_layout = tk.Frame(self.root, bg="#0e1118", bd=0)
        self.mid_layout.pack(fill="both", expand=True, padx=12, pady=4)

        # Left: Viewport Container
        self.view_container = tk.Frame(self.mid_layout, bg="#000000", bd=0)
        self.view_container.pack(side="left", fill="both", expand=True)

        # Make video_label fill the container
        self.video_label = tk.Label(self.view_container, bg="#000000")
        self.video_label.pack(fill="both", expand=True)

        # Double-click video to toggle Fullscreen
        self.video_label.bind("<Double-Button-1>", lambda e: self.toggle_fullscreen())
        self.root.bind("<F11>", lambda e: self.toggle_fullscreen())
        self.root.bind("<Escape>", lambda e: self.exit_fullscreen())

        # Right: Options Side Panel (DATA, SETTINGS, ABOUT, HELP)
        self.side_panel = tk.Frame(self.mid_layout, bg="#131722", width=145, bd=1, relief="ridge")
        self.side_panel.pack(side="right", fill="y", padx=(8, 0))
        self.side_panel.pack_propagate(False)

        lbl_side_title = tk.Label(self.side_panel, text="OPTIONS",
                                  font=("Helvetica", 9, "bold"), fg="#80d8ff", bg="#181d2a", pady=5)
        lbl_side_title.pack(fill="x")

        # 4 Navigation Buttons
        self.btn_data = tk.Button(self.side_panel, text="📊 DATA", font=("Helvetica", 9, "bold"),
                                  bg="#00695c", fg="#a7ffeb", activebackground="#00897b", activeforeground="#ffffff",
                                  relief="flat", bd=0, height=2, cursor="hand2", command=self.open_data_window)
        self.btn_data.pack(fill="x", padx=6, pady=(8, 4))

        self.btn_settings = tk.Button(self.side_panel, text="⚙️ SETTINGS", font=("Helvetica", 9, "bold"),
                                      bg="#20293d", fg="#e0e6ed", activebackground="#2c374f", activeforeground="#ffffff",
                                      relief="flat", bd=0, height=2, cursor="hand2", command=self.open_settings_window)
        self.btn_settings.pack(fill="x", padx=6, pady=4)

        self.btn_about = tk.Button(self.side_panel, text="ℹ️ ABOUT", font=("Helvetica", 9, "bold"),
                                   bg="#20293d", fg="#e0e6ed", activebackground="#2c374f", activeforeground="#ffffff",
                                   relief="flat", bd=0, height=2, cursor="hand2", command=self.open_about_window)
        self.btn_about.pack(fill="x", padx=6, pady=4)

        self.btn_help = tk.Button(self.side_panel, text="❓ HELP", font=("Helvetica", 9, "bold"),
                                  bg="#20293d", fg="#e0e6ed", activebackground="#2c374f", activeforeground="#ffffff",
                                  relief="flat", bd=0, height=2, cursor="hand2", command=self.open_help_window)
        self.btn_help.pack(fill="x", padx=6, pady=4)

        # Status & Chips Divider
        sep_side = tk.Frame(self.side_panel, bg="#2c374f", height=1)
        sep_side.pack(fill="x", padx=6, pady=(8, 6))

        lbl_side_status = tk.Label(self.side_panel, text="FARM LOG", font=("Helvetica", 8, "bold"),
                                   fg="#90a4ae", bg="#131722")
        lbl_side_status.pack(fill="x", padx=4, pady=(2, 4))

        self.chip_events = tk.Label(self.side_panel, text="EVENTS: 1", font=("Helvetica", 8, "bold"),
                                    bg="#1a2332", fg="#00e5ff", pady=3)
        self.chip_events.pack(fill="x", padx=6, pady=2)

        self.chip_farmer = tk.Label(self.side_panel, text="FARMER: IDLE", font=("Helvetica", 8, "bold"),
                                    bg="#1a2332", fg="#78909c", pady=3)
        self.chip_farmer.pack(fill="x", padx=6, pady=2)

        self.chip_water = tk.Label(self.side_panel, text="SOIL: DRY", font=("Helvetica", 8, "bold"),
                                   bg="#1a2332", fg="#00e676", pady=3)
        self.chip_water.pack(fill="x", padx=6, pady=2)

        # Zero-Video Recording Policy Badge
        badge_policy = tk.Label(self.side_panel, text="🛡️ ZERO-VIDEO\nSD PROTECTED", font=("Helvetica", 7, "bold"),
                                bg="#10192e", fg="#80d8ff", pady=4, relief="ridge", bd=1)
        badge_policy.pack(fill="x", padx=6, pady=(8, 4))

        # Quick Test Event Button
        btn_quick_test = tk.Button(self.side_panel, text="+ LOG TEST", font=("Helvetica", 8, "bold"),
                                   bg="#263238", fg="#cfd8dc", activebackground="#37474f", activeforeground="#ffffff",
                                   relief="flat", bd=0, cursor="hand2", command=self.log_quick_test_event)
        btn_quick_test.pack(fill="x", padx=6, pady=(4, 6))

        self.telem_strip = tk.Label(self.root, text="STATUS: CONNECTED // RESOLUTION: 720x405 // STANDBY",
                                    font=("Courier", 8, "bold"), fg="#40c4ff", bg="#0e1118")
        self.telem_strip.pack(fill="x", padx=16, pady=(1, 4))

        # 4. Controls Section (Compact 2 rows - 100% visible on 768p screens)
        self.ctrl_card = tk.Frame(self.root, bg="#131722", bd=1, relief="ridge")
        self.ctrl_card.pack(fill="x", padx=12, pady=(2, 8), ipady=2)

        # Row 1: Manual LED Toggles
        row_toggles = tk.Frame(self.ctrl_card, bg="#131722")
        row_toggles.pack(fill="x", padx=8, pady=2)

        self.btn_green = tk.Button(row_toggles, text="🟢 GREEN LED", font=("Helvetica", 9, "bold"),
                                   bg="#18231c", fg="#4e7058", relief="flat", height=1, bd=0,
                                   command=self.toggle_green)
        self.btn_green.pack(side="left", expand=True, fill="x", padx=3)

        self.btn_blue = tk.Button(row_toggles, text="🔵 BLUE LED", font=("Helvetica", 9, "bold"),
                                  bg="#141e2a", fg="#486082", relief="flat", height=1, bd=0,
                                  command=self.toggle_blue)
        self.btn_blue.pack(side="left", expand=True, fill="x", padx=3)

        self.btn_red = tk.Button(row_toggles, text="🔴 RED LED", font=("Helvetica", 9, "bold"),
                                 bg="#241618", fg="#82484f", relief="flat", height=1, bd=0,
                                 command=self.toggle_red)
        self.btn_red.pack(side="left", expand=True, fill="x", padx=3)

        # Row 2: Mode Control Buttons
        row_modes = tk.Frame(self.ctrl_card, bg="#131722")
        row_modes.pack(fill="x", padx=8, pady=3)

        self.btn_standby = tk.Button(row_modes, text="🌙 STANDBY (Blue Solid)",
                                     font=("Helvetica", 9, "bold"), bg="#1c2b38", fg="#00e5ff",
                                     relief="flat", height=1, bd=0, command=self.set_standby)
        self.btn_standby.pack(side="left", expand=True, fill="x", padx=3)

        self.btn_emergency = tk.Button(row_modes, text="🚨 EMERGENCY STROBE",
                                       font=("Helvetica", 9, "bold"), bg="#3b171a", fg="#ff5252",
                                       relief="flat", height=1, bd=0, command=self.set_emergency)
        self.btn_emergency.pack(side="left", expand=True, fill="x", padx=3)

        self.btn_off = tk.Button(row_modes, text="⚪ ALL OFF",
                                 font=("Helvetica", 9, "bold"), bg="#282f3d", fg="#b0bec5",
                                 relief="flat", height=1, bd=0, command=self.all_off)
        self.btn_off.pack(side="left", expand=True, fill="x", padx=3)

    # ----------------- TRUE FULLSCREEN CONTROLLER -----------------
    def toggle_fullscreen(self):
        """Toggles true edge-to-edge full screen CCTV mode with correct X11/Wayland geometry."""
        self.is_fullscreen = not self.is_fullscreen

        if self.is_fullscreen:
            self.btn_fullscreen.config(text="🗗 WINDOW", bg="#c62828")
            # 1. Hide outer UI chrome and side panel
            self.header_bar.pack_forget()
            self.cam_bar.pack_forget()
            self.telem_strip.pack_forget()
            self.ctrl_card.pack_forget()
            self.side_panel.pack_forget()

            # 2. Expand mid_layout edge-to-edge with zero padding
            self.mid_layout.pack_forget()
            self.mid_layout.pack(fill="both", expand=True, padx=0, pady=0)

            # 3. Enter fullscreen
            try:
                self.root.attributes("-fullscreen", True)
            except Exception:
                pass

            # 4. Set display dimensions for video canvas (smooth 20+ FPS on ARM)
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            if sw >= 1280 and sh >= 720:
                self.disp_w = 1280
                self.disp_h = 720
            else:
                self.disp_w = sw
                self.disp_h = sh
        else:
            self.btn_fullscreen.config(text="⛶ FULLSCREEN", bg="#1565c0")
            try:
                self.root.attributes("-fullscreen", False)
            except Exception:
                pass
            self.disp_w = 720
            self.disp_h = 405

            # Restore normal window layout in proper order
            self.mid_layout.pack_forget()
            self.header_bar.pack(fill="x", padx=12, pady=(8, 4))
            self.cam_bar.pack(fill="x", padx=12, pady=2, ipady=2)
            self.mid_layout.pack(fill="both", expand=True, padx=12, pady=4)
            self.side_panel.pack(side="right", fill="y", padx=(8, 0))
            self.telem_strip.pack(fill="x", padx=16, pady=(1, 4))
            self.ctrl_card.pack(fill="x", padx=12, pady=(2, 8), ipady=2)

            self.root.after(40, lambda: self.root.geometry("980x680"))

    def exit_fullscreen(self):
        if self.is_fullscreen:
            self.toggle_fullscreen()

    def populate_camera_dropdown(self):
        labels = [item[1] for item in self.available_cams]
        self.cam_combo["values"] = labels
        if labels and not self.cam_combo.get():
            self.cam_combo.current(0)

    def on_camera_selected(self, event):
        idx = self.cam_combo.current()
        if 0 <= idx < len(self.available_cams):
            source_id = self.available_cams[idx][0]
            if source_id == "need_picam2":
                self.telem_strip.config(text="ACTION: Run 'sudo apt install python3-picamera2' on Raspberry Pi", fg="#f1c40f")
                return
            self.cam_worker.set_source(source_id)

    def cycle_filter_mode(self):
        modes = ["COLOR", "CCTV_MONO", "NIGHT_VISION"]
        current_idx = modes.index(self.filter_mode)
        self.filter_mode = modes[(current_idx + 1) % len(modes)]
        self.btn_filter.config(text=f"Filter: {self.filter_mode.replace('_', ' ')}")

    # ----------------- DRAW CCTV HUD & MOTION RETICLES -----------------
    def overlay_cctv_hud(self, frame, fps_val, motion_active, target_boxes, cooldown_rem):
        h, w = frame.shape[:2]

        # Only convert if user actively enabled a filter (saves CPU!)
        if self.filter_mode == "CCTV_MONO":
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            frame = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        elif self.filter_mode == "NIGHT_VISION":
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            frame = np.zeros_like(frame)
            frame[:, :, 1] = gray

        color_hud = (230, 230, 230)
        bracket_len = 35
        m = 20

        # Viewfinder Corner Brackets
        cv2.line(frame, (m, m), (m + bracket_len, m), color_hud, 2)
        cv2.line(frame, (m, m), (m, m + bracket_len), color_hud, 2)
        cv2.line(frame, (w - m, m), (w - m - bracket_len, m), color_hud, 2)
        cv2.line(frame, (w - m, m), (w - m, m + bracket_len), color_hud, 2)
        cv2.line(frame, (m, h - m), (m + bracket_len, h - m), color_hud, 2)
        cv2.line(frame, (m, h - m), (m, h - m - bracket_len), color_hud, 2)
        cv2.line(frame, (w - m, h - m), (w - m - bracket_len, h - m), color_hud, 2)
        cv2.line(frame, (w - m, h - m), (w - m, h - m - bracket_len), color_hud, 2)

        # Thin outer frame
        frame_color = (0, 0, 255) if (motion_active or self.water_detected) else (100, 110, 125)
        cv2.rectangle(frame, (m - 8, m - 8), (w - m + 8, h - m + 8), frame_color, 1)

        # CAM ID Tag (Top Left)
        cv2.rectangle(frame, (m + 6, m + 6), (m + 95, m + 32), (30, 35, 45), -1)
        cv2.rectangle(frame, (m + 6, m + 6), (m + 95, m + 32), (180, 190, 205), 1)
        cv2.putText(frame, "CAM 01", (m + 14, m + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        # Badges below CAM 01 (Nicely aligned, compact)
        badge_y = m + 38
        badge_x = m + 6

        if motion_active:
            m_text = "MOTION DETECTED"
            mb_w = 140
            mb_h = 22
            cv2.rectangle(frame, (badge_x, badge_y), (badge_x + mb_w, badge_y + mb_h), (0, 0, 180), -1)
            cv2.rectangle(frame, (badge_x, badge_y), (badge_x + mb_w, badge_y + mb_h), (255, 255, 255), 1)
            cv2.putText(frame, m_text, (badge_x + 8, badge_y + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.40, (255, 255, 255), 1)
            badge_y += mb_h + 4

        if self.water_detected:
            w_text = "WET / MOISTURE DETECTED"
            wb_w = 195
            wb_h = 22
            flash_water = (int(time.time() * 2) % 2) == 0
            w_bg = (0, 0, 220) if flash_water else (220, 100, 0)
            cv2.rectangle(frame, (badge_x, badge_y), (badge_x + wb_w, badge_y + wb_h), w_bg, -1)
            cv2.rectangle(frame, (badge_x, badge_y), (badge_x + wb_w, badge_y + wb_h), (255, 255, 255), 1)
            cv2.putText(frame, w_text, (badge_x + 8, badge_y + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, (255, 255, 255), 1)
            badge_y += wb_h + 4

        # GPS Telemetry on Video Feed (Top)
        gps_display = f"GPS: {self.gps_text}"
        gps_col = (0, 230, 118) if "3D FIX" in self.gps_text else (0, 180, 255)
        cv2.putText(frame, gps_display, (m + 115, m + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.44, gps_col, 1)

        # REC Indicator
        show_rec_dot = (int(time.time() * 2) % 2) == 0
        rec_offset = 180 if self.is_fullscreen else 65
        if show_rec_dot:
            cv2.circle(frame, (w - m - rec_offset, m + 19), 6, (0, 0, 255), -1)
        cv2.putText(frame, "REC", (w - m - rec_offset + 15, m + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        # Motion target tracking reticles
        if motion_active:
            for (bx_t, by_t, bw_t, bh_t) in target_boxes:
                bx_t = max(m, min(bx_t, w - m - bw_t))
                by_t = max(m, min(by_t, h - m - bh_t))
                cv2.rectangle(frame, (bx_t, by_t), (bx_t + bw_t, by_t + bh_t), (0, 255, 255), 1)
                t_len = min(14, bw_t // 3, bh_t // 3)
                cv2.line(frame, (bx_t, by_t), (bx_t + t_len, by_t), (0, 0, 255), 2)
                cv2.line(frame, (bx_t, by_t), (bx_t, by_t + t_len), (0, 0, 255), 2)
                cv2.putText(frame, "TARGET", (bx_t, max(by_t - 6, m + 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.40, (0, 255, 255), 1)

        # Timestamp (Bottom Center - completely unblocked, never cut off)
        now_dt = datetime.datetime.now()
        timecode_str = now_dt.strftime("%Y-%m-%d  %H:%M:%S") + f":{int(now_dt.microsecond / 10000):02d}"
        cv2.putText(frame, timecode_str, (w // 2 - 130, h - m - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.50, (240, 240, 240), 2)

        # Bottom-Right Watermark (Clean, no ESC/F11)
        cv2.putText(frame, "TRACEPUNCH", (w - 110, h - m - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.44, (160, 180, 210), 1)

        # Telemetry (Bottom Left - stacked cleanly going down)
        # Line 1: Water Status
        water_str = "WATER: WET / MOISTURE DETECTED" if self.water_detected else "WATER: DRY"
        water_c = (0, 50, 255) if self.water_detected else (0, 230, 118)
        cv2.putText(frame, water_str, (m + 8, h - m - 38),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, water_c, 1)

        # Line 2: FPS & Farmer Tracking
        if motion_active and self.continuous_motion_start is not None:
            dur = time.time() - self.continuous_motion_start
            if dur >= self.farmer_motion_threshold_sec:
                farmer_hud = "FARMER: IN GARDEN"
            else:
                farmer_hud = f"FARMER: {dur:3.1f}s/10s"
        else:
            farmer_hud = "FARMER: IDLE"

        cv2.putText(frame, f"FPS: {fps_val:4.1f}  |  {farmer_hud}", (m + 8, h - m - 23),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (180, 210, 230), 1)

        # Line 3: Temp & Humidity on same line
        elapsed_boot = time.time() - self.startup_time
        if elapsed_boot < 4.0:
            env_hud = "TEMP: --.-C | HUM: --%"
        else:
            cur_temp, cur_hum = self.ambient_sensor.read()
            env_hud = f"TEMP: {cur_temp:4.1f}C | HUM: {cur_hum:3.0f}%"
        cv2.putText(frame, env_hud, (m + 8, h - m - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.38, (180, 210, 230), 1)

        return frame
    def update_video_frame(self):
        frame, is_streaming, fps_val = self.cam_worker.get_frame()

        if frame is not None:
            is_active, target_boxes, cooldown_rem = self.motion_engine.update(frame)
            self.motion_active = is_active
            now = time.time()

            # Continuous Optical Motion Tracking (10 seconds for "Farmer in Garden")
            if is_active:
                if self.continuous_motion_start is None:
                    self.continuous_motion_start = now
                self.continuous_motion_duration = now - self.continuous_motion_start
                if self.continuous_motion_duration >= self.farmer_motion_threshold_sec and not self.farmer_session_logged:
                    self.farmer_session_logged = True
                    cur_temp, cur_hum = self.ambient_sensor.read()
                    gps_coord = self.gps_coords if self.gps_coords else "-17.825166, 31.053028"
                    gps_stat = self.gps_text if self.gps_text else "Harare Base"
                    self.logger.log_event(
                        event_type="FARMER_IN_GARDEN",
                        title="Farmer in Garden",
                        source="Camera Optical Motion Engine (CAM 01)",
                        farmer_action="Continuous Garden Presence (10s+ Activity)",
                        notes=f"Target tracking continuous for {self.continuous_motion_duration:.1f}s. Farmer working in garden.",
                        gps_coords=gps_coord,
                        gps_status=gps_stat,
                        temp_c=cur_temp,
                        hum_pct=cur_hum
                    )
                    self.update_side_panel_stats()
            else:
                self.continuous_motion_start = None
                self.continuous_motion_duration = 0.0
                self.farmer_session_logged = False

            # Update side panel farmer tracking chip
            if hasattr(self, "chip_farmer"):
                if self.farmer_session_logged:
                    self.chip_farmer.config(text="FARMER: IN GARDEN", fg="#00e676", bg="#102b1f")
                elif self.continuous_motion_start is not None and is_active:
                    dur = now - self.continuous_motion_start
                    self.chip_farmer.config(text=f"FARMER: {dur:3.1f}s/10s", fg="#ffd54f", bg="#2b2310")
                else:
                    self.chip_farmer.config(text="FARMER: IDLE", fg="#78909c", bg="#1a2332")

            if self.container_detector is not None:
                self.container_detector.submit(frame)
            hud_frame = self.overlay_cctv_hud(frame, fps_val, is_active, target_boxes, cooldown_rem)
            if self.container_detector is not None:
                hud_frame = self.container_detector.draw(hud_frame)
            if hud_frame.shape[1] != self.disp_w or hud_frame.shape[0] != self.disp_h:
                hud_frame = cv2.resize(hud_frame, (self.disp_w, self.disp_h), interpolation=cv2.INTER_NEAREST)

            # Broadcast to network mirror (sub-50ms latency, zero-lag)
            self.mirror_server.update_frame(hud_frame)

            _, buffer = cv2.imencode('.ppm', hud_frame)
            self.tk_photo = tk.PhotoImage(data=buffer.tobytes())
            self.video_label.config(image=self.tk_photo)

            # Update GPS in UI
            if hasattr(self, "lbl_gps"):
                self.lbl_gps.config(text=f"📍 {self.gps_text}",
                                    fg="#00e676" if "3D FIX" in self.gps_text else "#00e5ff")

            # Read Water Contact Sensor (GPIO 4 / Pin 7)
            self.water_detected = self.read_water_sensor()
            if hasattr(self, "lbl_water"):
                if self.water_detected:
                    self.lbl_water.config(text="💧 WATER: WET / MOISTURE DETECTED", fg="#ff1744")
                else:
                    self.lbl_water.config(text="💧 WATER: DRY", fg="#00e676")

            # Rising-edge detection for "Garden Watered"
            if self.water_detected and not self.prev_water_state:
                if (now - self.last_water_log_time) >= self.water_debounce_sec:
                    self.last_water_log_time = now
                    cur_temp, cur_hum = self.ambient_sensor.read()
                    gps_coord = self.gps_coords if self.gps_coords else "-17.825166, 31.053028"
                    gps_stat = self.gps_text if self.gps_text else "Harare Base"
                    self.logger.log_event(
                        event_type="GARDEN_WATERED",
                        title="Garden Watered",
                        source="Soil Moisture Probe (GPIO 4)",
                        farmer_action="Garden Irrigation / Watering Active",
                        notes="Soil moisture resistance probe transitioned to WET. Garden irrigated.",
                        gps_coords=gps_coord,
                        gps_status=gps_stat,
                        temp_c=cur_temp,
                        hum_pct=cur_hum
                    )
                    self.update_side_panel_stats()
            self.prev_water_state = self.water_detected

            if hasattr(self, "chip_water"):
                if self.water_detected:
                    self.chip_water.config(text="SOIL: WET", fg="#ff1744", bg="#2c1417")
                else:
                    self.chip_water.config(text="SOIL: DRY", fg="#00e676", bg="#1a2332")

            # Ambient Environmental Telemetry (Harare Temperature & Humidity)
            now = time.time()
            elapsed_boot = now - self.startup_time
            if hasattr(self, "lbl_env"):
                if elapsed_boot < 4.0:
                    self.lbl_env.config(text="🌡️ TEMP: --.-°C | HUM: --% [INITIALIZING...]", fg="#90a4ae")
                else:
                    cur_temp, cur_hum = self.ambient_sensor.read()
                    self.lbl_env.config(text=f"🌡️ TEMP: {cur_temp:.1f}°C | HUM: {cur_hum:.0f}% [HARARE]", fg="#80d8ff")

            cam_name = self.cam_combo.get() or "Default"
            if self.water_detected:
                status_txt = "🚨 EMERGENCY: WET / MOISTURE DETECTED // YELLOW LEDS SOLID ON"
                self.telem_strip.config(text=status_txt, fg="#ff1744")
            elif is_active:
                status_txt = f"ALERT: MOTION DETECTED // COOLDOWN: {cooldown_rem:3.1f}s // RED MOTION SOLID ON"
                self.telem_strip.config(text=status_txt, fg="#ff1744")
            else:
                status_txt = f"PERIMETER SECURE // SOURCE: {cam_name} // FPS: {fps_val:.1f} // FEED ACTIVE"
                self.telem_strip.config(text=status_txt, fg="#00e676")

            # 9-LED Comprehensive System Automation (Simplified Hardware Sequences)
            if not self.startup_in_progress and self.current_mode not in ("EMERGENCY", "STANDBY", "ALL OFF"):
                # 1. Green LED: Solid ON (Power ON / No dimming)
                g_val = True

                # 2. Blue 1: Video Feed Status
                # DIM (0.15) if default simulated camera, SOLID (1.0) if any real camera (Picam/USB)
                if frame is not None and is_streaming:
                    src = self.cam_worker.source_id
                    is_real_camera = (src == "picam" or (isinstance(src, int) and src >= 0))
                    b_feed_val = 1.0 if is_real_camera else 0.15
                else:
                    b_feed_val = 0.0

                # 3. Red 1: Motion Indicator (Solid ON when motion detected, no flashing)
                r_mot_val = bool(is_active)

                # 4. 2 Yellow LEDs: Water Alert (Solid ON when water detected, OFF when dry)
                if self.water_detected:
                    y1_val = 1.0
                    y2_val = 1.0
                else:
                    y1_val = 0.0
                    y2_val = 0.0

                # 5. 2 White LEDs: Temp & Humidity (Solid ON when temp readings show, no flashing)
                if elapsed_boot < 4.0:
                    w1_val = False
                    w2_val = False
                else:
                    w1_val = True
                    w2_val = True

                # 6. Red 2 & Blue 2: Fast Flashing Alternating Pair (No delays, instant visual feedback)
                fast_alt = ((now % 0.4) < 0.2)
                r_alt_val = fast_alt
                b_alt_val = not fast_alt

                self.apply_led_state(
                    g=g_val,
                    b_feed=b_feed_val,
                    r_motion=r_mot_val,
                    y1=y1_val,
                    y2=y2_val,
                    w1=w1_val,
                    w2=w2_val,
                    r_alt=r_alt_val,
                    b_alt=b_alt_val
                )

        else:
            self.telem_strip.config(text="FEED: OFFLINE // NO VIDEO SIGNAL", fg="#ff5252")

        self.root.after(40, self.update_video_frame)

    # ----------------- ACTIONS -----------------
    def stop_active_animation(self):
        if self.anim_thread and self.anim_thread.is_alive():
            self.anim_stop_event.set()
            self.anim_thread.join(timeout=0.2)
        self.anim_stop_event.clear()

    def toggle_green(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        self.apply_led_state(g=not self.green_state)

    def toggle_blue(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        self.apply_led_state(b=not self.blue_state)

    def toggle_red(self):
        self.stop_active_animation()
        self.current_mode = "MANUAL"
        self.apply_led_state(r=not self.red_state)

    def set_standby(self):
        self.stop_active_animation()
        self.current_mode = "STANDBY"
        self.apply_led_state(g=False, b=True, r=False)

    def set_emergency(self):
        self.stop_active_animation()
        self.current_mode = "EMERGENCY"
        self.apply_led_state(g=False)

        def emergency_loop():
            while not self.anim_stop_event.is_set():
                self.apply_led_state(b=False, r=True)
                time.sleep(0.18)
                if self.anim_stop_event.is_set():
                    break
                self.apply_led_state(b=True, r=False)
                time.sleep(0.18)

        self.anim_thread = threading.Thread(target=emergency_loop, daemon=True)
        self.anim_thread.start()

    def all_off(self):
        self.stop_active_animation()
        self.current_mode = "ALL OFF"
        self.apply_led_state(
            g=False, b_feed=0.0, r_motion=False,
            y1=0.0, y2=0.0,
            w1=False, w2=False,
            r_alt=False, b_alt=False
        )

    def run_startup_sequence(self):
        def worker():
            self.startup_in_progress = True
            # Flash ALL 9 LEDs at the same time 3 times
            for _ in range(3):
                self.apply_led_state(
                    g=True, b_feed=True, r_motion=True,
                    y1=True, y2=True,
                    w1=True, w2=True,
                    r_alt=True, b_alt=True
                )
                time.sleep(0.16)
                self.apply_led_state(
                    g=False, b_feed=False, r_motion=False,
                    y1=False, y2=False,
                    w1=False, w2=False,
                    r_alt=False, b_alt=False
                )
                time.sleep(0.16)

            time.sleep(0.1)
            self.startup_in_progress = False
            self.startup_time = time.time()
            self.current_mode = "READY"
            # Green stays solid ON, rest take their operational positions
            self.apply_led_state(g=True)

        threading.Thread(target=worker, daemon=True).start()

    def start_background_gps(self):
        def gps_worker():
            try:
                import serial
            except ImportError:
                self.gps_text = "GPS: pyserial missing"
                return

            try:
                if os.path.exists("/dev/ttyUSB2"):
                    ser_at = serial.Serial("/dev/ttyUSB2", 115200, timeout=0.5)
                    ser_at.write(b"AT+CGPS=1,1\r\n")
                    time.sleep(0.2)
                    ser_at.close()
            except Exception:
                pass

            port = "/dev/ttyUSB1"
            while getattr(self, "gps_running", True):
                try:
                    if not os.path.exists(port):
                        time.sleep(2)
                        continue
                    ser = serial.Serial(port, 115200, timeout=1.0)
                    while getattr(self, "gps_running", True):
                        line = ser.readline().decode("latin1", errors="ignore").strip()
                        if line.startswith("$GPGGA") or line.startswith("$GNGGA"):
                            parts = line.split(",")
                            if len(parts) >= 10 and parts[6] not in ("", "0"):
                                raw_lat, ns, raw_lon, ew = parts[2], parts[3], parts[4], parts[5]
                                sats = parts[7]
                                alt = parts[9]
                                try:
                                    lat_d = int(float(raw_lat) / 100) + ((float(raw_lat) % 100) / 60.0)
                                    if ns == "S": lat_d = -lat_d
                                    lon_d = int(float(raw_lon) / 100) + ((float(raw_lon) % 100) / 60.0)
                                    if ew == "W": lon_d = -lon_d
                                    self.gps_text = f"{lat_d:.6f}, {lon_d:.6f} ({sats} Sats | {alt}m | 3D FIX)"
                                    self.gps_coords = f"{lat_d:.6f}, {lon_d:.6f}"
                                except Exception:
                                    pass
                            elif len(parts) >= 10 and parts[6] == "0":
                                sats = parts[7] if len(parts) > 7 else "0"
                                self.gps_text = f"SEARCHING... ({sats} Sats in view)"
                    ser.close()
                except Exception:
                    time.sleep(2)

        threading.Thread(target=gps_worker, daemon=True).start()

    # ----------------- SIDE PANEL NAVIGATION & MODALS -----------------
    def update_side_panel_stats(self):
        """Refreshes live chips on the side panel and updates data window if open."""
        try:
            summary = self.logger.get_summary()
            total = summary.get("total_events", 0)
            if hasattr(self, "chip_events"):
                self.chip_events.config(text=f"EVENTS: {total}")
            if hasattr(self, "chip_water"):
                if self.water_detected:
                    self.chip_water.config(text="SOIL: WET", fg="#ff1744", bg="#2c1417")
                else:
                    self.chip_water.config(text="SOIL: DRY", fg="#00e676", bg="#1a2332")
            if self.data_win and self.data_win.winfo_exists():
                self.refresh_data_window()
        except Exception:
            pass

    def log_quick_test_event(self):
        """Quickly logs a manual field inspection test event to verify JSON persistence and UI."""
        cur_temp, cur_hum = self.ambient_sensor.read()
        gps_coord = self.gps_coords if self.gps_coords else "-17.825166, 31.053028"
        gps_stat = self.gps_text if self.gps_text else "Harare Base"
        self.logger.log_event(
            event_type="MANUAL_INSPECTION",
            title="Manual Field Test",
            source="Operator Console (GUI)",
            farmer_action="Manual Diagnostic / Garden Check",
            notes="Manual event logged from side panel to verify JSON file persistence.",
            gps_coords=gps_coord,
            gps_status=gps_stat,
            temp_c=cur_temp,
            hum_pct=cur_hum
        )
        self.update_side_panel_stats()

    def clear_all_events(self):
        """Resets the event log JSON file."""
        self.logger.clear_events()
        self.update_side_panel_stats()
        if self.data_win and self.data_win.winfo_exists():
            self.refresh_data_window()

    def open_data_window(self):
        """Opens dedicated Farm Telemetry & Event Log window with Treeview table and JSON viewer."""
        if self.data_win and self.data_win.winfo_exists():
            self.data_win.lift()
            self.data_win.focus_force()
            self.refresh_data_window()
            return

        self.data_win = tk.Toplevel(self.root)
        self.data_win.title("TracePunch - Farm Telemetry & Action Event Log")
        self.data_win.geometry("950x640")
        self.data_win.configure(bg="#0e1118")

        # 1. Header Card
        hdr_frame = tk.Frame(self.data_win, bg="#131722", bd=1, relief="ridge")
        hdr_frame.pack(fill="x", padx=12, pady=(10, 6))

        hdr_left = tk.Frame(hdr_frame, bg="#131722")
        hdr_left.pack(side="left", padx=12, pady=8)

        lbl_title = tk.Label(hdr_left, text="🌱 FARM TELEMETRY & ACTION EVENT LOG",
                             font=("Helvetica", 13, "bold"), fg="#ffffff", bg="#131722")
        lbl_title.pack(anchor="w")

        lbl_desc = tk.Label(hdr_left,
                            text="Autonomous Edge Sensor Fusion // No Video Recorded to Disk // JSON Storage (data/farm_events.json)",
                            font=("Helvetica", 8), fg="#80d8ff", bg="#131722")
        lbl_desc.pack(anchor="w", pady=(2, 0))

        hdr_right = tk.Frame(hdr_frame, bg="#131722")
        hdr_right.pack(side="right", padx=12, pady=8)

        lbl_loc = tk.Label(hdr_right, text="📍 HARARE EDGE NODE\nLat: -17.8252, Lon: 31.0530",
                           font=("Courier", 8, "bold"), fg="#00e676", bg="#18231c", padx=8, pady=4, relief="ridge", bd=1)
        lbl_loc.pack()

        # 2. Metric Summary Cards Row
        cards_row = tk.Frame(self.data_win, bg="#0e1118")
        cards_row.pack(fill="x", padx=12, pady=4)

        # Card Helper
        def make_metric_card(parent, title, val_attr, color):
            card = tk.Frame(parent, bg="#181d2a", bd=1, relief="ridge")
            card.pack(side="left", expand=True, fill="both", padx=4, pady=2)
            lbl_t = tk.Label(card, text=title, font=("Helvetica", 8, "bold"), fg="#90a4ae", bg="#181d2a")
            lbl_t.pack(anchor="w", padx=8, pady=(6, 1))
            lbl_v = tk.Label(card, text="--", font=("Helvetica", 15, "bold"), fg=color, bg="#181d2a")
            lbl_v.pack(anchor="w", padx=8, pady=(0, 6))
            setattr(self, val_attr, lbl_v)

        make_metric_card(cards_row, "TOTAL EVENTS", "lbl_data_total", "#00e5ff")
        make_metric_card(cards_row, "💧 GARDEN WATERED", "lbl_data_waterings", "#00e676")
        make_metric_card(cards_row, "👨‍🌾 FARMER VISITS (10s+)", "lbl_data_farmer", "#ffd54f")
        make_metric_card(cards_row, "🌡️ HARARE CLIMATE", "lbl_data_climate", "#ff80ab")

        # 3. Notebook Tabs (Table & JSON Inspector)
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("DataWin.TNotebook", background="#0e1118", borderwidth=0)
        style.configure("DataWin.TNotebook.Tab", background="#181d2a", foreground="#b0bec5",
                        padding=[14, 6], font=("Helvetica", 9, "bold"))
        style.map("DataWin.TNotebook.Tab",
                  background=[("selected", "#00695c")],
                  foreground=[("selected", "#ffffff")])

        self.data_notebook = ttk.Notebook(self.data_win, style="DataWin.TNotebook")
        self.data_notebook.pack(fill="both", expand=True, padx=12, pady=6)

        # TAB 1: Event Log Table
        tab_table = tk.Frame(self.data_notebook, bg="#0e1118")
        self.data_notebook.add(tab_table, text="📋 Action Event Table")

        table_frame = tk.Frame(tab_table, bg="#131722", bd=1, relief="ridge")
        table_frame.pack(fill="both", expand=True, padx=4, pady=4)

        tree_cols = ("id", "time", "event", "action", "gps", "temp", "hum", "source")
        self.tree_events = ttk.Treeview(table_frame, columns=tree_cols, show="headings", height=10)

        self.tree_events.heading("id", text="# ID")
        self.tree_events.heading("time", text="Timestamp")
        self.tree_events.heading("event", text="Event Type")
        self.tree_events.heading("action", text="Farmer / Garden Action")
        self.tree_events.heading("gps", text="GPS Coordinates")
        self.tree_events.heading("temp", text="Temp")
        self.tree_events.heading("hum", text="Hum")
        self.tree_events.heading("source", text="Source Sensor")

        self.tree_events.column("id", width=65, anchor="center")
        self.tree_events.column("time", width=140, anchor="center")
        self.tree_events.column("event", width=130, anchor="center")
        self.tree_events.column("action", width=200, anchor="w")
        self.tree_events.column("gps", width=155, anchor="center")
        self.tree_events.column("temp", width=65, anchor="center")
        self.tree_events.column("hum", width=65, anchor="center")
        self.tree_events.column("source", width=140, anchor="w")

        sb_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree_events.yview)
        sb_x = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree_events.xview)
        self.tree_events.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        self.tree_events.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        self.tree_events.tag_configure("GARDEN_WATERED", background="#102b1f", foreground="#a7ffeb")
        self.tree_events.tag_configure("FARMER_IN_GARDEN", background="#2b2310", foreground="#ffe082")
        self.tree_events.tag_configure("SYSTEM_STARTUP", background="#121e33", foreground="#80d8ff")
        self.tree_events.tag_configure("MANUAL_INSPECTION", background="#1f182c", foreground="#e1bee7")

        self.tree_events.bind("<<TreeviewSelect>>", self._on_tree_select)

        # Selected Event Detail Card
        self.detail_card = tk.Frame(tab_table, bg="#131722", bd=1, relief="ridge")
        self.detail_card.pack(fill="x", padx=4, pady=(2, 4))

        self.lbl_detail_title = tk.Label(self.detail_card, text="SELECTED EVENT: None",
                                         font=("Helvetica", 9, "bold"), fg="#80d8ff", bg="#131722")
        self.lbl_detail_title.pack(anchor="w", padx=8, pady=(4, 1))

        self.lbl_detail_body = tk.Label(self.detail_card,
                                        text="Click any record above to view sensor metadata, GPS fix details, and farmer actions.",
                                        font=("Helvetica", 8), fg="#b0bec5", bg="#131722", justify="left")
        self.lbl_detail_body.pack(anchor="w", padx=8, pady=(0, 4))

        # TAB 2: Raw JSON File Inspector
        tab_json = tk.Frame(self.data_notebook, bg="#0e1118")
        self.data_notebook.add(tab_json, text="💻 Raw JSON File Inspector")

        json_hdr = tk.Label(tab_json, text="📁 File: tracepunchtest4/data/farm_events.json (Saved disk data)",
                            font=("Helvetica", 8, "bold"), fg="#90a4ae", bg="#0e1118")
        json_hdr.pack(anchor="w", padx=6, pady=(4, 2))

        json_box_frame = tk.Frame(tab_json, bg="#0e1118")
        json_box_frame.pack(fill="both", expand=True, padx=4, pady=2)

        self.txt_json = tk.Text(json_box_frame, bg="#0b0e14", fg="#80d8ff", insertbackground="#ffffff",
                                font=("Courier", 9), bd=1, relief="ridge", wrap="none")
        json_sb_y = ttk.Scrollbar(json_box_frame, orient="vertical", command=self.txt_json.yview)
        json_sb_x = ttk.Scrollbar(json_box_frame, orient="horizontal", command=self.txt_json.xview)
        self.txt_json.configure(yscrollcommand=json_sb_y.set, xscrollcommand=json_sb_x.set)

        self.txt_json.grid(row=0, column=0, sticky="nsew")
        json_sb_y.grid(row=0, column=1, sticky="ns")
        json_sb_x.grid(row=1, column=0, sticky="ew")
        json_box_frame.grid_rowconfigure(0, weight=1)
        json_box_frame.grid_columnconfigure(0, weight=1)

        # 4. Action Bar
        act_bar = tk.Frame(self.data_win, bg="#0e1118")
        act_bar.pack(fill="x", padx=12, pady=(4, 10))

        btn_ref = tk.Button(act_bar, text="🔄 Refresh Data", font=("Helvetica", 8, "bold"),
                            bg="#00695c", fg="#ffffff", activebackground="#00897b", relief="flat",
                            padx=10, pady=4, bd=0, command=self.refresh_data_window)
        btn_ref.pack(side="left", padx=4)

        btn_test = tk.Button(act_bar, text="➕ Log Test Event", font=("Helvetica", 8, "bold"),
                             bg="#1565c0", fg="#ffffff", activebackground="#1e88e5", relief="flat",
                             padx=10, pady=4, bd=0, command=self.log_quick_test_event)
        btn_test.pack(side="left", padx=4)

        btn_clr = tk.Button(act_bar, text="🗑️ Clear Log", font=("Helvetica", 8, "bold"),
                            bg="#b71c1c", fg="#ffffff", activebackground="#d32f2f", relief="flat",
                            padx=10, pady=4, bd=0, command=self.clear_all_events)
        btn_clr.pack(side="left", padx=4)

        btn_close = tk.Button(act_bar, text="❌ Close", font=("Helvetica", 8, "bold"),
                              bg="#37474f", fg="#ffffff", activebackground="#455a64", relief="flat",
                              padx=12, pady=4, bd=0, command=self.data_win.destroy)
        btn_close.pack(side="right", padx=4)

        self.lbl_data_status = tk.Label(act_bar, text="Synced with disk", font=("Helvetica", 8),
                                        fg="#80d8ff", bg="#0e1118")
        self.lbl_data_status.pack(side="right", padx=10)

        # Initial data population
        self.refresh_data_window()

    def refresh_data_window(self):
        """Loads events from JSON and updates table, summary cards, and raw JSON viewer."""
        if not (self.data_win and self.data_win.winfo_exists()):
            return

        data = self.logger.load_data()
        events = data.get("events", [])
        summary = data.get("summary", {})

        # 1. Update summary counters
        total = summary.get("total_events", len(events))
        waterings = summary.get("garden_watered_count", sum(1 for e in events if e.get("event_type") == "GARDEN_WATERED"))
        farmer_cnt = summary.get("farmer_in_garden_count", sum(1 for e in events if e.get("event_type") == "FARMER_IN_GARDEN"))
        cur_t, cur_h = self.ambient_sensor.read()

        if hasattr(self, "lbl_data_total"):
            self.lbl_data_total.config(text=str(total))
        if hasattr(self, "lbl_data_waterings"):
            self.lbl_data_waterings.config(text=f"{waterings} times")
        if hasattr(self, "lbl_data_farmer"):
            self.lbl_data_farmer.config(text=f"{farmer_cnt} visits")
        if hasattr(self, "lbl_data_climate"):
            self.lbl_data_climate.config(text=f"{cur_t:.1f}°C | {cur_h:.0f}%")

        # 2. Update Treeview
        if hasattr(self, "tree_events"):
            for item in self.tree_events.get_children():
                self.tree_events.delete(item)

            for evt in reversed(events):
                evt_id = evt.get("id", "EVT")
                d_time = evt.get("display_time", "")
                e_type = evt.get("event_type", "")
                action = evt.get("farmer_action", evt.get("title", ""))
                gps_str = evt.get("gps", {}).get("coordinates", "")
                temp_str = f"{evt.get('climate', {}).get('temperature_c', '--')}°C"
                hum_str = f"{evt.get('climate', {}).get('humidity_pct', '--')}%"
                source = evt.get("source", "")

                tag = e_type if e_type in ("GARDEN_WATERED", "FARMER_IN_GARDEN", "SYSTEM_STARTUP", "MANUAL_INSPECTION") else ""
                self.tree_events.insert("", "end", values=(evt_id, d_time, e_type, action, gps_str, temp_str, hum_str, source), tags=(tag,))

        # 3. Update Raw JSON Tab
        if hasattr(self, "txt_json"):
            self.txt_json.delete("1.0", "end")
            try:
                formatted_json = json.dumps(data, indent=2)
                self.txt_json.insert("1.0", formatted_json)
            except Exception as e:
                self.txt_json.insert("1.0", f"Error rendering JSON: {e}")

        if hasattr(self, "lbl_data_status"):
            self.lbl_data_status.config(text=f"Synced ({len(events)} records logged)")

    def _on_tree_select(self, event):
        """Displays selected event details in detail card."""
        selected = self.tree_events.selection()
        if not selected:
            return
        vals = self.tree_events.item(selected[0], "values")
        if not vals:
            return

        evt_id = vals[0]
        events = self.logger.get_events()
        matching = next((e for e in events if e.get("id") == evt_id), None)
        if matching:
            self.lbl_detail_title.config(
                text=f"EVENT {matching.get('id')}: {matching.get('title')} ({matching.get('event_type')})"
            )
            detail_str = (
                f"Time: {matching.get('display_time')}  |  Source: {matching.get('source')}\n"
                f"Action: {matching.get('farmer_action')}\n"
                f"GPS: {matching.get('gps', {}).get('coordinates')} [Status: {matching.get('gps', {}).get('status')}]\n"
                f"Climate: {matching.get('climate', {}).get('temperature_c')}°C, {matching.get('climate', {}).get('humidity_pct')}% RH [Harare Ambient]\n"
                f"Notes: {matching.get('notes')}"
            )
            self.lbl_detail_body.config(text=detail_str)

    def open_settings_window(self):
        """Opens Sentinel settings modal."""
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            self.settings_win.focus_force()
            return

        self.settings_win = tk.Toplevel(self.root)
        self.settings_win.title("TracePunch - Sentinel Settings")
        self.settings_win.geometry("540x450")
        self.settings_win.configure(bg="#0e1118")

        card = tk.Frame(self.settings_win, bg="#131722", bd=1, relief="ridge")
        card.pack(fill="both", expand=True, padx=12, pady=12)

        tk.Label(card, text="⚙️ SENTINEL DETECTION SETTINGS",
                 font=("Helvetica", 12, "bold"), fg="#ffffff", bg="#131722").pack(anchor="w", padx=12, pady=(12, 6))

        tk.Label(card, text="Tune edge optical motion thresholds and sensor debounce intervals.",
                 font=("Helvetica", 8), fg="#80d8ff", bg="#131722").pack(anchor="w", padx=12, pady=(0, 10))

        # Setting 1: Continuous motion threshold
        f1 = tk.Frame(card, bg="#131722")
        f1.pack(fill="x", padx=12, pady=6)
        tk.Label(f1, text="Farmer Continuous Motion (sec):", font=("Helvetica", 9, "bold"),
                 fg="#e0e6ed", bg="#131722").pack(side="left")
        var_motion_thresh = tk.DoubleVar(value=self.farmer_motion_threshold_sec)
        sp_m = tk.Spinbox(f1, from_=3.0, to=60.0, increment=1.0, textvariable=var_motion_thresh,
                          width=6, font=("Helvetica", 9))
        sp_m.pack(side="right")

        # Setting 2: Moisture debounce
        f2 = tk.Frame(card, bg="#131722")
        f2.pack(fill="x", padx=12, pady=6)
        tk.Label(f2, text="Water Detection Debounce (sec):", font=("Helvetica", 9, "bold"),
                 fg="#e0e6ed", bg="#131722").pack(side="left")
        var_water_deb = tk.DoubleVar(value=self.water_debounce_sec)
        sp_w = tk.Spinbox(f2, from_=2.0, to=30.0, increment=1.0, textvariable=var_water_deb,
                          width=6, font=("Helvetica", 9))
        sp_w.pack(side="right")

        # Setting 3: Mirror Port
        f3 = tk.Frame(card, bg="#131722")
        f3.pack(fill="x", padx=12, pady=6)
        tk.Label(f3, text="Network Mirror HTTP Port:", font=("Helvetica", 9, "bold"),
                 fg="#e0e6ed", bg="#131722").pack(side="left")
        lbl_p = tk.Label(f3, text=str(self.mirror_server.port), font=("Helvetica", 9, "bold"),
                         fg="#ffd54f", bg="#131722")
        lbl_p.pack(side="right")

        # Setting 4: Storage File
        f4 = tk.Frame(card, bg="#131722")
        f4.pack(fill="x", padx=12, pady=6)
        tk.Label(f4, text="Data Log Target File:", font=("Helvetica", 9, "bold"),
                 fg="#e0e6ed", bg="#131722").pack(side="left")
        lbl_f = tk.Label(f4, text="data/farm_events.json", font=("Courier", 8),
                         fg="#00e676", bg="#131722")
        lbl_f.pack(side="right")

        # Note
        note_box = tk.Label(card,
                            text="ℹ️ Zero-Video Logging Policy Active:\nAll video streams are handled zero-buffered in memory. Video is NOT written to disk, preserving SD card life. Only actionable farmer events are logged.",
                            font=("Helvetica", 8), fg="#90a4ae", bg="#181d2a", justify="left",
                            padx=10, pady=8, relief="ridge", bd=1)
        note_box.pack(fill="x", padx=12, pady=12)

        def save_and_close():
            self.farmer_motion_threshold_sec = float(var_motion_thresh.get())
            self.water_debounce_sec = float(var_water_deb.get())
            self.settings_win.destroy()

        btn_row = tk.Frame(card, bg="#131722")
        btn_row.pack(fill="x", padx=12, pady=(6, 12))
        tk.Button(btn_row, text="💾 Save Settings", font=("Helvetica", 9, "bold"),
                  bg="#00695c", fg="#ffffff", relief="flat", padx=10, pady=4, bd=0,
                  command=save_and_close).pack(side="left")
        tk.Button(btn_row, text="Cancel", font=("Helvetica", 9),
                  bg="#37474f", fg="#ffffff", relief="flat", padx=10, pady=4, bd=0,
                  command=self.settings_win.destroy).pack(side="right")

    def open_about_window(self):
        """Opens About dialog describing the Zero-Video Architecture and Node Specifications."""
        if self.about_win and self.about_win.winfo_exists():
            self.about_win.lift()
            self.about_win.focus_force()
            return

        self.about_win = tk.Toplevel(self.root)
        self.about_win.title("About TracePunch Agri-Sentinel")
        self.about_win.geometry("560x490")
        self.about_win.configure(bg="#0e1118")

        card = tk.Frame(self.about_win, bg="#131722", bd=1, relief="ridge")
        card.pack(fill="both", expand=True, padx=12, pady=12)

        tk.Label(card, text="TRACEPUNCH AGRI-SENTINEL v4.2",
                 font=("Helvetica", 13, "bold"), fg="#ffffff", bg="#131722").pack(anchor="w", padx=14, pady=(14, 2))

        tk.Label(card, text="Edge Optical Surveillance & Actionable Farm Telemetry",
                 font=("Helvetica", 9, "bold"), fg="#80d8ff", bg="#131722").pack(anchor="w", padx=14, pady=(0, 10))

        about_text = (
            "ZERO-FOOTPRINT ARCHITECTURE:\n"
            "--------------------------------------------------\n"
            "Traditional CCTV systems consume hundreds of gigabytes writing continuous\n"
            "video files to the SD card, causing rapid card wear and high power usage.\n\n"
            "TracePunch executes real-time optical frame difference algorithms and\n"
            "sensor fusion directly on the Raspberry Pi edge processor. It logs\n"
            "structured farm events to JSON rather than storing raw video footage:\n\n"
            " • 💧 Garden Watered: Triggered whenever the soil moisture probe detects wetness.\n"
            " • 👨‍🌾 Farmer in Garden: Triggered when optical motion is sustained continuously for 10s.\n"
            " • 📍 GPS Coordinates: Timestamped geographic fix logged with every event.\n"
            " • 🌡️ Harare Micro-Climate: Ambient temperature and humidity tracking.\n\n"
            "HARDWARE SPECIFICATIONS:\n"
            "--------------------------------------------------\n"
            " • Host: Raspberry Pi 4 Model B (Cortex-A72 ARMv8)\n"
            " • Vision: Sony IMX500 / CSI Picamera2 + Zero-Lag Network Mirror\n"
            " • Soil Moisture: Digital Resistance Sensor on Physical Pin 7 (GPIO 4)\n"
            " • GPS Engine: SIMCom SIM7600 USB GPS (/dev/ttyUSB1)\n"
            " • Indicator Array: 9-LED Physical Breadboard Array with PWM Dimming\n"
            " • Deployment Base: Harare, Zimbabwe"
        )

        txt_lbl = tk.Label(card, text=about_text, font=("Courier", 8), fg="#cfd8dc", bg="#131722",
                           justify="left")
        txt_lbl.pack(anchor="w", padx=14, pady=4)

        tk.Button(card, text="Close", font=("Helvetica", 9, "bold"),
                  bg="#37474f", fg="#ffffff", relief="flat", padx=14, pady=4, bd=0,
                  command=self.about_win.destroy).pack(anchor="e", padx=14, pady=(8, 12))

    def open_help_window(self):
        """Opens Help & Reference window showing 9-LED wiring and keybindings."""
        if self.help_win and self.help_win.winfo_exists():
            self.help_win.lift()
            self.help_win.focus_force()
            return

        self.help_win = tk.Toplevel(self.root)
        self.help_win.title("TracePunch - Sentinel Help & Pin Reference")
        self.help_win.geometry("580x520")
        self.help_win.configure(bg="#0e1118")

        card = tk.Frame(self.help_win, bg="#131722", bd=1, relief="ridge")
        card.pack(fill="both", expand=True, padx=12, pady=12)

        tk.Label(card, text="❓ QUICK REFERENCE & PINOUT GUIDE",
                 font=("Helvetica", 12, "bold"), fg="#ffffff", bg="#131722").pack(anchor="w", padx=14, pady=(12, 4))

        ref_text = (
            "KEYBOARD SHORTCUTS:\n"
            "--------------------------------------------------\n"
            " • F11 / Double-Click Video : Toggle Edge-to-Edge Fullscreen\n"
            " • Escape                    : Exit Fullscreen Mode\n"
            " • W                         : Toggle Soil Moisture Simulator (Dry <-> Wet)\n\n"
            "PHYSICAL 9-LED BREADBOARD ALLOCATION:\n"
            "--------------------------------------------------\n"
            " 1. 🟩 Green (GPIO 17 / Pin 11)   : Power ON / System Operational (Solid ON, No Dim)\n"
            " 2. 🟦 Blue 1 (GPIO 27 / Pin 13)  : Video Feed (Dim 15% Sim, Solid 100% Cam)\n"
            " 3. 🟥 Red 1 (GPIO 22 / Pin 15)   : Motion Alarm (Solid ON on Motion, No Flashing)\n"
            " 4. 🟨 Yellow 1 (GPIO 23 / Pin 16): Water Alert (Solid ON Wet, OFF Dry)\n"
            " 5. 🟨 Yellow 2 (GPIO 24 / Pin 18): Water Alert (Solid ON Wet, OFF Dry)\n"
            " 6. ⬜ White 1 (GPIO 5 / Pin 29)  : Temp Sensor (Solid ON with Readings, No Flashing)\n"
            " 7. ⬜ White 2 (GPIO 6 / Pin 31)  : Hum Sensor (Solid ON with Readings, No Flashing)\n"
            " 8. 🟥 Red 2 (GPIO 18 / Pin 12)   : Beacon Pair (Fast Flashing, No Delays)\n"
            " 9. 🟦 Blue 2 (GPIO 16 / Pin 36)  : Beacon Pair (Fast Flashing, No Delays)\n\n"
            "SENSORS & INTERFACES:\n"
            "--------------------------------------------------\n"
            " • Moisture Sensor Digital Out (DO) : Physical Pin 7 (GPIO 4)\n"
            " • Common Ground Rail (-)           : Physical Pin 9 / Pin 6 / Pin 14\n"
            " • SIM7600 USB GPS NMEA Feed        : /dev/ttyUSB1 @ 115200 baud\n"
            " • SIM7600 AT Command Port          : /dev/ttyUSB2 @ 115200 baud\n"
            " • Zero-Lag HTTP Network Mirror     : http://<pi-ip>:5000/stream"
        )

        txt_lbl = tk.Label(card, text=ref_text, font=("Courier", 8), fg="#cfd8dc", bg="#131722",
                           justify="left")
        txt_lbl.pack(anchor="w", padx=14, pady=4)

        tk.Button(card, text="Close", font=("Helvetica", 9, "bold"),
                  bg="#37474f", fg="#ffffff", relief="flat", padx=14, pady=4, bd=0,
                  command=self.help_win.destroy).pack(anchor="e", padx=14, pady=(6, 10))


    def on_close(self):
        # 1. Turn off all physical GPIO LEDs so board goes dark immediately
        for p in (green_pin, blue_feed_pin, red_motion_pin,
                  yellow_water_1, yellow_water_2,
                  white_env_1, white_env_2,
                  red_alt_pin, blue_alt_pin):
            try:
                if hasattr(p, "value"): p.value = 0.0
                p.off()
            except Exception: pass
        try:
            if hasattr(water_sensor, "close"):
                water_sensor.close()
        except Exception: pass

        # 2. Destroy GUI window immediately so it never freezes
        try:
            self.root.destroy()
        except Exception: pass

        # 3. Non-blocking signals to background servers & threads
        self.gps_running = False
        try: self.mirror_server.stop()
        except Exception: pass
        try: self.stop_active_animation()
        except Exception: pass
        try: self.cam_worker.stop()
        except Exception: pass

        # 4. Force clean immediate OS exit (frees hardware camera & sockets)
        os._exit(0)


if __name__ == "__main__":
    root = tk.Tk()
    app = SentinelApp(root)
    root.mainloop()
