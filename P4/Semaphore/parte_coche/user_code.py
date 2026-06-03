import network
import socket
import os
import machine
from time import sleep_ms, ticks_ms, ticks_diff
from PicoAutonomousRobotics import KitronikPicoRobotBuggy

CODE_FILE  = "user_code.py"
BAK_FILE   = "user_code.bak"
MAX_SIZE   = 200_000

WIFI_SSID  = "P6_TDR_ccm004"
WIFI_PASS  = "123456789"

SEM_PREFIX   = "SEMAFORO_ROJO_"
SEM_PASS     = "mi_clave"
MIN_RSSI     = -75
SCAN_MS      = 3000
CONN_TIMEOUT = 8

SLEEP_AFTER_MS = 120000
DT_NORMAL      = 20
DT_SLEEP       = 500

sta = network.WLAN(network.STA_IF)
if not sta.isconnected():
    raise RuntimeError("WiFi no conectado. Arranca desde main.py.")
my_ip = sta.ifconfig()[0]
print("user_code.py: IP =", my_ip)

robot = KitronikPicoRobotBuggy()

C_OFF  = (0, 0, 0)
C_WARN = (255, 150, 0)

LEDS_L = (0, 3)
LEDS_R = (1, 2)

DIST_STOP  = 20
T_CURVE    = 450
T_PASS     = 1000
SPD_SLOW   = 15
SPD_FAST   = 30
SPD_CRUISE = 25

modo       = "STOPPED"
t_blink    = ticks_ms()
blink_on   = False

maniobra   = None
t_maniobra = 0

t_scan     = ticks_ms()
sem_activo = None

t_movimiento = ticks_ms()
ahorro       = False

for i in range(4):
    robot.setLED(i, C_OFF)
robot.show()


def existe(p):
    try:
        os.stat(p)
        return True
    except OSError:
        return False


def buscar_semaforo():
    try:
        nets = sta.scan()
    except Exception as e:
        print("scan error:", e)
        return None, None
    mejor = None
    for n in nets:
        raw = n[0]
        try:
            ssid = raw.decode() if isinstance(raw, (bytes, bytearray)) else raw
        except Exception:
            continue
        rssi = n[3]
        if ssid.startswith(SEM_PREFIX) and rssi >= MIN_RSSI:
            if mejor is None or rssi > mejor[1]:
                mejor = (ssid, rssi)
    if mejor is None:
        return None, None
    return mejor


def conectar_wifi(ssid, pw, etiqueta=""):
    try:
        sta.disconnect()
    except Exception:
        pass
    sleep_ms(200)
    print("WiFi -> {} ({})".format(ssid, etiqueta or ssid))
    try:
        sta.connect(ssid, pw)
    except Exception as e:
        print("connect error:", e)
        return False
    t = CONN_TIMEOUT * 10
    while not sta.isconnected() and t > 0:
        sleep_ms(100)
        t -= 1
    if sta.isconnected():
        print("WiFi OK, IP =", sta.ifconfig()[0])
        return True
    print("WiFi FALLO ->", ssid)
    return False


