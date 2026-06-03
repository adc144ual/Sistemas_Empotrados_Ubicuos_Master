#include "painlessMesh.h"
#include <ArduinoJson.h>
#include <WiFi.h>

#define MESH_PORT     5555
#define MESH_PREFIX   "P6_TDR_ccm004"
#define MESH_PASSWORD "123456789"

#define LED_VERDE   21
#define LED_AMBAR   19
#define LED_ROJO    18

#define IS_MASTER 1
#define GRUPO     0

#define PARPADEO_AMBAR   150
#define T_AMBAR         5000
#define T_ROJO         20000
#define T_VERDE        30000

#define AP_PASS            "mi_clave"
#define MIN_ROBOTS         3
#define MIN_ROJO_MS        5000

#define TOUCH_PIN          T0
#define TOUCH_UMBRAL       40
#define PEATON_COOLDOWN    60000

painlessMesh mesh;
Scheduler gestor;

volatile int fase = -1;
unsigned long t_inicio = 0;
bool blink_flag = false;

bool wifi_ap = false;

volatile bool flag_peaton = false;
unsigned long ts_parada = 0;
bool req_servida = false;

void tx_broadcast();
void ctrl_semaforo();
void monitor_red();
void set_fase(int f);
void ap_encender();
void ap_apagar();
void IRAM_ATTR isr_touch();

Task tsk_tx(TASK_SECOND * 1, TASK_FOREVER, &tx_broadcast);
Task tsk_ctrl(PARPADEO_AMBAR, TASK_FOREVER, &ctrl_semaforo);
Task tsk_mon(TASK_SECOND * 2, TASK_FOREVER, &monitor_red);

const char* fase_str(int f) {
    switch (f) {
        case  1: return "VERDE";
        case  0: return "AMBAR";
        case -1: return "ROJO";
        case -2: return "ROJO_ESPERA";
        default: return "?";
    }
}

void IRAM_ATTR isr_touch() {
    flag_peaton = true;
}
void ap_encender() {
    if (wifi_ap) return;
    char ssid[32];
    snprintf(ssid, sizeof(ssid), "SEMAFORO_ROJO_%u", mesh.getNodeId());
    WiFi.softAP(ssid, AP_PASS);
    wifi_ap = true;
    Serial.printf("[AP ON] %s\n", ssid);
}

void ap_apagar() {
    if (!wifi_ap) return;
    WiFi.softAPdisconnect(true);
    wifi_ap = false;
    Serial.println("[AP OFF]");
}



void set_fase(int f) {
    if (fase == f) return;
    fase     = f;
    t_inicio = millis();
    blink_flag = false;

    digitalWrite(LED_ROJO,  LOW);
    digitalWrite(LED_AMBAR, LOW);
    digitalWrite(LED_VERDE, LOW);

    tsk_ctrl.setInterval(f == 0 ? PARPADEO_AMBAR : TASK_SECOND);

    if (f == -1 || f == -2) ap_encender();
    else                    ap_apagar();

    if (f == -1) {
        ts_parada  = millis();
        req_servida = false;
    }

    Serial.printf("[ESTADO][%s] -> %s\n", IS_MASTER ? "MASTER" : "SLAVE", fase_str(f));
}

void tx_broadcast() {
    StaticJsonDocument<256> doc;
    doc["id"]     = mesh.getNodeId();
    doc["grupo"]  = GRUPO;
    doc["master"] = IS_MASTER;
    doc["estado"] = fase;

    unsigned int n_robots = wifi_ap ? WiFi.softAPgetStationNum() : 0;
    doc["robots"] = n_robots;

    unsigned long dur = (fase == 1) ? T_VERDE : (fase == -1) ? T_ROJO : T_AMBAR;
    doc["tiempo"] = (long)(dur - (millis() - t_inicio)) / 1000;

    char buf[256];
    serializeJson(doc, buf);
    mesh.sendBroadcast(buf);

    Serial.printf("[TX][%s] estado=%s robots=%u restante=%ld s\n",
                  IS_MASTER ? "MASTER" : "SLAVE",
                  fase_str(fase), n_robots, doc["tiempo"].as<long>());

    tsk_tx.setInterval(random(TASK_SECOND * 1, TASK_SECOND * 3));
}

void ctrl_semaforo() {
    unsigned long elapsed = millis() - t_inicio;

    if (fase == 1) {
        digitalWrite(LED_VERDE, HIGH);
    } else if (fase == 0) {
        blink_flag = !blink_flag;
        digitalWrite(LED_AMBAR, blink_flag ? HIGH : LOW);
    } else {
        digitalWrite(LED_ROJO, HIGH);
    }

    if (!IS_MASTER) return;

    if (fase == 1 && flag_peaton && !req_servida) {
        flag_peaton = false;
        if (millis() - ts_parada >= PEATON_COOLDOWN) {
            Serial.println("[PEATON] solicitud aceptada");
            req_servida = true;
            set_fase(0);
            return;
        } else {
            unsigned long restante = (PEATON_COOLDOWN - (millis() - ts_parada)) / 1000;
            Serial.printf("[PEATON] solicitud descartada (cooldown: %lus restantes)\n", restante);
        }
    }

    if (fase == -1 && elapsed >= MIN_ROJO_MS) {
        unsigned int n_robots = wifi_ap ? WiFi.softAPgetStationNum() : 0;
        if (n_robots >= MIN_ROBOTS) {
            Serial.printf("[MASTER] %u robots esperando -> anticipando verde\n", n_robots);
            set_fase(-2);
            return;
        }
    }

    if (fase == 1 && elapsed >= T_VERDE - T_AMBAR) {
        Serial.println("[MASTER] Verde -> Ambar");
        set_fase(0);
    } else if (fase == 0 && elapsed >= T_AMBAR) {
        Serial.println("[MASTER] Ambar -> Rojo");
        set_fase(-1);
    } else if (fase == -1 && elapsed >= T_ROJO) {
        Serial.println("[MASTER] Rojo -> Rojo_Espera");
        set_fase(-2);
    } else if (fase == -2 && elapsed >= T_AMBAR) {
        Serial.println("[MASTER] Rojo_Espera -> Verde");
        set_fase(1);
    }
}

