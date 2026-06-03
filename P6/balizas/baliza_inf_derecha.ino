#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEServer.h>
#include <BLE2902.h>

#define NOMBRE_BALIZA "Baliza Inf-Derecha"

// UUIDs estándar del perfil BLE Battery Service (GATT assigned numbers)
static const BLEUUID BATTERY_SERVICE_UUID((uint16_t)0x180F);
static const BLEUUID BATTERY_LEVEL_CHAR_UUID((uint16_t)0x2A19);
static const BLEUUID BATTERY_LEVEL_DESC_UUID((uint16_t)0x2901);

BLECharacteristic batteryLevelChar(
    BATTERY_LEVEL_CHAR_UUID,
    BLECharacteristic::PROPERTY_READ | BLECharacteristic::PROPERTY_NOTIFY
);
BLEDescriptor batteryLevelDesc(BATTERY_LEVEL_DESC_UUID);

class ServerCallbacks : public BLEServerCallbacks {
    void onConnect(BLEServer* pServer) override {
        Serial.println("Cliente conectado");
    }
    void onDisconnect(BLEServer* pServer) override {
        Serial.println("Cliente desconectado");
    }
};

static uint8_t nivel = 75;

void setup() {
    Serial.begin(115200);
    Serial.printf("Iniciando baliza: %s\n", NOMBRE_BALIZA);

    // Aumentar potencia de emisión al máximo
    esp_ble_tx_power_set(ESP_BLE_PWR_TYPE_DEFAULT, ESP_PWR_LVL_P9);
    esp_ble_tx_power_set(ESP_BLE_PWR_TYPE_ADV,     ESP_PWR_LVL_P9);

    BLEDevice::init(NOMBRE_BALIZA);

    BLEServer* pServer = BLEDevice::createServer();
    pServer->setCallbacks(new ServerCallbacks());

    BLEService* batteryService = pServer->createService(BATTERY_SERVICE_UUID);
    batteryService->addCharacteristic(&batteryLevelChar);
    batteryLevelDesc.setValue("Baliza BLE IoT Master");
    batteryLevelChar.addDescriptor(&batteryLevelDesc);
    batteryLevelChar.addDescriptor(new BLE2902());

    pServer->getAdvertising()->addServiceUUID(BATTERY_SERVICE_UUID);
    batteryService->start();
    pServer->getAdvertising()->start();

    Serial.println("Baliza activa y emitiendo...");
}

void loop() {
    batteryLevelChar.setValue(&nivel, 1);
    batteryLevelChar.notify();
    delay(1000);
}