PAGINA = """\
<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Buggy Control</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      min-height: 100vh;
      background: #111827;
      font-family: 'Segoe UI', sans-serif;
      color: #f1f5f9;
      padding: 1.5rem 1rem;
      display: flex; flex-direction: column; align-items: center;
    }
    header { text-align: center; margin-bottom: 1.8rem; }
    header h1 {
      font-size: 1.8rem; font-weight: 800;
      color: #f97316; letter-spacing: 0.04em; text-transform: uppercase;
    }
    header p { color: #6b7280; font-size: 0.85rem; margin-top: 0.3rem; }
    .badge {
      display: inline-block; margin-top: 0.6rem;
      background: #1f2937; border: 1px solid #374151;
      padding: 0.3rem 1rem; border-radius: 6px;
      font-size: 0.8rem; color: #f97316; font-weight: 600;
    }
    .card {
      width: 100%; max-width: 680px;
      background: #1f2937; border: 1px solid #374151;
      border-radius: 10px; padding: 1.2rem 1.4rem; margin-bottom: 1rem;
    }
    .card h2 {
      font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.08em;
      color: #9ca3af; margin-bottom: 1rem; padding-bottom: 0.5rem;
      border-bottom: 1px solid #374151;
    }
    .ctrl-col {
      display: flex; flex-direction: column;
      gap: 0.8rem; align-items: center;
    }
    .cbtn {
      display: flex; align-items: center; justify-content: center;
      gap: 0.7rem; width: 260px; padding: 0.9rem 1rem;
      border: none; border-radius: 8px;
      font-size: 1rem; font-weight: 700; color: #fff;
      text-decoration: none; cursor: pointer;
      transition: filter 0.15s, transform 0.1s;
    }
    .cbtn:hover  { filter: brightness(1.12); transform: translateY(-2px); }
    .cbtn:active { transform: scale(0.97); }
    .cbtn svg { width: 22px; height: 22px; fill: white; flex-shrink: 0; }
    .c-fwd { background: #16a34a; }
    .c-bwd { background: #2563eb; }
    .c-stp { background: #d97706; }
    .upload-box {
      border: 2px dashed #374151; border-radius: 8px;
      padding: 1rem; text-align: center; margin-bottom: 0.8rem;
    }
    input[type=file] { color: #9ca3af; }
    textarea {
      width: 100%; min-height: 120px;
      background: #111827; border: 1px solid #374151;
      border-radius: 6px; color: #f1f5f9;
      font-family: 'Consolas', monospace; font-size: 0.8rem;
      padding: 0.7rem; resize: vertical;
    }
    .row { display: flex; gap: 0.6rem; flex-wrap: wrap; margin-top: 0.7rem; }
    .abtn {
      flex: 1; min-width: 130px; padding: 0.7rem;
      border: none; border-radius: 7px;
      font-size: 0.85rem; font-weight: 600; color: #fff;
      cursor: pointer; transition: filter 0.15s, transform 0.1s;
    }
    .abtn:hover  { filter: brightness(1.12); transform: translateY(-2px); }
    .abtn:active { transform: scale(0.97); }
    .ab-up  { background: #7c3aed; }
    .ab-clr { background: #4b5563; }
    .ab-rst { background: #059669; }
    .ab-rec { background: #dc2626; }
    #msg {
      display: none; margin-top: 0.7rem; padding: 0.6rem;
      border-radius: 6px; font-size: 0.8rem;
      font-family: 'Consolas', monospace; word-break: break-word;
    }
    .ok  { background: rgba(16,185,129,.15); border: 1px solid #10b981; }
    .err { background: rgba(220,38,38,.15);  border: 1px solid #dc2626; }
    footer { color: #374151; font-size: 0.7rem; margin-top: 0.5rem; }
  </style>
</head>
<body>
  <header>
    <h1>Buggy Control</h1>
    <p>Sistemas Empotrados &mdash; Kitronik Robot</p>
    <div class="badge">STATE_PLACEHOLDER</div>
  </header>

  <div class="card">
    <h2>Movimiento</h2>
    <div class="ctrl-col">
      <a href="/backward" class="cbtn c-bwd">
        <svg viewBox="0 0 24 24"><path d="M12 22l-8-8h5V2h6v12h5z"/></svg>
        Atr&aacute;s
      </a>
      <a href="/stopped" class="cbtn c-stp">
        <svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10
             10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
        Averiado
      </a>
      <a href="/forward" class="cbtn c-fwd">
        <svg viewBox="0 0 24 24"><path d="M12 2l8 8h-5v12H9V10H4z"/></svg>
        Adelante
      </a>
    </div>
  </div>

  <div class="card">
    <h2>Subir c&oacute;digo</h2>
    <div class="upload-box">
      <input type="file" id="codefile" accept=".py,text/plain">
    </div>
    <textarea id="codetext" placeholder="# O pega aqu&iacute; el c&oacute;digo..."></textarea>
    <div class="row">
      <button class="abtn ab-up"  onclick="upload()">Subir y reiniciar</button>
      <button class="abtn ab-clr" onclick="document.getElementById('codetext').value='';document.getElementById('codefile').value='';">Limpiar</button>
    </div>
    <div id="msg"></div>
  </div>

  <div class="card">
    <h2>Sistema</h2>
    <div class="row">
      <button class="abtn ab-rst" onclick="location.href='/reset'">Reiniciar</button>
      <button class="abtn ab-rec" onclick="if(confirm('Borrar user_code.py y entrar en recovery?'))location.href='/go-recovery'">Recovery</button>
    </div>
  </div>

  <footer>IP: IP_PLACEHOLDER</footer>

<script>
async function upload() {
  const f = document.getElementById('codefile');
  const t = document.getElementById('codetext');
  const m = document.getElementById('msg');
  let code = '';
  if (f.files.length > 0)             code = await f.files[0].text();
  else if (t.value.trim().length > 0) code = t.value;
  else {
    m.style.display='block'; m.className='err';
    m.textContent='Selecciona fichero o pega codigo.'; return;
  }
  m.style.display='block'; m.className='';
  m.textContent='Subiendo (' + code.length + ' bytes)...';
  try {
    const res = await fetch('/upload', {
      method: 'POST',
      headers: {'Content-Type': 'text/plain; charset=utf-8'},
      body: code
    });
    const txt = await res.text();
    m.className = res.ok ? 'ok' : 'err';
    m.textContent = txt;
    if (res.ok) setTimeout(() => location.href = '/reset', 1500);
  } catch(e) {
    m.className='err'; m.textContent='Error de red: ' + e;
  }
}
</script>
</body>
</html>
"""


