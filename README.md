# Sistemas Empotrados y Ubicuos — Prácticas

Repositorio de prácticas del Máster. Todas las prácticas usan el **Kitronik Pico Robot Buggy** (Raspberry Pi Pico W) salvo P2 (ESP32), P5 (ESP32-CAM Wrover) y P6 (ESP32 + Pico W).

---

## P1 — Seguimiento de línea y control manual

**Hardware:** Kitronik Pico Robot Buggy  
**Fichero:** `P1/coche.py`

Control del buggy mediante el botón físico de la placa. El número de pulsaciones dentro de una ventana de tiempo selecciona el modo de operación:

| Pulsaciones | Modo |
|---|---|
| 1 | `FORWARD` — seguimiento de línea hacia adelante |
| 2 | `BACKWARD` — marcha atrás |
| 3+ | `STOPPED` — parado |

**Comportamiento:**
- **Seguimiento de línea:** los sensores infrarrojos del buggy detectan la línea y el robot corrige la dirección acelerando la rueda exterior en cada curva, señalizando el giro con los LEDs ámbar del lado correspondiente.
- **Obstáculos:** el sensor de ultrasonidos frontal para el robot si detecta un objeto a menos de 15 cm.
- **Buzzer:** suena de forma intermitente mientras el robot circula marcha atrás.
- **LEDs de emergencia:** en modo `STOPPED` los 4 LEDs parpadean en ámbar.

---

## P2 — Semáforos sincronizados en malla WiFi

**Hardware:** ESP32  
**Fichero:** `P2/sem.cpp`  
**Dependencias:** `painlessMesh`, `ArduinoJson`

Dos semáforos (o grupos de semáforos) se sincronizan formando una red mesh WiFi con la librería **painlessMesh**, sin necesidad de router central.

**Arquitectura:**
- Cada nodo se configura como `MASTER` o `SLAVE` mediante `#define ROLE` antes de flashear, y pertenece a un grupo (`GRP_ID`).
- El **master** gobierna la secuencia de fases (verde → ámbar → rojo) y emite su estado por broadcast cada segundo usando JSON (`ArduinoJson`).
- El **slave** escucha los mensajes del master y sincroniza su fase opuesta: cuando el master está en verde, el slave está en rojo, y viceversa.
- La fase ámbar parpadea a 150 ms. Se añade una fase `RED_HOLD` para asegurar que el grupo contrario haya asentado en rojo antes de que el otro pase a verde.
- Los tiempos configurables son: verde (20 s), ámbar (5 s), rojo (20 s).

---

## P3 — Control web del buggy con actualización OTA

**Hardware:** Kitronik Pico Robot Buggy (Pico W)  
**Ficheros:** `P3/main.py`, `P3/user_code.py`, `P3/user_code_adelantamiento.py`

Control del robot a través de una interfaz web servida desde el propio Pico W.

**Arquitectura (bootloader + user code):**
- `main.py` es el bootloader: conecta al WiFi y lanza `user_code.py` mediante `exec()`. No contiene lógica de robot.
- `user_code.py` contiene el servidor HTTP no bloqueante y el bucle de control del robot. Puede sustituirse en caliente desde la propia interfaz web (OTA).

**Interfaz web** (accesible en la IP del Pico):
- Botones **Adelante / Atrás / Averiado** para controlar el movimiento.
- Sección de **subida de código**: permite arrastrar o pegar un `.py` que reemplaza `user_code.py` en la flash y reinicia el robot automáticamente.

**Demostración del OTA:**
1. El robot arranca con `user_code.py` (control básico).
2. Desde la web se sube `user_code_adelantamiento.py` (renombrado a `user_code.py`).
3. El robot reinicia y ahora, en modo `FORWARD`, detecta obstáculos con el ultrasonidos y ejecuta una maniobra de adelantamiento automático en curva S (salir a la izquierda → pasar → volver al carril).

**Comportamiento común (ambas versiones):**
- Buzzer intermitente en marcha atrás.
- LEDs de emergencia parpadeando en ámbar en modo `STOPPED`.
- Intermitentes en el lado de la curva durante el adelantamiento.

---

## P4 — Control web con semáforo BLE y modo ahorro

**Hardware:** Kitronik Pico Robot Buggy (Pico W)  
**Ficheros:** `P4/Semaphore/parte_coche/main.py`, `P4/Semaphore/parte_coche/user_code.py`

