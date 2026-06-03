import bluetooth
import time
import math
import network
import socket as _socket
from PicoAutonomousRobotics import KitronikPicoRobotBuggy

# --- Remote logging over UDP ---
NET_SSID     = "P6_TDR_ccm004"
NET_PASS     = "123456789"
HOST_ADDR    = " 192.168.137.1"
UDP_PORT     = 9999
CONN_TIMEOUT = 10

_conn_ok    = False
_udp_sock   = None
_base_print = print


def emit(*args, **kwargs):
    msg = " ".join(str(a) for a in args)
    _base_print(msg, **kwargs)
    if _conn_ok and _udp_sock:
        try:
            _udp_sock.sendto(msg.encode("utf-8")[:1400], (HOST_ADDR, UDP_PORT))
        except Exception:
            pass

print = emit

# --- Robot (Kitronik SC5335) ---
buggy = KitronikPicoRobotBuggy()

# --- LED palette (R, G, B) ---
LED_OFF    = (0, 0, 0)
LED_GREEN  = (0, 255, 0)
LED_YELLOW = (255, 150, 0)
LED_RED    = (255, 0, 0)
LED_BLUE   = (0, 0, 255)
LED_PURPLE = (180, 0, 255)

# --- Beacon layout ---
SQUARE_SIDE = 2.5
BEACON_POS = {
    "Baliza Inf-Izquierda": (0.0,         0.0),
    "Baliza Inf-Derecha":   (SQUARE_SIDE, 0.0),
    "Baliza Sup-Izquierda": (0.0,         SQUARE_SIDE),
    "Baliza Sup-Derecha":   (SQUARE_SIDE, SQUARE_SIDE),
}
TARGET_POS = (SQUARE_SIDE / 2, SQUARE_SIDE / 2)

# --- Log-distance path-loss: RSSI = A - 10·n·log10(d) ---
RSSI_1M = -62.0
PATH_N  = 3.5

# --- Navigation parameters ---
SPEED           = 30
FWD_TIME_MS     = 500
TURN45_MS       = 250
TURN90_MS       = 500
TURN180_MS      = 1000
CENTER_TOL_M    = 0.5
RSSI_SPREAD_THR = 7.0
CONFIRM_COUNT   = 4
SAFETY_DIST_CM  = 15
SCAN_DUR_MS     = 3000
BLE_VERBOSE     = False

EMA_ALPHA   = 0.3
IMPROVE_THR = 0.3
WORSEN_THR  = 0.4
MAX_AWAY    = 2

BEACON_NAMES = list(BEACON_POS.keys())

# --- Motion primitives ---
def stop_motors():
    buggy.motorOff("l")
    buggy.motorOff("r")

def update_leds(c):
    for idx in range(4):
        buggy.setLED(idx, c)
    buggy.show()

def move_forward():
    buggy.motorOn("l", "f", SPEED)
    buggy.motorOn("r", "f", SPEED)

def turn_right():
    buggy.motorOn("l", "f", SPEED)
    buggy.motorOn("r", "r", SPEED)

def turn_left():
    buggy.motorOn("l", "r", SPEED)
    buggy.motorOn("r", "f", SPEED)

def move_back():
    buggy.motorOn("l", "r", SPEED)
    buggy.motorOn("r", "r", SPEED)

def obstacle_ahead():
    d = buggy.getDistance("f")
    return 0 < d <= SAFETY_DIST_CM

# --- BLE helpers ---
def _parse_adv_name(adv_data):
    i = 0
    while i < len(adv_data):
        ln = adv_data[i]
        if ln == 0:
            break
        tp = adv_data[i + 1]
        if tp in (0x08, 0x09):
            try:
                return bytes(adv_data[i + 2:i + 1 + ln]).decode("utf-8")
            except:
                return None
        i += 1 + ln
    return None