def _enviar_todo(conn, data):
    vista  = memoryview(data)
    total  = len(data)
    enviado = 0
    while enviado < total:
        try:
            n = conn.send(vista[enviado:])
        except OSError:
            return
        if n is None or n <= 0:
            return
        enviado += n


def responder(conn, body, status="200 OK", ctype="text/plain; charset=utf-8"):
    if isinstance(body, str):
        body = body.encode("utf-8")
    hdr = "HTTP/1.1 {}\r\nContent-Type: {}\r\nConnection: close\r\nContent-Length: {}\r\n\r\n".format(
        status, ctype, len(body)
    )
    _enviar_todo(conn, hdr.encode("utf-8"))
    _enviar_todo(conn, body)


def redirigir(conn, destino="/"):
    hdr = "HTTP/1.1 302 Found\r\nLocation: {}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".format(destino)
    _enviar_todo(conn, hdr.encode("utf-8"))


def procesar_subida(conn, hdrs, body_ini):
    cl = 0
    for linea in hdrs.split("\r\n"):
        if linea.lower().startswith("content-length:"):
            try:
                cl = int(linea.split(":", 1)[1].strip())
            except ValueError:
                cl = 0
            break
    if cl <= 0:
        return responder(conn, "Falta Content-Length.", "400 Bad Request")
    if cl > MAX_SIZE:
        return responder(conn, "Fichero demasiado grande.", "413 Payload Too Large")

    body = body_ini
    conn.settimeout(3.0)
    while len(body) < cl:
        try:
            chunk = conn.recv(min(2048, cl - len(body)))
        except Exception:
            break
        if not chunk:
            break
        body += chunk
    if len(body) < cl:
        return responder(conn, "Cuerpo incompleto.", "400 Bad Request")

    try:
        codigo = body.decode("utf-8")
    except UnicodeError:
        return responder(conn, "El fichero debe ser UTF-8.", "400 Bad Request")

    try:
        compile(codigo, CODE_FILE, "exec")
    except SyntaxError as e:
        return responder(conn, "SyntaxError: {}".format(e), "400 Bad Request")
    except Exception as e:
        return responder(conn, "Error compilando: {}".format(e), "400 Bad Request")

    if existe(CODE_FILE):
        try:
            with open(CODE_FILE) as viejo, open(BAK_FILE, "w") as nuevo:
                nuevo.write(viejo.read())
        except Exception as e:
            print("No pude crear backup:", e)

    try:
        with open(CODE_FILE, "w") as f:
            f.write(codigo)
    except Exception as e:
        return responder(conn, "Error guardando: {}".format(e), "500 Internal Server Error")

    responder(conn, "OK: {} bytes guardados. Reiniciando...".format(len(codigo)))


srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("", 80))
srv.listen(1)
srv.setblocking(False)
print("HTTP en http://{}".format(my_ip))


