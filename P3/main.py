# =============================================================
#  main.py - BOOTLOADER  (Kitronik Robot Buggy - Pico W)
#  Práctica 3 - Sistemas Empotrados y Ubicuos
# =============================================================
#
#  FUNCIÓN DE ESTE FICHERO:
#    1. Conecta a WiFi.
#    2. Ejecuta user_code.py pasándole la conexión ya activa.
# =============================================================

import network, time, os, sys, machine
from time import sleep_ms

# ------------------------------------------------------------------
#  CONFIGURACIÓN
# ------------------------------------------------------------------
SSID            = "P6_TDR_ccm004"
PASSWORD        = "123456789"
USER_CODE_FILE  = "user_code.py"

# ------------------------------------------------------------------
#  WIFI
# ------------------------------------------------------------------
wlan = network.WLAN(network.STA_IF)
wlan.active(True)
wlan.connect(SSID, PASSWORD)

print("Conectando a WiFi '{}' ...".format(SSID))
_t = 30
while not wlan.isconnected() and _t > 0:
    print(".", end="")
    time.sleep(1)
    _t -= 1
print("")

if wlan.isconnected():
    ip = wlan.ifconfig()[0]
    _t2 = 10
    while ip == "0.0.0.0" and _t2 > 0:
        time.sleep(0.5)
        ip = wlan.ifconfig()[0]
        _t2 -= 1
    time.sleep(1)
    print("WiFi conectado. IP =", ip)
else:
    ip = "0.0.0.0"
    print("WiFi NO conectado tras 30s. Revisa SSID/contraseña.")

# ------------------------------------------------------------------
#  EJECUTAR user_code.py
# ------------------------------------------------------------------
print("Ejecutando", USER_CODE_FILE, "...")
try:
    with open(USER_CODE_FILE) as _f:
        _code = _f.read()
    exec(_code, globals())
except KeyboardInterrupt:
    raise
except Exception as _e:
    print("Error en {}: {}".format(USER_CODE_FILE, _e))
    sys.print_exception(_e)
    sleep_ms(5000)
    machine.reset()