def scan_beacons(dur_ms=SCAN_DUR_MS):
    hits    = {}
    dbg_map = {}

    ble = bluetooth.BLE()
    ble.active(True)

    def callback(event, data):
        if event == 5:
            addr_type, addr, adv_type, rssi, adv_data = data
            name = _parse_adv_name(adv_data)
            if BLE_VERBOSE and name:
                dbg_map[name] = rssi
            if name and name in BEACON_POS:
                hits.setdefault(name, []).append(rssi)

    ble.irq(callback)
    ble.gap_scan(dur_ms, 30000, 30000, True)
    time.sleep_ms(dur_ms + 200)
    ble.gap_scan(None)

    if BLE_VERBOSE:
        print(f"  [DEBUG] dispositivos con nombre: {len(dbg_map)}")
        for n, r in dbg_map.items():
            print(f"    · '{n}' (RSSI {r} dBm)")

    avg_rssi = {}
    for name in BEACON_NAMES:
        samples = hits.get(name, [])
        if samples:
            avg_rssi[name] = sum(samples) / len(samples)
        else:
            avg_rssi[name] = None

    return avg_rssi

# --- RSSI → distance (log-distance path loss) ---
def rssi_to_dist(rssi, A):
    return 10 ** ((A - rssi) / (10 * PATH_N))

# --- Trilateration ---
# Beacons at (0,0),(L,0),(0,L),(L,L); subtracting pairs linearises the system.
# x solved from two horizontal pairs, y from two vertical pairs; clamped to square.
def trilaterate(dists):
    L   = SQUARE_SIDE
    d00 = dists["Baliza Inf-Izquierda"]
    d10 = dists["Baliza Inf-Derecha"]
    d01 = dists["Baliza Sup-Izquierda"]
    d11 = dists["Baliza Sup-Derecha"]

    cap = 2 * L
    d00 = min(d00, cap)
    d10 = min(d10, cap)
    d01 = min(d01, cap)
    d11 = min(d11, cap)

    x_bot = (d00 ** 2 - d10 ** 2 + L ** 2) / (2 * L)
    x_top = (d01 ** 2 - d11 ** 2 + L ** 2) / (2 * L)
    x = (x_bot + x_top) / 2

    y_lft = (d00 ** 2 - d01 ** 2 + L ** 2) / (2 * L)
    y_rgt = (d10 ** 2 - d11 ** 2 + L ** 2) / (2 * L)
    y = (y_lft + y_rgt) / 2

    margin = 0.5 * L
    if x < -margin or x > L + margin or y < -margin or y > L + margin:
        return None

    x = max(0.0, min(L, x))
    y = max(0.0, min(L, y))
    return x, y

def dist_to_target(pos):
    dx = TARGET_POS[0] - pos[0]
    dy = TARGET_POS[1] - pos[1]
    return math.sqrt(dx * dx + dy * dy)

# --- Full scan → distances → position ---
def get_position():
    raw_rssi = scan_beacons()

    if any(v is None for v in raw_rssi.values()):
        missing = [n for n, v in raw_rssi.items() if v is None]
        print(f"  Faltan balizas: {missing}")
        return None

    dists  = {n: rssi_to_dist(raw_rssi[n], RSSI_1M) for n in BEACON_NAMES}
    spread = max(raw_rssi.values()) - min(raw_rssi.values())
    print(f"  Spread RSSI: {spread:.1f} dBm")
    print("  RSSI / distancia estimada:")
    for n in BEACON_NAMES:
        print(f"    {n}: {raw_rssi[n]:.1f} dBm → {dists[n]:.2f} m")

    raw_pos = trilaterate(dists)
    if raw_pos is None:
        print("  Posición trilaterada inválida (descartada)")
        return None
    print(f"  Posición cruda: ({raw_pos[0]:.2f}, {raw_pos[1]:.2f}) m")
    return raw_pos, spread