def tick_blink():
    global t_blink, blink_on
    if ticks_diff(ticks_ms(), t_blink) > 300:
        blink_on = not blink_on
        t_blink  = ticks_ms()


def reabrir_srv():
    global srv, my_ip
    try:
        srv.close()
    except Exception:
        pass
    my_ip = sta.ifconfig()[0]
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("", 80))
    srv.listen(1)
    srv.setblocking(False)
    print("HTTP reabierto en http://{}".format(my_ip))


def modo_espera(ssid, rssi):
    global modo, sem_activo, maniobra
    print("[SEM] {} ({} dBm) -> STOP".format(ssid, rssi))
    modo     = "WAITING_RED"
    maniobra = None
    robot.motorOn("l", "f", 0)
    robot.motorOn("r", "f", 0)
    robot.silence()
    if conectar_wifi(ssid, SEM_PASS, etiqueta="SEMAFORO"):
        sem_activo = ssid
        reabrir_srv()
    else:
        sem_activo = None


def modo_libre():
    global modo, sem_activo, t_movimiento
    print("[SEM] AP apagado -> VERDE, sigo")
    modo = "FORWARD"
    if conectar_wifi(WIFI_SSID, WIFI_PASS, etiqueta="HOME"):
        reabrir_srv()
    sem_activo   = None
    t_movimiento = ticks_ms()


def modo_ahorro():
    global ahorro
    if ahorro:
        return
    print("[POWER] modo ahorro activado")
    ahorro = True
    robot.motorOn("l", "f", 0)
    robot.motorOn("r", "f", 0)
    robot.silence()
    for i in range(4):
        robot.setLED(i, C_OFF)
    robot.show()


def modo_activo():
    global ahorro, t_movimiento
    if not ahorro:
        return
    print("[POWER] saliendo del modo ahorro")
    ahorro       = False
    t_movimiento = ticks_ms()


def procesar_http():
    global modo, maniobra, t_movimiento
    try:
        conn, addr = srv.accept()
    except OSError:
        return

    try:
        conn.settimeout(0.8)
        try:
            raw = conn.recv(4096)
        except Exception:
            conn.close(); return
        if not raw:
            conn.close(); return

        try:
            sep    = raw.index(b"\r\n\r\n")
            hbytes = raw[:sep]
            bbytes = raw[sep + 4:]
        except ValueError:
            hbytes = raw; bbytes = b""

        try:
            req = hbytes.decode("utf-8")
        except UnicodeError:
            conn.close(); return

        primera = req.split("\r\n", 1)[0]

        if primera.startswith("POST /upload"):
            procesar_subida(conn, req, bbytes)

        elif primera.startswith("GET /forward"):
            if modo == "WAITING_RED":
                modo_libre()
            modo_activo()
            modo = "FORWARD"
            t_movimiento = ticks_ms()
            redirigir(conn)

        elif primera.startswith("GET /backward"):
            if modo == "WAITING_RED":
                modo_libre()
            modo_activo()
            modo     = "BACKWARD"
            maniobra = None
            t_movimiento = ticks_ms()
            redirigir(conn)

        elif primera.startswith("GET /stopped"):
            if modo == "WAITING_RED":
                modo_libre()
            modo_activo()
            modo     = "STOPPED"
            maniobra = None
            redirigir(conn)

        elif primera.startswith("GET /reset"):
            responder(conn, "Reiniciando...")
            try: conn.close()
            except Exception: pass
            sleep_ms(500)
            machine.reset()

        elif primera.startswith("GET /restore"):
            if existe(BAK_FILE):
                try:
                    with open(BAK_FILE) as s, open(CODE_FILE, "w") as d:
                        d.write(s.read())
                    responder(conn, "Backup restaurado.")
                except Exception as e:
                    responder(conn, "Error: {}".format(e), "500 Internal Server Error")
            else:
                responder(conn, "Sin backup.", "404 Not Found")

        elif primera.startswith("GET /go-recovery"):
            try:
                os.remove(CODE_FILE)
            except OSError:
                pass
            responder(conn, "Entrando en recovery...")
            try: conn.close()
            except Exception: pass
            sleep_ms(500)
            machine.reset()

        else:
            etiqueta = modo + (" — AHORRO" if ahorro else "")
            pagina   = PAGINA.replace("STATE_PLACEHOLDER", etiqueta) \
                             .replace("IP_PLACEHOLDER", my_ip)
            responder(conn, pagina, ctype="text/html; charset=utf-8")

    except Exception as e:
        print("procesar_http:", e)
    finally:
        try: conn.close()
        except Exception: pass


