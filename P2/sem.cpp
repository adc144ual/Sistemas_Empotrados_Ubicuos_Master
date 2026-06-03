#include "painlessMesh.h"
#include <ArduinoJson.h>

// *** Cambiar antes de flashear ***
#define GRP_ID    0   // 0 → grupo A-D / E-G  |  1 → grupo C-B / H-F
#define ROLE      0   // 1 = MASTER  |  0 = SLAVE

// mesh
#define NET_ID   "P6_TDR_ccm004"
#define NET_KEY  "123456789"
#define NET_PORT  5555

// pins
#define PIN_RED  18
#define PIN_YEL  19
#define PIN_GRN  21

// phase durations (ms)
#define MS_GREEN   20000
#define MS_YELLOW   5000
#define MS_RED     20000
#define BLINK_MS     150  // yellow blink period

// phase codes: GREEN=1  YELLOW=0  RED=-1  RED_HOLD=-2
// RED_HOLD: master stays red an extra MS_YELLOW ms so the opposite group
// can cycle through yellow and settle on red before we go green.

Scheduler    scheduler;
painlessMesh mesh;

volatile int   cur_phase  = -1;
unsigned long  phase_ts   = 0;
bool           blink_state = false;

// forward declarations
void tx_broadcast();
void lights_cb();
void peers_cb();
void apply_phase(int ph);

// tasks
Task task_tx    (TASK_SECOND * 1, TASK_FOREVER, &tx_broadcast);
Task task_lights(BLINK_MS,        TASK_FOREVER, &lights_cb);
Task task_peers (TASK_SECOND * 2, TASK_FOREVER, &peers_cb);

const char* phase_str(int p) {
    switch (p) {
        case  1: return "VERDE";
        case  0: return "AMBAR";
        case -1: return "ROJO";
        case -2: return "ROJO_ESPERA";
        default: return "?";
    }
}

void apply_phase(int ph) {
    if (cur_phase == ph) return;
    cur_phase   = ph;
    phase_ts    = millis();
    blink_state = false;

    digitalWrite(PIN_RED, LOW);
    digitalWrite(PIN_YEL, LOW);
    digitalWrite(PIN_GRN, LOW);

    // yellow needs fast tick for blinking; all others use 1 s (solid LED)
    task_lights.setInterval(ph == 0 ? BLINK_MS : TASK_SECOND);

    Serial.printf("[ESTADO][%s] → %s\n", ROLE ? "MASTER" : "SLAVE", phase_str(ph));
}

void tx_broadcast() {
    StaticJsonDocument<256> jdoc;
    jdoc["id"]     = mesh.getNodeId();
    jdoc["grupo"]  = GRP_ID;
    jdoc["master"] = ROLE;
    jdoc["estado"] = cur_phase;

    unsigned long dur = (cur_phase == 1) ? MS_GREEN : (cur_phase == -1) ? MS_RED : MS_YELLOW;
    jdoc["tiempo"] = (long)(dur - (millis() - phase_ts)) / 1000;

    char buf[256];
    serializeJson(jdoc, buf);
    mesh.sendBroadcast(buf);

    Serial.printf("[TX][%s] estado=%s restante=%ld s\n",
                  ROLE ? "MASTER" : "SLAVE",
                  phase_str(cur_phase), jdoc["tiempo"].as<long>());

    task_tx.setInterval(random(TASK_SECOND * 1, TASK_SECOND * 3));
}

void lights_cb() {
    unsigned long elapsed = millis() - phase_ts;

    if (cur_phase == 1) {
        digitalWrite(PIN_GRN, HIGH);
    } else if (cur_phase == 0) {
        blink_state = !blink_state;
        digitalWrite(PIN_YEL, blink_state ? HIGH : LOW);
    } else {
        // RED (-1) and RED_HOLD (-2): solid red
        digitalWrite(PIN_RED, HIGH);
    }

    if (!ROLE) return;  // only master drives transitions

    if (cur_phase == 1 && elapsed >= MS_GREEN - MS_YELLOW) {
        Serial.println("[MASTER] Verde → Ambar");
        apply_phase(0);
    } else if (cur_phase == 0 && elapsed >= MS_YELLOW) {
        Serial.println("[MASTER] Ambar → Rojo");
        apply_phase(-1);
    } else if (cur_phase == -1 && elapsed >= MS_RED) {
        Serial.println("[MASTER] Rojo → Rojo_Espera (dando tiempo al grupo contrario)");
        apply_phase(-2);
    } else if (cur_phase == -2 && elapsed >= MS_YELLOW) {
        Serial.println("[MASTER] Rojo_Espera → Verde");
        apply_phase(1);
    }
}

