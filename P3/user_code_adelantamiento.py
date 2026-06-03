# =============================================================
#  user_code_adelantamiento.py - Control Web + Adelantamiento
#  Práctica 3 - Sistemas Empotrados y Ubicuos
# =============================================================
#
#  Versión extendida de user_code.py con maniobra de adelantamiento
#  automático (curva en S). Se sube vía OTA desde la interfaz web
#  para demostrar la actualización en caliente del comportamiento.
#
#  Para usarlo:
#    1. Arranca con el user_code.py básico.
#    2. Desde la web, sube este fichero como user_code.py.
#    3. El robot reinicia y ahora adelanta obstáculos automáticamente.
# =============================================================

import network
import socket
import os
import machine
from time import sleep_ms, ticks_ms, ticks_diff
from PicoAutonomousRobotics import KitronikPicoRobotBuggy

# ------------------------------------------------------------------
# 1. CONFIGURACIÓN
# ------------------------------------------------------------------
CODE_FILE = "user_code.py"
BAK_FILE  = "user_code.bak"
MAX_SIZE  = 200_000

wlan = network.WLAN(network.STA_IF)
if not wlan.isconnected():
    raise RuntimeError("WiFi no conectado. Arranca desde main.py.")
ip = wlan.ifconfig()[0]
print("user_code.py: IP =", ip)

# ------------------------------------------------------------------
# 2. INICIALIZACIÓN DEL ROBOT
# ------------------------------------------------------------------
buggy = KitronikPicoRobotBuggy()

C_OFF  = (0, 0, 0)
C_WARN = (255, 150, 0)

LEDS_L = (0, 3)
LEDS_R = (1, 2)

# Adelantamiento automático (curva en S: salir → pasar → volver)
OBSTACLE_CM = 20    # umbral de detección frontal (cm)
T_CURVE     = 450   # duración de cada curva suave (ms)
T_PASS      = 1000  # tiempo en recto pasando el obstáculo (ms)
SPD_SLOW    = 15    # rueda lenta en curva
SPD_FAST    = 30    # rueda rápida en curva
SPD_CRUISE  = 25    # velocidad en recto

state    = "STOPPED"
t_blink  = ticks_ms()
blink_on = False

maniobra   = None   # None | "LEFT_OUT" | "RIGHT_LEVEL" | "PASS" | "RIGHT_IN" | "LEFT_LEVEL"
t_maniobra = 0

for i in range(4):
    buggy.setLED(i, C_OFF)
buggy.show()

# ------------------------------------------------------------------
# 3. HELPERS
# ------------------------------------------------------------------
def existe(p):
    try:
        os.stat(p)
        return True
    except OSError:
        return False

