#!/usr/bin/env python3
import time
import sys
import subprocess

PIN_MAP = {
    2: 3, 3: 5, 4: 7, 5: 29, 6: 31, 7: 26, 8: 24, 9: 21, 10: 19,
    11: 23, 12: 32, 13: 33, 14: 8, 15: 10, 16: 36, 17: 11, 18: 12,
    19: 35, 20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13
}

# Physical LEDs are on 17, 27, 22
EXCLUDE_PINS = [17, 27, 22]

def read_pins():
    pins = [p for p in sorted(PIN_MAP.keys()) if p not in EXCLUDE_PINS]
    cmd = ['gpioget', '-c', '0', '-a', '--numeric'] + [str(p) for p in pins]
    res = subprocess.check_output(cmd).decode().strip().split()
    return {p: int(v) for p, v in zip(pins, res)}

def main():
    print('=====================================================')
    print(' TracePunch Moisture & Water Sensor Live Detector')
    print('=====================================================')
    print('Scanning all GPIO pins on the 40-pin header...')
    
    prev = read_pins()
    print('')
    print('Baseline pin states captured:')
    for p in sorted(prev.keys()):
        print('  GPIO %2d (Physical Pin %2d) = %d' % (p, PIN_MAP[p], prev[p]))
        
    print('')
    print('>>> READY: DIP SENSOR PINS IN WATER NOW <<<')
    print('(Watching for any pin transition... Press Ctrl+C to stop)', flush=True)
    
    last_print = time.time()
    while True:
        curr = read_pins()
        changed = []
        for p in curr:
            if curr[p] != prev[p]:
                changed.append((p, prev[p], curr[p]))
        
        if changed:
            for p, old_val, new_val in changed:
                dir_str = '0 -> 1 (HIGH)' if new_val == 1 else '1 -> 0 (LOW)'
                phys = PIN_MAP.get(p, '?')
                print('-----------------------------------------------------')
                print('*** WATER / MOISTURE CONTACT DETECTED! ***')
                print('   -> GPIO %d (Physical Pin %s) changed: %s' % (p, phys, dir_str))
                print('   -> New state: %d' % new_val)
                print('-----------------------------------------------------', flush=True)
            prev = curr
            time.sleep(0.1)
        else:
            time.sleep(0.05)
            if time.time() - last_print > 4.0:
                print('Watching pins... (Dip sensor in water or pull it out to trigger)', flush=True)
                last_print = time.time()

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Stopped.')
