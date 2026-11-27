/**
 * Remote PC: ESP32 Wake-on-LAN & MQTT Outbound Receiver Firmware
 * 
 * Hardware: Any standard ESP32 development board (WROOM-32 / NodeMCU ESP32)
 * Function:
 *  - Connects to local 2.4 GHz Wi-Fi.
 *  - Non-blocking infinite retry for Wi-Fi (5s for 1st minute, then 30s).
 *  - Dynamic subnet broadcast IP (localIP | ~subnetMask).
 *  - Connects via TLS (port 8883) to cloud Mosquitto broker with IP-based private CA cert.
 *  - Non-blocking infinite retry for MQTT with stepped backoff (5s -> 10s -> 30s -> 60s, capped at 60s).
 *  - Hardware/task watchdog timer (30s) auto-resets if loop freezes.
 *  - Sets LWT: remotepc/<device_id>/esp/status = "offline" (retained).
 *  - On connect: publishes "online" to remotepc/<device_id>/esp/status (retained).
 *  - Subscribes to remotepc/<device_id>/cmd.
 *  - On "wake" command: sends 3x UDP WoL magic packets (ports 9 & 7) to target PC MAC.
 *  - Publishes "wake_sent" to remotepc/<device_id>/esp/status.
 *  - Zero hardcoded credentials: fully configured over serial via JSON provisioning protocol.
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <WiFiUdp.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include <esp_task_wdt.h>

// Status LED (GPIO 2 on most ESP32 boards)
#define LED_PIN 2

// Watchdog timeout in seconds
#define WDT_TIMEOUT_SECONDS 30

Preferences prefs;
WiFiClientSecure secureClient;
PubSubClient mqttClient(secureClient);
WiFiUDP udp;

// Configuration variables stored in NVS
String wifiSSID = "";
String wifiPass = "";
String brokerHost = "";
int brokerPort = 8883;
String mqttUser = "";
String mqttPass = "";
String pcMacStr = "";
String deviceId = "default";
String caCert = "";

uint8_t targetMac[6] = {0};
bool isConfigured = false;
bool targetMacValid = false;

// Serial receive buffer
String serialInput = "";

// Timing and Non-Blocking State Machine
unsigned long lastBlinkTime = 0;
bool ledState = false;

// Wi-Fi Reconnect State (never halt/deep-sleep: 5s for 1st min, 30s after)
bool wifiWasConnected = false;
unsigned long wifiDisconnectStart = 0;
unsigned long lastWifiAttempt = 0;

// MQTT Reconnect Backoff (5s -> 10s -> 30s -> 60s, capped at 60s)
const unsigned long MQTT_BACKOFF_MS[] = {5000, 10000, 30000, 60000};
const int MQTT_BACKOFF_STEPS = sizeof(MQTT_BACKOFF_MS) / sizeof(MQTT_BACKOFF_MS[0]);
int mqttBackoffIndex = 0;
unsigned long lastMqttAttempt = 0;

IPAddress calculateBroadcast(IPAddress ip, IPAddress subnet) {
    IPAddress broadcast;
    for (int i = 0; i < 4; i++) {
        broadcast[i] = ip[i] | (~subnet[i]);
    }
    return broadcast;
}

bool parseMacAddress(const char* macStr, uint8_t mac[6]) {
    int v[6];
    if (sscanf(macStr, "%x:%x:%x:%x:%x:%x", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) == 6 ||
        sscanf(macStr, "%x-%x-%x-%x-%x-%x", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) == 6) {
        for (int i = 0; i < 6; i++) {
            mac[i] = (uint8_t)v[i];
        }
        return true;
    }
    return false;
}

void sendWakeOnLan() {
    if (!targetMacValid) {
        Serial.println(F("[WoL] Error: Target MAC address is invalid or not configured."));
        return;
    }

    IPAddress broadcast = calculateBroadcast(WiFi.localIP(), WiFi.subnetMask());
    Serial.printf("[WoL] Target MAC: %s -> Broadcast IP: %s\n", pcMacStr.c_str(), broadcast.toString().c_str());

    // 102 byte magic packet: 6x 0xFF followed by 16 repetitions of target MAC
    uint8_t packet[102];
    memset(packet, 0xFF, 6);
    for (int i = 0; i < 16; i++) {
        memcpy(&packet[6 + i * 6], targetMac, 6);
    }

    // Transmit 3 times spaced by 100ms on port 9 and port 7
    for (int burst = 1; burst <= 3; burst++) {
        udp.beginPacket(broadcast, 9);
        udp.write(packet, sizeof(packet));
        udp.endPacket();

        udp.beginPacket(broadcast, 7);
        udp.write(packet, sizeof(packet));
        udp.endPacket();

        Serial.printf("[WoL] Burst %d/3 sent (ports 9 & 7)\n", burst);
        delay(100);
        esp_task_wdt_reset();
    }

    // Acknowledge via MQTT
    String statusTopic = "nexwake/" + deviceId + "/esp/status";
    mqttClient.publish(statusTopic.c_str(), "wake_sent", false);
    Serial.println(F("[WoL] Ack 'wake_sent' published to MQTT."));
}

void mqttCallback(char* topic, byte* payload, unsigned int length) {
    char message[length + 1];
    memcpy(message, payload, length);
    message[length] = '\0';

    Serial.printf("[MQTT] Message on %s: %s\n", topic, message);

    String cmdTopic = "nexwake/" + deviceId + "/cmd";
    if (String(topic) == cmdTopic) {
        if (strcmp(message, "wake") == 0) {
            Serial.println(F("[MQTT] Received 'wake' command! Sending Wake-on-LAN magic packets..."));
            sendWakeOnLan();
        } else {
            Serial.printf("[MQTT] Unknown command: %s\n", message);
        }
    }
}

void loadConfig() {
    prefs.begin("nexwake", true);
    wifiSSID = prefs.getString("ssid", "");
    wifiPass = prefs.getString("pass", "");
    brokerHost = prefs.getString("b_host", "");
    brokerPort = prefs.getInt("b_port", 8883);
    mqttUser = prefs.getString("b_user", "");
    mqttPass = prefs.getString("b_pass", "");
    pcMacStr = prefs.getString("pc_mac", "");
    deviceId = prefs.getString("dev_id", "");
    caCert = prefs.getString("ca_crt", "");
    prefs.end();

    // Fallback to legacy namespace if needed
    if (wifiSSID.length() == 0) {
        prefs.begin("remotepc", true);
        wifiSSID = prefs.getString("ssid", "");
        wifiPass = prefs.getString("pass", "");
        brokerHost = prefs.getString("b_host", "");
        brokerPort = prefs.getInt("b_port", 8883);
        mqttUser = prefs.getString("b_user", "");
        mqttPass = prefs.getString("b_pass", "");
        pcMacStr = prefs.getString("pc_mac", "");
        deviceId = prefs.getString("dev_id", "");
        caCert = prefs.getString("ca_crt", "");
        prefs.end();
    }
    if (deviceId.length() == 0) {
        deviceId = "default";
    }

    if (wifiSSID.length() > 0 && brokerHost.length() > 0 && pcMacStr.length() > 0) {
        isConfigured = true;
        targetMacValid = parseMacAddress(pcMacStr.c_str(), targetMac);
        Serial.println(F("[Config] Configuration loaded from NVS."));
        Serial.printf("[Config] Wi-Fi: %s | Broker: %s:%d | Device: %s | MAC: %s\n",
                      wifiSSID.c_str(), brokerHost.c_str(), brokerPort, deviceId.c_str(), pcMacStr.c_str());
    } else {
        isConfigured = false;
        Serial.println(F("[Config] Board is unconfigured. Awaiting JSON provisioning over Serial..."));
    }
}

void saveConfig(JsonDocument& doc) {
    prefs.begin("nexwake", false);
    if (doc["wifi_ssid"].is<const char*>()) prefs.putString("ssid", doc["wifi_ssid"].as<const char*>());
    if (doc["wifi_pass"].is<const char*>()) prefs.putString("pass", doc["wifi_pass"].as<const char*>());
    if (doc["broker_host"].is<const char*>()) prefs.putString("b_host", doc["broker_host"].as<const char*>());
    if (doc["broker_port"].is<int>()) prefs.putInt("b_port", doc["broker_port"].as<int>());
    if (doc["username"].is<const char*>()) prefs.putString("b_user", doc["username"].as<const char*>());
    if (doc["password"].is<const char*>()) prefs.putString("b_pass", doc["password"].as<const char*>());
    if (doc["pc_mac"].is<const char*>()) prefs.putString("pc_mac", doc["pc_mac"].as<const char*>());
    if (doc["device_id"].is<const char*>()) prefs.putString("dev_id", doc["device_id"].as<const char*>());
    if (doc["ca_cert"].is<const char*>()) prefs.putString("ca_crt", doc["ca_cert"].as<const char*>());
    prefs.end();

    Serial.println(F("{\"status\":\"ok\",\"message\":\"Configuration saved to NVS. Restarting...\"}"));
    delay(500);
    ESP.restart();
}

void wipeConfig() {
    prefs.begin("remotepc", false);
    prefs.clear();
    prefs.end();
    Serial.println(F("{\"status\":\"ok\",\"message\":\"NVS configuration wiped. Restarting...\"}"));
    delay(500);
    ESP.restart();
}

void processSerialCommand(const String& line) {
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, line);
    if (error) {
        Serial.printf("{\"status\":\"error\",\"message\":\"JSON parse error: %s\"}\n", error.c_str());
        return;
    }

    const char* cmd = doc["cmd"] | "";

    if (strcmp(cmd, "ping") == 0) {
        Serial.println(F("{\"status\":\"pong\"}"));
    } else if (strcmp(cmd, "status") == 0) {
        JsonDocument res;
        res["status"] = isConfigured ? "configured" : "unconfigured";
        res["wifi_connected"] = (WiFi.status() == WL_CONNECTED);
        if (WiFi.status() == WL_CONNECTED) {
            res["local_ip"] = WiFi.localIP().toString();
            res["subnet"] = WiFi.subnetMask().toString();
            res["rssi"] = WiFi.RSSI();
        }
        res["mqtt_connected"] = mqttClient.connected();
        res["device_id"] = deviceId;
        String out;
        serializeJson(res, out);
        Serial.println(out);
    } else if (strcmp(cmd, "provision") == 0) {
        saveConfig(doc);
    } else if (strcmp(cmd, "wipe") == 0) {
        wipeConfig();
    } else {
        Serial.println(F("{\"status\":\"error\",\"message\":\"Unknown command\"}"));
    }
}

void handleSerial() {
    while (Serial.available()) {
        char c = (char)Serial.read();
        if (c == '\n' || c == '\r') {
            if (serialInput.length() > 0) {
                processSerialCommand(serialInput);
                serialInput = "";
            }
        } else {
            if (serialInput.length() < 8192) {
                serialInput += c;
            }
        }
    }
}

void connectWifi() {
    if (!isConfigured || WiFi.status() == WL_CONNECTED) {
        return;
    }

    // Check if we just transitioned from connected to disconnected
    if (wifiWasConnected) {
        wifiWasConnected = false;
        wifiDisconnectStart = millis();
        lastWifiAttempt = 0; // Trigger reconnect attempt immediately
        Serial.println(F("[Wi-Fi] Connection lost. Reconnecting..."));
    } else if (wifiDisconnectStart == 0) {
        wifiDisconnectStart = millis();
    }

    // Exponential/backoff logic: 5s interval for the first 60 seconds, then 30s forever
    unsigned long elapsed = millis() - wifiDisconnectStart;
    unsigned long interval = (elapsed < 60000UL) ? 5000UL : 30000UL;

    if (lastWifiAttempt == 0 || (millis() - lastWifiAttempt >= interval)) {
        lastWifiAttempt = millis();
        Serial.printf("[Wi-Fi] Connecting to '%s' (backoff interval: %lu ms)...\n",
                      wifiSSID.c_str(), interval);
        WiFi.disconnect();
        WiFi.mode(WIFI_STA);
        WiFi.begin(wifiSSID.c_str(), wifiPass.c_str());
    }
}

void setupTLS() {
    if (caCert.length() > 0) {
        Serial.println(F("[TLS] Applying custom CA certificate..."));
        secureClient.setCACert(caCert.c_str());
    } else {
        Serial.println(F("[TLS] No CA provided; accepting untrusted/insecure TLS"));
        secureClient.setInsecure();
    }
}

void connectMqtt() {
    if (WiFi.status() != WL_CONNECTED || mqttClient.connected()) return;

    unsigned long interval = MQTT_BACKOFF_MS[mqttBackoffIndex];
    if (lastMqttAttempt != 0 && (millis() - lastMqttAttempt < interval)) return;
    lastMqttAttempt = millis();

    Serial.printf("[MQTT] Connecting to %s:%d as '%s' (backoff: %lu ms)...\n",
                  brokerHost.c_str(), brokerPort, mqttUser.c_str(), interval);

    String clientId = "esp32_nexwake_" + String((uint32_t)ESP.getEfuseMac(), HEX);
    String statusTopic = "nexwake/" + deviceId + "/esp/status";
    String cmdTopic = "nexwake/" + deviceId + "/cmd";

    // Set Last Will and Testament: if ESP32 unexpectedly disconnects, broker marks it offline
    // connect(clientId, user, pass, willTopic, willQos, willRetain, willMessage)
    bool connected = mqttClient.connect(
        clientId.c_str(),
        mqttUser.c_str(),
        mqttPass.c_str(),
        statusTopic.c_str(),
        1,
        true,
        "offline"
    );

    if (connected) {
        mqttBackoffIndex = 0;
        Serial.println(F("[MQTT] Connected successfully!"));
        // Re-publish online status (retained) immediately on reconnect
        mqttClient.publish(statusTopic.c_str(), "online", true);
        // Subscribe to command topic
        mqttClient.subscribe(cmdTopic.c_str(), 1);
        Serial.printf("[MQTT] Subscribed to %s\n", cmdTopic.c_str());
    } else {
        if (mqttBackoffIndex < MQTT_BACKOFF_STEPS - 1) {
            mqttBackoffIndex++;
        }
        Serial.printf("[MQTT] Connection failed, rc=%d. Next retry in %lu ms\n",
                      mqttClient.state(), MQTT_BACKOFF_MS[mqttBackoffIndex]);
    }
}

void setup() {
    Serial.begin(115200);
    pinMode(LED_PIN, OUTPUT);
    digitalWrite(LED_PIN, LOW);

    delay(500);
    Serial.println();
    Serial.println(F("========================================"));
    Serial.println(F(" Remote PC - ESP32 Wake Receiver v1.0   "));
    Serial.println(F("========================================"));

    // Initialize Task Watchdog Timer (30-second timeout)
    esp_task_wdt_config_t twdt_config = {
        .timeout_ms = WDT_TIMEOUT_SECONDS * 1000,
        .idle_core_mask = 0,
        .trigger_panic = true
    };
    if (esp_task_wdt_reconfigure(&twdt_config) != ESP_OK) {
        esp_task_wdt_init(&twdt_config);
    }
    esp_task_wdt_add(NULL);
    Serial.printf("[WDT] Watchdog timer initialized (%d seconds).\n", WDT_TIMEOUT_SECONDS);

    loadConfig();

    if (isConfigured) {
        setupTLS();
        mqttClient.setServer(brokerHost.c_str(), brokerPort);
        mqttClient.setCallback(mqttCallback);
        mqttClient.setBufferSize(512);

        // Initiate non-blocking Wi-Fi connect
        WiFi.mode(WIFI_STA);
        WiFi.begin(wifiSSID.c_str(), wifiPass.c_str());
        wifiDisconnectStart = millis();
        lastWifiAttempt = millis();
    }
}

void loop() {
    // Reset watchdog timer on every loop cycle
    esp_task_wdt_reset();

    handleSerial();

    if (!isConfigured) {
        // Blink slowly when unconfigured
        if (millis() - lastBlinkTime > 1000) {
            lastBlinkTime = millis();
            ledState = !ledState;
            digitalWrite(LED_PIN, ledState ? HIGH : LOW);
        }
        return;
    }

    if (WiFi.status() != WL_CONNECTED) {
        connectWifi();
        // Moderate blink when Wi-Fi is disconnected
        if (millis() - lastBlinkTime > 500) {
            lastBlinkTime = millis();
            ledState = !ledState;
            digitalWrite(LED_PIN, ledState ? HIGH : LOW);
        }
        return;
    }

    // Wi-Fi is connected: check if newly connected
    if (!wifiWasConnected) {
        wifiWasConnected = true;
        wifiDisconnectStart = 0;
        mqttBackoffIndex = 0;
        lastMqttAttempt = 0;
        Serial.printf("[Wi-Fi] Connected! IP: %s, Subnet: %s, Gateway: %s\n",
                      WiFi.localIP().toString().c_str(),
                      WiFi.subnetMask().toString().c_str(),
                      WiFi.gatewayIP().toString().c_str());
    }

    if (!mqttClient.connected()) {
        connectMqtt();
        // Fast blink when disconnected from MQTT
        if (millis() - lastBlinkTime > 250) {
            lastBlinkTime = millis();
            ledState = !ledState;
            digitalWrite(LED_PIN, ledState ? HIGH : LOW);
        }
    } else {
        mqttClient.loop();
        // Solid ON when connected and ready
        digitalWrite(LED_PIN, HIGH);
    }
}