while True:
    tick_blink()
    procesar_http()

    if (not ahorro
            and modo == "STOPPED"
            and ticks_diff(ticks_ms(), t_movimiento) > SLEEP_AFTER_MS):
        modo_ahorro()

    if ahorro:
        try:
            machine.lightsleep(DT_SLEEP)
        except Exception:
            sleep_ms(DT_SLEEP)
        continue

    if ticks_diff(ticks_ms(), t_scan) > SCAN_MS:
        t_scan = ticks_ms()
        if modo == "FORWARD" and maniobra is None:
            ssid, rssi = buscar_semaforo()
            if ssid is not None:
                modo_espera(ssid, rssi)
        elif modo == "WAITING_RED":
            ssid, rssi = buscar_semaforo()
            if sem_activo is not None:
                if ssid != sem_activo:
                    modo_libre()
            else:
                if ssid is None:
                    modo_libre()

    if modo == "BACKWARD" and blink_on:
        robot.soundFrequency(1000)
    else:
        robot.silence()

    if modo == "FORWARD" and maniobra is None:
        d = robot.getDistance("f")
        if 0 < d < DIST_STOP:
            maniobra   = "LEFT_OUT"
            t_maniobra = ticks_ms()

    if maniobra is not None:
        elapsed = ticks_diff(ticks_ms(), t_maniobra)
        senal   = C_WARN if blink_on else C_OFF

        if maniobra == "LEFT_OUT":
            robot.motorOn("l", "f", SPD_SLOW)
            robot.motorOn("r", "f", SPD_FAST)
            for i in LEDS_L: robot.setLED(i, senal)
            for i in LEDS_R: robot.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "RIGHT_LEVEL"; t_maniobra = ticks_ms()

        elif maniobra == "RIGHT_LEVEL":
            robot.motorOn("l", "f", SPD_FAST)
            robot.motorOn("r", "f", SPD_SLOW)
            for i in LEDS_L: robot.setLED(i, senal)
            for i in LEDS_R: robot.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "PASS"; t_maniobra = ticks_ms()

        elif maniobra == "PASS":
            robot.motorOn("l", "f", SPD_CRUISE)
            robot.motorOn("r", "f", SPD_CRUISE)
            for i in range(4): robot.setLED(i, C_OFF)
            if elapsed > T_PASS:
                maniobra = "RIGHT_IN"; t_maniobra = ticks_ms()

        elif maniobra == "RIGHT_IN":
            robot.motorOn("l", "f", SPD_FAST)
            robot.motorOn("r", "f", SPD_SLOW)
            for i in LEDS_R: robot.setLED(i, senal)
            for i in LEDS_L: robot.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "LEFT_LEVEL"; t_maniobra = ticks_ms()

        elif maniobra == "LEFT_LEVEL":
            robot.motorOn("l", "f", SPD_SLOW)
            robot.motorOn("r", "f", SPD_FAST)
            for i in LEDS_R: robot.setLED(i, senal)
            for i in LEDS_L: robot.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = None

    elif modo == "WAITING_RED":
        robot.motorOn("l", "f", 0)
        robot.motorOn("r", "f", 0)
        for i in range(4):
            robot.setLED(i, (255, 0, 0))

    elif modo == "STOPPED":
        robot.motorOn("l", "f", 0)
        robot.motorOn("r", "f", 0)
        if blink_on:
            for i in range(4): robot.setLED(i, C_WARN)
        else:
            for i in range(4): robot.setLED(i, C_OFF)

    elif modo == "FORWARD":
        robot.motorOn("l", "f", 20)
        robot.motorOn("r", "f", 20)
        for i in range(4): robot.setLED(i, C_OFF)

    elif modo == "BACKWARD":
        robot.motorOn("l", "r", 20)
        robot.motorOn("r", "r", 20)
        for i in range(4): robot.setLED(i, C_OFF)

    robot.show()
    sleep_ms(DT_NORMAL)
