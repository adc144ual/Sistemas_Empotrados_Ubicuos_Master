from PicoAutonomousRobotics import KitronikPicoRobotBuggy
from time import sleep_ms, ticks_ms, ticks_diff

robot = KitronikPicoRobotBuggy()

# --- timing / thresholds ---
DARK_THRESHOLD = 30000    # LF sensor dark/light cutoff
OBS_LIMIT_CM   = 15       # obstacle detection distance
BTN_WINDOW_MS  = 5000     # button counting window
TICK_MS        = 300      # blink period
BASE_SPD       = 30
STEER_SPD      = 25
HORN_HZ        = 1000

# --- LED indices (Kitronik layout) ---
# 0 = front-left  1 = front-right  2 = rear-right  3 = rear-left
L_SIDE = (0, 3)
R_SIDE = (1, 2)
ALL_LEDS = (0, 1, 2, 3)

# --- colors ---
OFF    = (0, 0, 0)
AMBER  = (255, 150, 0)

# --- drive modes ---
MODE_IDLE = "STOPPED"
MODE_FWD  = "FORWARD"
MODE_REV  = "BACKWARD"

cur_mode = MODE_IDLE

# --- blink state ---
_tk       = ticks_ms()
_lit      = False

# --- button state ---
_win_open  = False
_win_start = 0
_presses   = 0
_prev_btn  = 0


def light(leds, color):
    for idx in leds:
        robot.setLED(idx, color)

def lights_off():
    light(ALL_LEDS, OFF)


def tick_blink():
    global _tk, _lit
    if ticks_diff(ticks_ms(), _tk) >= TICK_MS:
        _lit = not _lit
        _tk  = ticks_ms()


def check_button():
    global _win_open, _win_start, _presses, _prev_btn
    v    = robot.button.value()
    rose = (v == 1 and _prev_btn == 0)
    _prev_btn = v

    if rose:
        if not _win_open:
            _win_open  = True
            _win_start = ticks_ms()
            _presses   = 1
        else:
            _presses += 1
            if _presses >= 3:
                return True

    if _win_open and ticks_diff(ticks_ms(), _win_start) >= BTN_WINDOW_MS:
        return True

    return False


def decode_presses():
    global _win_open, _presses
    n          = _presses
    _win_open  = False
    _presses   = 0

    if n == 1:   return MODE_IDLE
    if n == 2:   return MODE_REV
    if n >= 3:   return MODE_FWD
    return cur_mode


def halt():
    robot.motorOn("l", "f", 0)
    robot.motorOn("r", "f", 0)

def go_fwd():
    robot.motorOn("l", "f", BASE_SPD)
    robot.motorOn("r", "f", BASE_SPD)

def go_rev():
    robot.motorOn("l", "r", BASE_SPD)
    robot.motorOn("r", "r", BASE_SPD)

def steer_right(fwd=True):
    if fwd:
        robot.motorOn("l", "f", STEER_SPD)
        robot.motorOn("r", "r", STEER_SPD)
    else:
        robot.motorOn("l", "r", STEER_SPD)
        robot.motorOn("r", "f", STEER_SPD)

def steer_left(fwd=True):
    if fwd:
        robot.motorOn("l", "r", STEER_SPD)
        robot.motorOn("r", "f", STEER_SPD)
    else:
        robot.motorOn("l", "f", STEER_SPD)
        robot.motorOn("r", "r", STEER_SPD)


def run_idle():
    halt()
    robot.silence()
    light(ALL_LEDS, AMBER if _lit else OFF)


def run_forward():
    robot.silence()
    d = robot.getDistance("f")

    if 0 < d <= OBS_LIMIT_CM:
        lv = robot.getRawLFValue("l")
        rv = robot.getRawLFValue("r")
        if lv >= DARK_THRESHOLD and rv < DARK_THRESHOLD:
            steer_left(fwd=True)
            light(L_SIDE, AMBER if _lit else OFF)
            light(R_SIDE, OFF)
        else:
            steer_right(fwd=True)
            light(R_SIDE, AMBER if _lit else OFF)
            light(L_SIDE, OFF)
        return

    cv = robot.getRawLFValue("c")
    lv = robot.getRawLFValue("l")
    rv = robot.getRawLFValue("r")

    if cv >= DARK_THRESHOLD:
        go_fwd()
        lights_off()
    elif lv < rv:
        steer_right(fwd=True)
        light(R_SIDE, AMBER if _lit else OFF)
        light(L_SIDE, OFF)
    else:
        steer_left(fwd=True)
        light(L_SIDE, AMBER if _lit else OFF)
        light(R_SIDE, OFF)


def run_reverse():
    lights_off()
    if _lit:
        robot.soundFrequency(HORN_HZ)
    else:
        robot.silence()

    d = robot.getDistance("r")
    if 0 < d <= OBS_LIMIT_CM:
        lv = robot.getRawLFValue("l")
        rv = robot.getRawLFValue("r")
        if lv >= DARK_THRESHOLD and rv < DARK_THRESHOLD:
            steer_left(fwd=False)
        else:
            steer_right(fwd=False)
        return

    cv = robot.getRawLFValue("c")
    lv = robot.getRawLFValue("l")
    rv = robot.getRawLFValue("r")

    if cv >= DARK_THRESHOLD:
        go_rev()
    elif lv < rv:
        steer_right(fwd=False)
    else:
        steer_left(fwd=False)


# --- init ---
lights_off()
robot.show()
robot.silence()
halt()

while True:
    tick_blink()

    if check_button():
        next_mode = decode_presses()
        if next_mode != cur_mode:
            halt()
            robot.silence()
            lights_off()
        cur_mode = next_mode

    if cur_mode == MODE_IDLE:
        run_idle()
    elif cur_mode == MODE_FWD:
        run_forward()
    elif cur_mode == MODE_REV:
        run_reverse()

    robot.show()
    sleep_ms(20)