# --- EMA-filtered gradient descent toward square centre ---
def run():
    update_leds(LED_OFF)
    print("=" * 50)
    print("Localización BLE — Objetivo A (centro del cuadrado)")
    print(f"Cuadrado de {SQUARE_SIDE} m. Centro en ({TARGET_POS[0]:.1f}, {TARGET_POS[1]:.1f}) m")
    print(f"Tolerancia: {CENTER_TOL_M} m | A={RSSI_1M} n={PATH_N}")
    print("=" * 50)

    filt_pos    = None
    prev_err    = None
    center_hits = 0
    away_count  = 0
    skip_count  = 0

    while True:
        print("\n--- Escaneando balizas ---")
        update_leds(LED_BLUE)
        result = get_position()

        if result is None:
            skip_count += 1
            stop_motors()
            update_leds(LED_RED)
            if skip_count >= 3:
                print("  Muchos descartes → reset del filtro de posición")
                filt_pos   = None
                prev_err   = None
                skip_count = 0
            time.sleep(1)
            continue
        skip_count = 0
        raw_pos, spread = result

        if filt_pos is None:
            filt_pos = raw_pos
        else:
            a = EMA_ALPHA
            filt_pos = (a * raw_pos[0] + (1 - a) * filt_pos[0],
                        a * raw_pos[1] + (1 - a) * filt_pos[1])

        dist_err = dist_to_target(filt_pos)
        print(f"  Posición filtrada: ({filt_pos[0]:.2f}, {filt_pos[1]:.2f}) m")
        print(f"  Distancia al centro: {dist_err:.2f} m")

        geom_ok = dist_err < CENTER_TOL_M
        sym_ok  = spread < RSSI_SPREAD_THR
        if geom_ok and sym_ok:
            center_hits += 1
            stop_motors()
            update_leds(LED_GREEN)
            print(f"  ✓ Centrado ({center_hits}/{CONFIRM_COUNT} confirmaciones)")
            if center_hits >= CONFIRM_COUNT:
                print(f"\n¡Centro alcanzado!  d={dist_err:.2f} m, spread={spread:.1f} dBm")
                buggy.beepHorn()
                break
            time.sleep(1)
            prev_err = dist_err
            continue

        if center_hits > 0:
            reasons = []
            if not geom_ok:
                reasons.append(f"err={dist_err:.2f}>{CENTER_TOL_M}")
            if not sym_ok:
                reasons.append(f"spread={spread:.1f}>{RSSI_SPREAD_THR}")
            print(f"  ✗ Falsa alarma de centrado ({', '.join(reasons)})")
        center_hits = 0

        if prev_err is None:
            cmd = "adelante"
        elif dist_err < prev_err - IMPROVE_THR:
            cmd = "adelante"
            away_count = 0
        elif dist_err > prev_err + WORSEN_THR:
            away_count += 1
            if away_count >= MAX_AWAY:
                cmd = "girar_180"
                away_count = 0
            else:
                cmd = "girar_90"
        else:
            cmd = "adelante"

        prev_dbg = f"{prev_err:.2f}" if prev_err is not None else "N/A"
        print(f"  Acción: {cmd}  (err={dist_err:.2f}, prev={prev_dbg}, alej={away_count})")

        if cmd == "adelante" and obstacle_ahead():
            stop_motors()
            update_leds(LED_RED)
            print("  Obstáculo a <15 cm — giro 45° y reintento")
            turn_right()
            time.sleep_ms(TURN45_MS)
            stop_motors()
            prev_err = dist_err
            continue

        if cmd == "adelante":
            update_leds(LED_YELLOW)
            move_forward()
            time.sleep_ms(FWD_TIME_MS)
        elif cmd == "girar_90":
            update_leds(LED_PURPLE)
            turn_right()
            time.sleep_ms(TURN90_MS)
        elif cmd == "girar_180":
            update_leds(LED_PURPLE)
            turn_right()
            time.sleep_ms(TURN180_MS)

        stop_motors()
        time.sleep_ms(200)
        prev_err = dist_err
        prev_err = dist_err

    update_leds(LED_GREEN)

run()