# ------------------------------------------------------------------
# 4. PÁGINA HTML
# ------------------------------------------------------------------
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
    <p>Pr&aacute;ctica 3 &mdash; Modo Adelantamiento</p>
    <div class="badge">STATE_PLACEHOLDER</div>
  </header>

  <div class="card">
    <h2>Movimiento</h2>
    <div class="ctrl-col">
      <a href="/forward" class="cbtn c-fwd">
        <svg viewBox="0 0 24 24"><path d="M12 2l8 8h-5v12H9V10H4z"/></svg>
        Adelante
      </a>
      <a href="/backward" class="cbtn c-bwd">
        <svg viewBox="0 0 24 24"><path d="M12 22l-8-8h5V2h6v12h5z"/></svg>
        Atr&aacute;s
      </a>
      <a href="/stopped" class="cbtn c-stp">
        <svg viewBox="0 0 24 24"><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10
             10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/></svg>
        Averiado
      </a>
    </div>
  </div>

  <div class="card">
    <h2>Subir c&oacute;digo (OTA)</h2>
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
    if (res.ok) {
      let tries = 0;
      const poll = setInterval(async () => {
        tries++;
        try {
          const p = await fetch('/');
          if (p.ok) { clearInterval(poll); location.href = '/'; return; }
        } catch(e) {}
        if (tries >= 30) { clearInterval(poll); location.href = '/'; }
      }, 1000);
    }
  } catch(e) {
    m.className='err'; m.textContent='Error de red: ' + e;
  }
}
</script>
</body>
</html>
"""

# ------------------------------------------------------------------
# 5. SERVIDOR HTTP (no bloqueante)
# ------------------------------------------------------------------
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("", 80))
srv.listen(1)
srv.setblocking(False)

print("HTTP en http://{}".format(ip))


def _enviar_todo(conn, data):
    vista = memoryview(data)
    total = len(data)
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
        return responder(conn, "Cuerpo incompleto ({}/{}).".format(len(body), cl), "400 Bad Request")

    try:
        code = body.decode("utf-8")
    except UnicodeError:
        return responder(conn, "El fichero debe ser UTF-8.", "400 Bad Request")

    try:
        compile(code, CODE_FILE, "exec")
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
            f.write(code)
    except Exception as e:
        return responder(conn, "Error guardando: {}".format(e), "500 Internal Server Error")

    responder(conn, "OK: {} bytes guardados. Reiniciando...".format(len(code)))
    try: conn.close()
    except Exception: pass
    sleep_ms(500)
    machine.reset()


# ------------------------------------------------------------------
# 6. FUNCIONES AUXILIARES
# ------------------------------------------------------------------
def tick_blink():
    global t_blink, blink_on
    if ticks_diff(ticks_ms(), t_blink) > 300:
        blink_on = not blink_on
        t_blink  = ticks_ms()


def procesar_http():
    global state, maniobra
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
            state = "FORWARD"
            redirigir(conn)

        elif primera.startswith("GET /backward"):
            state    = "BACKWARD"
            maniobra = None
            redirigir(conn)

        elif primera.startswith("GET /stopped"):
            state    = "STOPPED"
            maniobra = None
            redirigir(conn)

        elif primera.startswith("GET /reset"):
            responder(conn, "Reiniciando...")
            try: conn.close()
            except Exception: pass
            sleep_ms(500)
            machine.reset()

        else:
            pagina = PAGINA.replace("STATE_PLACEHOLDER", state) \
                           .replace("IP_PLACEHOLDER", ip)
            responder(conn, pagina, ctype="text/html; charset=utf-8")

    except Exception as e:
        print("procesar_http:", e)
    finally:
        try: conn.close()
        except Exception: pass


# ------------------------------------------------------------------
# 7. BUCLE PRINCIPAL
# ------------------------------------------------------------------
while True:
    tick_blink()
    procesar_http()

    if state == "BACKWARD" and blink_on:
        buggy.soundFrequency(1000)
    else:
        buggy.silence()

    # Detectar obstáculo y lanzar maniobra de adelantamiento
    if state == "FORWARD" and maniobra is None:
        d = buggy.getDistance("f")
        if 0 < d < OBSTACLE_CM:
            maniobra   = "LEFT_OUT"
            t_maniobra = ticks_ms()

    # Máquina de estados de la maniobra (curva en S)
    if maniobra is not None:
        elapsed = ticks_diff(ticks_ms(), t_maniobra)
        senal   = C_WARN if blink_on else C_OFF

        if maniobra == "LEFT_OUT":
            buggy.motorOn("l", "f", SPD_SLOW)
            buggy.motorOn("r", "f", SPD_FAST)
            for i in LEDS_L: buggy.setLED(i, senal)
            for i in LEDS_R: buggy.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "RIGHT_LEVEL"; t_maniobra = ticks_ms()

        elif maniobra == "RIGHT_LEVEL":
            buggy.motorOn("l", "f", SPD_FAST)
            buggy.motorOn("r", "f", SPD_SLOW)
            for i in LEDS_L: buggy.setLED(i, senal)
            for i in LEDS_R: buggy.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "PASS"; t_maniobra = ticks_ms()

        elif maniobra == "PASS":
            buggy.motorOn("l", "f", SPD_CRUISE)
            buggy.motorOn("r", "f", SPD_CRUISE)
            for i in range(4): buggy.setLED(i, C_OFF)
            if elapsed > T_PASS:
                maniobra = "RIGHT_IN"; t_maniobra = ticks_ms()

        elif maniobra == "RIGHT_IN":
            buggy.motorOn("l", "f", SPD_FAST)
            buggy.motorOn("r", "f", SPD_SLOW)
            for i in LEDS_R: buggy.setLED(i, senal)
            for i in LEDS_L: buggy.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = "LEFT_LEVEL"; t_maniobra = ticks_ms()

        elif maniobra == "LEFT_LEVEL":
            buggy.motorOn("l", "f", SPD_SLOW)
            buggy.motorOn("r", "f", SPD_FAST)
            for i in LEDS_R: buggy.setLED(i, senal)
            for i in LEDS_L: buggy.setLED(i, C_OFF)
            if elapsed > T_CURVE:
                maniobra = None

    elif state == "STOPPED":
        buggy.motorOn("l", "f", 0)
        buggy.motorOn("r", "f", 0)
        if blink_on:
            for i in range(4): buggy.setLED(i, C_WARN)
        else:
            for i in range(4): buggy.setLED(i, C_OFF)

    elif state == "FORWARD":
        buggy.motorOn("l", "f", 20)
        buggy.motorOn("r", "f", 20)
        for i in range(4): buggy.setLED(i, C_OFF)

    elif state == "BACKWARD":
        buggy.motorOn("l", "r", 20)
        buggy.motorOn("r", "r", 20)
        for i in range(4): buggy.setLED(i, C_OFF)

    buggy.show()
    sleep_ms(20)