Misma arquitectura bootloader de P3. El `user_code.py` añade dos capas sobre P3:

**Detección de semáforo WiFi:**
- El robot escanea periódicamente (cada 3 s) redes WiFi con prefijo `SEMAFORO_ROJO_`.
- Si detecta una con RSSI ≥ −75 dBm, para motores, se conecta a esa red (contraseña `mi_clave`) y entra en modo `WAITING_RED` con los 4 LEDs en rojo.
- Cuando la red del semáforo desaparece (semáforo en verde), el robot se reconecta a la red home y retoma la marcha en modo `FORWARD`.

**Modo ahorro de energía:**
- Si el robot lleva más de 2 minutos en modo `STOPPED` sin interacción, entra en modo ahorro: motores parados, LEDs apagados, buzzer en silencio y el Pico entra en `lightsleep` entre iteraciones (DT_SLEEP = 500 ms en lugar de 20 ms).
- Cualquier comando web reactiva el modo normal.

**Interfaz web:** idéntica a P3 (botones de movimiento + subida de código + reinicio).

---

## P5 — Clasificación de objetos en ESP32-CAM con Edge Impulse

**Hardware:** ESP32-CAM AI Thinker / Wrover  
**Ficheros:** `P5/OWLv2_automatic_annotate.py`, `P5/CameraWebServer/`

**Anotación automática del dataset:**
- Script `OWLv2_automatic_annotate.py` usa el modelo **OWLv2** (`google/owlv2-large-patch14-ensemble`) de Google Research para detectar objetos en imágenes y generar automáticamente las anotaciones en formato **COCO JSON**, listo para importar en Edge Impulse.
- Las clases a detectar se configuran en la lista `CLASSES` del script (en la práctica se usó la clase `"toy"`). Se puede ajustar el umbral de confianza con `CONFIDENCE_THRESHOLD`.

**Entrenamiento e inferencia:**
- El dataset anotado se sube a **Edge Impulse**, donde se entrena un modelo de clasificación/detección de objetos optimizado para microcontroladores.
- El modelo exportado se integra en el sketch de Arduino `CameraWebServer/` junto con el servidor web de la cámara (basado en el ejemplo oficial de la ESP32).
- La interfaz web de la cámara permite ver el stream en tiempo real con las inferencias superpuestas.

**Resultados:**
- La inferencia en la ESP32-CAM es lenta e inestable debido a las limitaciones de memoria y potencia de cómputo del chip.
- En navegador de escritorio o móvil (usando la API WebAssembly de Edge Impulse) el modelo funciona con precisión y latencia aceptables.

---

## P6 — Centrado del robot mediante balizas BLE

**Hardware:** Kitronik Pico Robot Buggy (Pico W) + 4× ESP32 (balizas BLE)  
**Ficheros:** `P6/coche/main.py`, `P6/balizas/baliza_inf_derecha.ino`

**Balizas BLE:**
- Cuatro ESP32 colocados en las esquinas de un cuadrado de 2,5 × 2,5 m actúan como balizas BLE usando el perfil estándar **Battery Service** (UUID `0x180F`).
- Cada baliza anuncia su nombre (`Baliza Inf-Derecha`, `Baliza Inf-Izquierda`, `Baliza Sup-Derecha`, `Baliza Sup-Izquierda`) y emite notificaciones NOTIFY cada segundo.
- La potencia de transmisión se ajusta al máximo (`ESP_PWR_LVL_P9`).

**Localización y navegación:**
- El Pico W escanea las cuatro balizas durante 3 s, recoge múltiples muestras de RSSI y aplica un filtro **EMA** (α = 0,3) para suavizar la señal.
- La distancia a cada baliza se estima con el modelo **log-distance path-loss**: `d = 10^((A − RSSI) / (10·n))` con A = −62 dBm y n = 3,5.
- Con las cuatro distancias se hace una trilateración para estimar la posición del robot en el plano y calcular el vector hacia el centro del cuadrado.
- El robot avanza, gira y corrige iterativamente hasta que estima que está a menos de 0,5 m del centro.
- El log de posición y RSSI se envía por **UDP** a un PC en la red para depuración en tiempo real.

**Resultados:**
- La localización por RSSI es intrínsecamente ruidosa: las reflexiones, la orientación de las antenas y la variabilidad del hardware ESP32 hacen que la posición estimada fluctúe considerablemente. El robot converge hacia el centro de forma aproximada pero no precisa.