void monitor_red() {
    std::list<uint32_t> nodos = mesh.getNodeList();
    unsigned int n_robots = wifi_ap ? WiFi.softAPgetStationNum() : 0;
    Serial.printf("[VECINOS][%s] Nodos: %d | Robots: %u | Estado: %s | Topologia: %s\n",
                  IS_MASTER ? "MASTER" : "SLAVE",
                  (int)nodos.size(), n_robots, fase_str(fase),
                  mesh.subConnectionJson().c_str());
}

void rx_handler(uint32_t src, String &data) {
    Serial.printf("[RX] desde %u: %s\n", src, data.c_str());

    StaticJsonDocument<256> doc;
    if (deserializeJson(doc, data)) return;
    if (!doc.containsKey("grupo"))  return;
    if (!doc.containsKey("estado")) return;

    int  fase_remota      = doc["estado"] | 0;
    bool mismo_grupo      = (doc["grupo"].as<int>() == GRUPO);
    bool es_master        = (doc["master"] | 0) == 1;
    unsigned int robots_rx = doc["robots"] | 0;

    if (!IS_MASTER) {
        if (!es_master) return;

        int fase_esp;
        if (mismo_grupo) {
            fase_esp = fase_remota;
        } else {
            switch (fase_remota) {
                case  1:  fase_esp = -1; break;
                case  0:  fase_esp = -1; break;
                case -1:  fase_esp =  1; break;
                case -2:  fase_esp =  0; break;
                default:  return;
            }
        }

        if (fase != fase_esp) {
            Serial.printf("[SLAVE] Master %u (%s) en %s -> forzando %s\n",
                          src, mismo_grupo ? "mismo grupo" : "grupo opuesto",
                          fase_str(fase_remota), fase_str(fase_esp));
            set_fase(fase_esp);
        }
        return;
    }

    if (mismo_grupo && !es_master
        && fase == -1
        && robots_rx >= MIN_ROBOTS
        && (millis() - t_inicio) >= MIN_ROJO_MS) {
        Serial.printf("[MASTER] slave %u reporta %u robots -> anticipando verde\n",
                      src, robots_rx);
        set_fase(-2);
        return;
    }

    if (!es_master)    return;
    if (mismo_grupo)   return;

    int fase_esp;
    switch (fase_remota) {
        case  1:  fase_esp = -1; break;
        case  0:  fase_esp =  0; break;
        case -1:  fase_esp =  1; break;
        case -2:  fase_esp =  0; break;
        default:  return;
    }

    if (fase != fase_esp) {
        Serial.printf("[MASTER] Grupo opuesto %u en %s -> forzando %s\n",
                      src, fase_str(fase_remota), fase_str(fase_esp));
        set_fase(fase_esp);
    }
}

void cb_nueva_conexion(uint32_t nodo) {
    Serial.printf("[MESH] Nueva conexion: nodo=%u\n", nodo);
}



void cb_sync_reloj(int32_t offset) {
    Serial.printf("[MESH] Reloj sincronizado | tiempo=%u offset=%d\n",
                  mesh.getNodeTime(), offset);
}

void cb_cambio_red() {
    Serial.printf("[MESH] Cambio en conexiones\n");
}

void setup() {
    Serial.begin(115200);
    pinMode(LED_ROJO,  OUTPUT); digitalWrite(LED_ROJO,  LOW);
    pinMode(LED_AMBAR, OUTPUT); digitalWrite(LED_AMBAR, LOW);
    pinMode(LED_VERDE, OUTPUT); digitalWrite(LED_VERDE, LOW);

    touchAttachInterrupt(TOUCH_PIN, isr_touch, TOUCH_UMBRAL);
    Serial.printf("[TOUCH] Interrupcion tactil activada (umbral=%d)\n", TOUCH_UMBRAL);

    mesh.setDebugMsgTypes(ERROR | STARTUP | CONNECTION);
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &gestor, MESH_PORT);
    mesh.onReceive(&rx_handler);
    mesh.onNewConnection(&cb_nueva_conexion);
    mesh.onChangedConnections(&cb_cambio_red);
    mesh.onNodeTimeAdjusted(&cb_sync_reloj);

    gestor.addTask(tsk_tx);
    gestor.addTask(tsk_ctrl);
    gestor.addTask(tsk_mon);
    tsk_tx.enable();
    tsk_ctrl.enable();
    tsk_mon.enable();

    ts_parada = millis() - PEATON_COOLDOWN;

    int inicial = (GRUPO == 0) ? 1 : -1;
    set_fase(inicial);

    Serial.printf("[SETUP] nodo=%u grupo=%d rol=%s -> %s\n",
                  mesh.getNodeId(), GRUPO,
                  IS_MASTER ? "MASTER" : "SLAVE",
                  fase_str(inicial));
}

void loop() {
    mesh.update();
}