void peers_cb() {
    std::list<uint32_t> peers = mesh.getNodeList();
    Serial.printf("[VECINOS][%s] Nodos: %d | Estado: %s | Topología: %s\n",
                  ROLE ? "MASTER" : "SLAVE",
                  (int)peers.size(), phase_str(cur_phase),
                  mesh.subConnectionJson().c_str());
}

// Message handler.
// SLAVE  : mirrors the master of its own group; applies inverse logic for opposite group.
// MASTER : reacts only to opposite-group masters, applying the complementary phase.
void on_rx(uint32_t src, String &payload) {
    Serial.printf("[RX] desde %u: %s\n", src, payload.c_str());

    StaticJsonDocument<256> jdoc;
    if (deserializeJson(jdoc, payload)) return;
    if (!jdoc.containsKey("grupo"))  return;
    if (!jdoc.containsKey("estado")) return;

    int  remote_ph  = jdoc["estado"] | 0;
    bool same_grp   = (jdoc["grupo"].as<int>() == GRP_ID);
    bool src_master = (jdoc["master"] | 0) == 1;

    if (!ROLE) {
        if (!src_master) return;  // slaves ignore non-master messages

        int want_ph;
        if (same_grp) {
            want_ph = remote_ph;
        } else {
            switch (remote_ph) {
                case  1:  want_ph = -1; break;
                case  0:  want_ph = -1; break;
                case -1:  want_ph =  1; break;
                case -2:  want_ph =  0; break;
                default:  return;
            }
        }

        if (cur_phase != want_ph) {
            Serial.printf("[SLAVE] Master %u (%s) en %s → forzando %s\n",
                          src, same_grp ? "mismo grupo" : "grupo opuesto",
                          phase_str(remote_ph), phase_str(want_ph));
            apply_phase(want_ph);
        }
        return;
    }

    // MASTER: only listens to opposite-group masters
    if (!src_master) return;
    if (same_grp)    return;

    int want_ph;
    switch (remote_ph) {
        case  1:  want_ph = -1; break;
        case  0:  want_ph =  0; break;
        case -1:  want_ph =  1; break;
        case -2:  want_ph =  0; break;
        default:  return;
    }

    if (cur_phase != want_ph) {
        Serial.printf("[MASTER] Grupo opuesto %u en %s → forzando %s\n",
                      src, phase_str(remote_ph), phase_str(want_ph));
        apply_phase(want_ph);
    }
}

void on_connect(uint32_t node_id) {
    Serial.printf("[MESH] Nueva conexión: nodo=%u\n", node_id);
}

void on_topology() {
    Serial.printf("[MESH] Cambio en conexiones\n");
}

void on_timesync(int32_t adj) {
    Serial.printf("[MESH] Reloj sincronizado | tiempo=%u offset=%d\n",
                  mesh.getNodeTime(), adj);
}

void setup() {
    Serial.begin(115200);
    pinMode(PIN_RED, OUTPUT); digitalWrite(PIN_RED, LOW);
    pinMode(PIN_YEL, OUTPUT); digitalWrite(PIN_YEL, LOW);
    pinMode(PIN_GRN, OUTPUT); digitalWrite(PIN_GRN, LOW);

    mesh.setDebugMsgTypes(ERROR | STARTUP | CONNECTION);
    mesh.init(NET_ID, NET_KEY, &scheduler, NET_PORT);
    mesh.onReceive(&on_rx);
    mesh.onNewConnection(&on_connect);
    mesh.onChangedConnections(&on_topology);
    mesh.onNodeTimeAdjusted(&on_timesync);

    scheduler.addTask(task_tx);
    scheduler.addTask(task_lights);
    scheduler.addTask(task_peers);
    task_tx.enable();
    task_lights.enable();
    task_peers.enable();

    int init_ph = (GRP_ID == 0) ? 1 : -1;
    apply_phase(init_ph);

    Serial.printf("[SETUP] nodo=%u grupo=%d rol=%s → %s\n",
                  mesh.getNodeId(), GRP_ID,
                  ROLE ? "MASTER" : "SLAVE",
                  phase_str(init_ph));
}

void loop() {
    mesh.update();
}

