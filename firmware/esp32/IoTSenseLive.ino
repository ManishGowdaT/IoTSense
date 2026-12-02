#include <Arduino.h>
#include <math.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME680.h>
#include <esp_system.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <time.h>

#if __has_include("IoTSenseNetworkConfig.h")
#include "IoTSenseNetworkConfig.h"
#else
#define IOTSENSE_WIFI_SSID ""
#define IOTSENSE_WIFI_PASSWORD ""
#define IOTSENSE_API_ORIGIN ""
#define IOTSENSE_DEVICE_KEY ""
#define IOTSENSE_TLS_ROOT_CA ""
#endif

// USB diagnostics remain available. Direct telemetry is enabled only when a
// private IoTSenseNetworkConfig.h supplies Wi-Fi, API, key and CA settings.

namespace Config {
constexpr uint32_t SERIAL_BAUD = 115200;
constexpr uint32_t SAMPLE_INTERVAL_MS = 10000;
constexpr char FIRMWARE_VERSION[] = "1.1.0";
constexpr uint32_t BME_RETRY_INTERVAL_MS = 10000;
constexpr uint8_t BME_MAX_INIT_ATTEMPTS = 3;

constexpr uint8_t I2C_SDA_PIN = 21;
constexpr uint8_t I2C_SCL_PIN = 22;
constexpr uint8_t BME680_ADDRESS = 0x76;  // This hardware is confirmed at 0x76.
// Gas ADC low byte (field 0 + 14), which contains gas-valid/heater-stable.
constexpr uint8_t BME680_FIELD0_REGISTER = 0x2B;
constexpr uint8_t BME680_GAS_VALID_MASK = 0x20;
constexpr uint8_t BME680_HEATER_STABLE_MASK = 0x10;

constexpr uint8_t MQ135_PIN = 34;  // ADC1 input-only pin; MQ-135 AO via divider.
constexpr uint8_t MQ3_PIN = 35;    // ADC1 input-only pin; MQ-3 AO via divider.

constexpr uint8_t ADC_AVERAGE_SAMPLES = 16;
constexpr float ADC_MAX = 4095.0f;
constexpr float ADC_REFERENCE_VOLTAGE = 3.3f;
constexpr float MQ_DIVIDER_RATIO = (10.0f + 18.0f) / 18.0f;
constexpr uint8_t OUTBOX_SLOTS = 8;
constexpr uint32_t HTTPS_TIMEOUT_MS = 4000;
constexpr uint32_t WIFI_RETRY_MS = 8000;
constexpr uint32_t NTP_RETRY_MS = 1000;
constexpr uint32_t API_RETRY_MAX_MS = 60000;
}  // namespace Config

// Keep at zero until compared with a trusted temperature reference.
float temperatureOffset = 0.0f;

Adafruit_BME680 bme(&Wire);
bool bmeDetected = false;
uint32_t lastSampleAt = 0;
uint32_t sequenceNumber = 0;
char bootId[33] = {};
bool bmeEnvironmentValid = false;
uint32_t nextBmeRetryAt = 0;
uint8_t bmeInitAttempts = 0;
bool bmeRetryScheduled = false;
uint32_t bmeConversionDeadline = 0;
Preferences networkPrefs;
SemaphoreHandle_t networkPrefsMutex = nullptr;
volatile bool networkTransportReady = false;

struct MqReading {
  int raw;
  float adcVoltage;
  float sensorVoltage;
  float relativeIndex;
  uint32_t calibratedMv;
  float averageRaw;
  float averageMv;
};

MqReading pendingMq135{};
MqReading pendingMq3{};

MqReading readMqSensor(uint8_t pin) {
  MqReading reading{};
  reading.raw = analogRead(pin);  // Preserve this exact single conversion.
  reading.calibratedMv = analogReadMilliVolts(pin); // Separate calibrated conversion.
  uint32_t rawSum = 0, mvSum = 0;
  for (uint8_t i = 0; i < Config::ADC_AVERAGE_SAMPLES; ++i) {
    rawSum += analogRead(pin);
    mvSum += analogReadMilliVolts(pin);
  }
  reading.averageRaw = static_cast<float>(rawSum) / Config::ADC_AVERAGE_SAMPLES;
  reading.averageMv = static_cast<float>(mvSum) / Config::ADC_AVERAGE_SAMPLES;
  reading.adcVoltage =
      (static_cast<float>(reading.raw) / Config::ADC_MAX) * Config::ADC_REFERENCE_VOLTAGE;
  reading.sensorVoltage = reading.adcVoltage * Config::MQ_DIVIDER_RATIO;
  // A normalized ADC index for demonstration/trending only, not ppm or a
  // calibrated gas concentration. Clamp defensively to the requested 0-100 range.
  reading.relativeIndex =
      constrain((static_cast<float>(reading.raw) / Config::ADC_MAX) * 100.0f, 0.0f, 100.0f);
  return reading;
}

const char* gasStatusFor(float index) {
  if (index < 25.0f) return "GOOD";
  if (index < 50.0f) return "NORMAL";
  if (index < 75.0f) return "POOR";
  return "CRITICAL";
}

void printMqReading(const char* label, const MqReading& reading) {
  Serial.print(label);
  Serial.println(":");
  Serial.print("  Raw ADC                  : ");
  Serial.println(reading.raw);
  Serial.print("  ADC voltage              : ");
  Serial.print(reading.adcVoltage, 3);
  Serial.println(" V (nominal raw-count estimate)");
  Serial.printf("  Calibrated ADC           : %lu mV (separate conversion)\n", static_cast<unsigned long>(reading.calibratedMv));
  Serial.printf("  Averaged ADC (16 samples): %.2f raw | %.2f mV\n", reading.averageRaw, reading.averageMv);
  Serial.print("  Sensor output (10k/18k)  : ");
  Serial.print(reading.sensorVoltage, 3);
  Serial.println(" V");
  Serial.print("  Relative/normalized index: ");
  Serial.print(reading.relativeIndex, 2);
  Serial.println(" / 100");
}

bool readBmeRegister(uint8_t address, uint8_t& value) {
  Wire.beginTransmission(Config::BME680_ADDRESS);
  Wire.write(address);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(Config::BME680_ADDRESS, static_cast<uint8_t>(1), static_cast<uint8_t>(true)) != 1) return false;
  value = Wire.read();
  return true;
}

bool readBmeFieldStatus(uint8_t& status) {
  return readBmeRegister(Config::BME680_FIELD0_REGISTER, status);
}

bool bmeHeaterEnabled = true;
const char* bmeRecoveryReason = "none";

bool verifyBmeConfiguration() {
  uint8_t chip = 0, variant = 0, humidity = 0, measurement = 0, filter = 0, gas = 0, wait = 0, heater = 0;
  if (!readBmeRegister(0xD0, chip) || !readBmeRegister(0xF0, variant)
      || !readBmeRegister(0x72, humidity) || !readBmeRegister(0x74, measurement)
      || !readBmeRegister(0x75, filter) || !readBmeRegister(0x71, gas)
      || !readBmeRegister(0x64, wait) || !readBmeRegister(0x5A, heater)) return false;
  Serial.printf("BME readback: chip=0x%02X variant=0x%02X ctrl_hum=0x%02X ctrl_meas=0x%02X config=0x%02X ctrl_gas=0x%02X gas_wait=0x%02X res_heat=0x%02X\n",
                chip, variant, humidity, measurement, filter, gas, wait, heater);
  // This fixed gas-status register is for the BME680 low-gas variant only.
  return chip == 0x61 && variant == 0 && (humidity & 7) == BME680_OS_2X
      && ((measurement >> 5) & 7) == BME680_OS_8X
      && ((measurement >> 2) & 7) == BME680_OS_4X
      && ((filter >> 2) & 7) == BME680_FILTER_SIZE_3
      && (bmeHeaterEnabled ? (gas & 0x30) == 0x10 && wait != 0 : (gas & 0x30) == 0);
}

bool configureBme() {
  if (!bme.begin(Config::BME680_ADDRESS)) return false;
  const bool temperatureConfigured = bme.setTemperatureOversampling(BME680_OS_8X);
  const bool humidityConfigured = bme.setHumidityOversampling(BME680_OS_2X);
  const bool pressureConfigured = bme.setPressureOversampling(BME680_OS_4X);
  const bool filterConfigured = bme.setIIRFilterSize(BME680_FILTER_SIZE_3);
  const bool heaterConfigured = bmeHeaterEnabled ? bme.setGasHeater(300, 100) : bme.setGasHeater(0, 0);
  return temperatureConfigured && humidityConfigured && pressureConfigured
      && filterConfigured && heaterConfigured && verifyBmeConfiguration();
}

bool attemptBmeInitialization() {
  ++bmeInitAttempts;
  Serial.printf("BME680 initialization attempt %u/%u at fixed 0x76...\n",
                bmeInitAttempts, Config::BME_MAX_INIT_ATTEMPTS);
  bmeDetected = configureBme();
  if (bmeDetected) {
    Serial.println("BME680 initialization/configuration: SUCCESS (0x76). ");
    bmeInitAttempts = 0;
    bmeRetryScheduled = false;
    return true;
  }
  Serial.println("BME680 initialization/configuration failed; MQ reads remain enabled.");
  nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
  bmeRetryScheduled = true;
  return false;
}

struct BmeReading {
  float temperatureC = NAN;
  float humidityPct = NAN;
  uint32_t pressurePa = 0;
  uint32_t gasResistanceOhm = 0;
  bool environmentValid = false;
  bool gasValid = false;
  bool heaterStable = false;
  uint8_t fieldStatus = 0;
  const char* environmentQuality = "missing";
  const char* gasQuality = "missing";
};
BmeReading pendingBme{};
bool samplePending = false;
const char* mqQuality(const MqReading& reading);

// Declare functions using BmeReading explicitly. Arduino's sketch preprocessor
// otherwise emits these prototypes before the custom struct is declared.
String makeApiTelemetry(uint32_t apiSequence, uint32_t sourceSequence, uint32_t uptimeMs,
                        const MqReading& mq135, const MqReading& mq3, const BmeReading& bmeRead);
bool enqueueNetworkTelemetry(uint32_t sourceSequence, uint32_t uptimeMs,
                             const MqReading& mq135, const MqReading& mq3,
                             const BmeReading& bmeRead);

const char* mqApiQuality(const MqReading& reading) {
  return strcmp(mqQuality(reading), "valid") == 0 ? "uncalibrated" : "invalid";
}

bool networkConfigurationPresent() {
  const char* originPath = strncmp(IOTSENSE_API_ORIGIN, "https://", 8) == 0
      ? strchr(IOTSENSE_API_ORIGIN + 8, '/') : nullptr;
  return strlen(IOTSENSE_WIFI_SSID) > 0 && strlen(IOTSENSE_WIFI_PASSWORD) > 0
      && strncmp(IOTSENSE_API_ORIGIN, "https://", 8) == 0
      && originPath == nullptr && strchr(IOTSENSE_API_ORIGIN, '?') == nullptr
      && strchr(IOTSENSE_API_ORIGIN, '#') == nullptr
      && strstr(IOTSENSE_WIFI_SSID, "your-") == nullptr
      && strstr(IOTSENSE_API_ORIGIN, "example.com") == nullptr
      && strlen(IOTSENSE_DEVICE_KEY) >= 32 && strlen(IOTSENSE_DEVICE_KEY) <= 256
      && strstr(IOTSENSE_DEVICE_KEY, "replace-") == nullptr
      && strlen(IOTSENSE_TLS_ROOT_CA) > 0
      && strstr(IOTSENSE_TLS_ROOT_CA, "REPLACE_WITH_") == nullptr;
}

bool networkSequenceInitialized() {
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return false;
  const bool initialized = networkPrefs.getBool("seqinit", false);
  xSemaphoreGive(networkPrefsMutex);
  return initialized;
}

void makeQueueKey(uint8_t slot, char* key, size_t capacity) {
  snprintf(key, capacity, "q%02u", slot);
}

bool parseQueuedSequence(const String& record, uint32_t& sequence) {
  const int separator = record.indexOf('\n');
  if (separator <= 0) return false;
  const String prefix = record.substring(0, separator);
  char* end = nullptr;
  const unsigned long parsed = strtoul(prefix.c_str(), &end, 10);
  if (end == prefix.c_str() || *end != '\0' || parsed > 2147483647UL) return false;
  sequence = static_cast<uint32_t>(parsed);
  return true;
}

void recoverNetworkSequence() {
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return;
  uint32_t next = networkPrefs.getULong("netseq", 0);
  for (uint8_t slot = 0; slot < Config::OUTBOX_SLOTS; ++slot) {
    char key[5];
    makeQueueKey(slot, key, sizeof(key));
    uint32_t queuedSequence = 0;
    const String queued = networkPrefs.getString(key, "");
    if (parseQueuedSequence(queued, queuedSequence) && queuedSequence >= next) next = queuedSequence + 1;
  }
  if (next <= 2147483647UL) networkPrefs.putULong("netseq", next);
  xSemaphoreGive(networkPrefsMutex);
}

bool formatUtcTimestamp(char* output, size_t capacity) {
  const time_t now = time(nullptr);
  if (now < 1704067200) return false;  // Require a synchronized clock (2024-01-01+).
  struct tm utc{};
  if (gmtime_r(&now, &utc) == nullptr) return false;
  return strftime(output, capacity, "%Y-%m-%dT%H:%M:%SZ", &utc) > 0;
}

void appendObservation(String& payload, bool& first, const char* sensorKey, const char* metric,
                       const String& value, const char* unit, const char* quality,
                       uint32_t sourceSequence, uint32_t uptimeMs) {
  if (!first) payload += ',';
  first = false;
  payload += "{\"sensor_key\":\"";
  payload += sensorKey;
  payload += "\",\"metric\":\"";
  payload += metric;
  payload += "\",\"value\":";
  payload += value;
  payload += ",\"unit\":\"";
  payload += unit;
  payload += "\",\"quality\":\"";
  payload += quality;
  payload += "\",\"metadata\":{\"boot_id\":\"";
  payload += bootId;
  payload += "\",\"clock_status\":\"synchronized\"";
  payload += ",\"device_sequence\":";
  payload += String(sourceSequence);
  payload += ",\"uptime_ms\":";
  payload += String(uptimeMs);
  payload += "}}";
}

String makeApiTelemetry(uint32_t apiSequence, uint32_t sourceSequence, uint32_t uptimeMs,
                        const MqReading& mq135, const MqReading& mq3, const BmeReading& bmeRead) {
  char timestamp[32];
  if (!formatUtcTimestamp(timestamp, sizeof(timestamp))) return String();
  String payload;
  payload.reserve(1500);
  payload = "{\"sequence\":";
  payload += String(apiSequence);
  payload += ",\"observed_at\":\"";
  payload += timestamp;
  payload += "\",\"firmware_version\":\"";
  payload += Config::FIRMWARE_VERSION;
  payload += "\",\"observations\":[";
  bool first = true;
  appendObservation(payload, first, "mq135", "analog_raw", String(mq135.raw), "count",
                    mqApiQuality(mq135), sourceSequence, uptimeMs);
  appendObservation(payload, first, "mq3", "analog_raw", String(mq3.raw), "count",
                    mqApiQuality(mq3), sourceSequence, uptimeMs);
  appendObservation(payload, first, "bme680", "temperature_c",
                    bmeRead.environmentValid ? String(bmeRead.temperatureC, 2) : "null", "Cel",
                    bmeRead.environmentQuality, sourceSequence, uptimeMs);
  appendObservation(payload, first, "bme680", "relative_humidity_pct",
                    bmeRead.environmentValid ? String(bmeRead.humidityPct, 2) : "null", "%",
                    bmeRead.environmentQuality, sourceSequence, uptimeMs);
  appendObservation(payload, first, "bme680", "pressure_pa",
                    bmeRead.environmentValid ? String(bmeRead.pressurePa) : "null", "Pa",
                    bmeRead.environmentQuality, sourceSequence, uptimeMs);
  appendObservation(payload, first, "bme680", "gas_resistance_ohm",
                    bmeRead.gasValid ? String(bmeRead.gasResistanceOhm) : "null", "Ohm",
                    bmeRead.gasQuality, sourceSequence, uptimeMs);
  payload += "]}";
  return payload;
}

bool enqueueNetworkTelemetry(uint32_t sourceSequence, uint32_t uptimeMs,
                             const MqReading& mq135, const MqReading& mq3,
                             const BmeReading& bmeRead) {
  if (!networkTransportReady || networkPrefsMutex == nullptr
      || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return false;
  int freeSlot = -1;
  for (uint8_t slot = 0; slot < Config::OUTBOX_SLOTS; ++slot) {
    char key[5];
    makeQueueKey(slot, key, sizeof(key));
    if (!networkPrefs.isKey(key)) { freeSlot = slot; break; }
  }
  const uint32_t sequence = networkPrefs.getULong("netseq", 0);
  if (freeSlot < 0 || sequence > 2147483647UL) {
    xSemaphoreGive(networkPrefsMutex);
    return false;
  }
  const String payload = makeApiTelemetry(sequence, sourceSequence, uptimeMs, mq135, mq3, bmeRead);
  if (payload.length() == 0) {
    xSemaphoreGive(networkPrefsMutex);
    return false;
  }
  char key[5];
  makeQueueKey(static_cast<uint8_t>(freeSlot), key, sizeof(key));
  const String record = String(sequence) + '\n' + payload;
  const size_t written = networkPrefs.putString(key, record);
  if (written != record.length()) {
    networkPrefs.remove(key);
    xSemaphoreGive(networkPrefsMutex);
    return false;
  }
  networkPrefs.putULong("netseq", sequence + 1);
  xSemaphoreGive(networkPrefsMutex);
  return true;
}

bool oldestQueuedRecord(uint8_t& outSlot, uint32_t& outSequence, String& outRecord) {
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return false;
  bool found = false;
  uint32_t oldest = 2147483647UL;
  for (uint8_t slot = 0; slot < Config::OUTBOX_SLOTS; ++slot) {
    char key[5];
    makeQueueKey(slot, key, sizeof(key));
    const String record = networkPrefs.getString(key, "");
    uint32_t sequence = 0;
    if (parseQueuedSequence(record, sequence) && (!found || sequence < oldest)) {
      found = true;
      oldest = sequence;
      outSlot = slot;
      outSequence = sequence;
      outRecord = record;
    }
  }
  xSemaphoreGive(networkPrefsMutex);
  return found;
}

void acknowledgeQueuedRecord(uint8_t slot, const String& expectedRecord) {
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return;
  char key[5];
  makeQueueKey(slot, key, sizeof(key));
  if (networkPrefs.getString(key, "") == expectedRecord) networkPrefs.remove(key);
  xSemaphoreGive(networkPrefsMutex);
}

bool httpsRequest(HTTPClient& http, WiFiClientSecure& client, const String& url) {
  client.setCACert(IOTSENSE_TLS_ROOT_CA);
  http.setTimeout(Config::HTTPS_TIMEOUT_MS);
  http.setReuse(false);
  http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
  return http.begin(client, url);
}

bool readApiSequenceBaseline(uint32_t& nextSequence) {
  WiFiClientSecure client;
  HTTPClient http;
  if (!httpsRequest(http, client, String(IOTSENSE_API_ORIGIN) + "/api/v1/telemetry/sequence")) return false;
  http.addHeader("X-Device-Key", IOTSENSE_DEVICE_KEY);
  http.addHeader("Accept", "application/json");
  const int code = http.GET();
  const String body = code == HTTP_CODE_OK ? http.getString() : String();
  http.end();
  if (code != HTTP_CODE_OK) return false;
  const int field = body.indexOf("\"latest_sequence\"");
  const int colon = field < 0 ? -1 : body.indexOf(':', field);
  if (colon < 0) return false;
  int end = body.indexOf(',', colon + 1);
  if (end < 0) end = body.indexOf('}', colon + 1);
  if (end < 0) return false;
  String value = body.substring(colon + 1, end);
  value.trim();
  int64_t latest = -1;
  if (value != "null") {
    char* parseEnd = nullptr;
    latest = strtoll(value.c_str(), &parseEnd, 10);
    if (parseEnd == value.c_str() || *parseEnd != '\0' || latest < 0 || latest >= 2147483647LL) return false;
  }
  nextSequence = static_cast<uint32_t>(latest + 1);
  return true;
}

bool initializeNetworkSequence() {
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return false;
  const bool initialized = networkPrefs.getBool("seqinit", false);
  xSemaphoreGive(networkPrefsMutex);
  if (initialized) return true;
  uint32_t nextSequence = 0;
  if (!readApiSequenceBaseline(nextSequence)) return false;
  if (networkPrefsMutex == nullptr || xSemaphoreTake(networkPrefsMutex, pdMS_TO_TICKS(250)) != pdTRUE) return false;
  uint32_t highestQueued = 0;
  bool hasQueued = false;
  for (uint8_t slot = 0; slot < Config::OUTBOX_SLOTS; ++slot) {
    char key[5];
    makeQueueKey(slot, key, sizeof(key));
    uint32_t queuedSequence = 0;
    if (parseQueuedSequence(networkPrefs.getString(key, ""), queuedSequence)) {
      if (!hasQueued || queuedSequence > highestQueued) highestQueued = queuedSequence;
      hasQueued = true;
    }
  }
  if (hasQueued && highestQueued >= nextSequence) nextSequence = highestQueued + 1;
  networkPrefs.putULong("netseq", nextSequence);
  networkPrefs.putBool("seqinit", true);
  xSemaphoreGive(networkPrefsMutex);
  recoverNetworkSequence();
  return true;
}

int postQueuedRecord(const String& record) {
  const int separator = record.indexOf('\n');
  if (separator < 0) return -1;
  const String payload = record.substring(separator + 1);
  WiFiClientSecure client;
  HTTPClient http;
  if (!httpsRequest(http, client, String(IOTSENSE_API_ORIGIN) + "/api/v1/telemetry")) return -1;
  http.addHeader("X-Device-Key", IOTSENSE_DEVICE_KEY);
  http.addHeader("Accept", "application/json");
  http.addHeader("Content-Type", "application/json");
  const int code = http.POST(payload);
  http.end();
  return code;
}

void networkTask(void*) {
  networkPrefs.begin("iotsense", false);
  recoverNetworkSequence();
  bool wifiStarted = false;
  bool ntpConfigured = false;
  bool clockWasSynchronized = false;
  uint32_t nextWifiAttempt = 0;
  uint32_t nextSequenceAttempt = 0;
  uint32_t retryDelay = 1000;
  uint32_t nextPostAttempt = 0;
  for (;;) {
    if (!networkConfigurationPresent()) {
      networkTransportReady = false;
      vTaskDelay(pdMS_TO_TICKS(10000));
      continue;
    }
    const uint32_t now = millis();
    if (WiFi.status() != WL_CONNECTED) {
      // Keep persisting new frames during an outage once UTC and the API
      // sequence baseline were established in an earlier connection.
      networkTransportReady = time(nullptr) >= 1704067200 && networkSequenceInitialized();
      if (!wifiStarted || static_cast<int32_t>(now - nextWifiAttempt) >= 0) {
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(true);
        WiFi.begin(IOTSENSE_WIFI_SSID, IOTSENSE_WIFI_PASSWORD);
        wifiStarted = true;
        nextWifiAttempt = now + Config::WIFI_RETRY_MS;
        Serial.println("[NETWORK] Wi-Fi connection attempt started.");
      }
      vTaskDelay(pdMS_TO_TICKS(500));
      continue;
    }
    if (!ntpConfigured) {
      configTime(0, 0, "pool.ntp.org", "time.google.com");
      ntpConfigured = true;
      Serial.println("[NETWORK] SNTP clock synchronization started.");
    }
    if (time(nullptr) < 1704067200) {
      networkTransportReady = false;
      vTaskDelay(pdMS_TO_TICKS(Config::NTP_RETRY_MS));
      continue;
    }
    if (!clockWasSynchronized) {
      clockWasSynchronized = true;
      Serial.println("[NETWORK] UTC clock synchronized.");
    }
    if (!networkSequenceInitialized()) {
      if (static_cast<int32_t>(now - nextSequenceAttempt) < 0) {
        networkTransportReady = false;
        vTaskDelay(pdMS_TO_TICKS(250));
        continue;
      }
      if (!initializeNetworkSequence()) {
        networkTransportReady = false;
        nextSequenceAttempt = millis() + retryDelay;
        Serial.printf("[NETWORK] API sequence baseline unavailable; retry in %lu ms.\n",
                      static_cast<unsigned long>(retryDelay));
        retryDelay = min(retryDelay * 2, Config::API_RETRY_MAX_MS);
        vTaskDelay(pdMS_TO_TICKS(250));
        continue;
      }
      retryDelay = 1000;
      Serial.println("[NETWORK] Authenticated API sequence baseline initialized.");
    }
    networkTransportReady = true;
    uint8_t slot = 0;
    uint32_t sequence = 0;
    String record;
    if (!oldestQueuedRecord(slot, sequence, record)) {
      retryDelay = 1000;
      vTaskDelay(pdMS_TO_TICKS(250));
      continue;
    }
    if (static_cast<int32_t>(now - nextPostAttempt) < 0) {
      vTaskDelay(pdMS_TO_TICKS(250));
      continue;
    }
    const int responseCode = postQueuedRecord(record);
    if (responseCode == HTTP_CODE_ACCEPTED) {
      acknowledgeQueuedRecord(slot, record);
      retryDelay = 1000;
      nextPostAttempt = millis();
      Serial.printf("[NETWORK] Telemetry sequence %lu acknowledged by API.\n", static_cast<unsigned long>(sequence));
    } else {
      nextPostAttempt = millis() + retryDelay;
      Serial.printf("[NETWORK] Telemetry sequence %lu retained after HTTP %d; retry in %lu ms.\n",
                    static_cast<unsigned long>(sequence), responseCode, static_cast<unsigned long>(retryDelay));
      retryDelay = min(retryDelay * 2, Config::API_RETRY_MAX_MS);
    }
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}

const char* mqQuality(const MqReading& reading) {
  return reading.raw > 0 && reading.raw < 4095 ? "valid" : "invalid";
}

void emitTelemetry() {
  const MqReading& mq135 = pendingMq135;
  const MqReading& mq3 = pendingMq3;
  const BmeReading& env = pendingBme;
  const uint32_t sourceSequence = sequenceNumber++;
  const uint32_t sampleUptimeMs = millis();
  const char* clockStatus = time(nullptr) >= 1704067200 ? "synchronized" : "unsynchronized";
  const float combined = (mq135.relativeIndex + mq3.relativeIndex) / 2.0f;
  Serial.print("{\"type\":\"telemetry\",\"schema_version\":1,\"device_id\":\"ESP32-WASH-001\"");
  Serial.printf(",\"boot_id\":\"%s\",\"sequence\":%lu,\"uptime_ms\":%lu,\"firmware_version\":\"%s\",\"clock_status\":\"%s\"",
                bootId, static_cast<unsigned long>(sourceSequence), static_cast<unsigned long>(sampleUptimeMs), Config::FIRMWARE_VERSION, clockStatus);
  Serial.print(",\"sensor_ids\":{\"mq135\":\"MQ-135\",\"mq3\":\"MQ-3\",\"bme680\":\"BME680\"}");
  Serial.printf(",\"mq135_raw\":%d,\"mq3_raw\":%d,\"mq135_quality\":\"%s\",\"mq3_quality\":\"%s\"",
    mq135.raw, mq3.raw, mqQuality(mq135), mqQuality(mq3));
  Serial.printf(",\"mq135_pin_voltage_v\":%.3f,\"mq3_pin_voltage_v\":%.3f,\"mq135_sensor_voltage_v\":%.3f,\"mq3_sensor_voltage_v\":%.3f",
    mq135.adcVoltage, mq3.adcVoltage, mq135.sensorVoltage, mq3.sensorVoltage);
  Serial.printf(",\"mq135_relative_index\":%.2f,\"mq3_relative_index\":%.2f,\"mq135_calibration_status\":\"uncalibrated\",\"mq3_calibration_status\":\"uncalibrated\"",
    mq135.relativeIndex, mq3.relativeIndex);
  Serial.printf(",\"combined_gas_index\":%.2f,\"gas_status\":\"%s\"", combined, gasStatusFor(combined));
  Serial.printf(",\"bme680_valid\":%s,\"bme680_environment_valid\":%s,\"bme680_gas_valid\":%s,\"bme680_heater_stable\":%s,\"bme680_field_status\":%u",
    env.gasValid ? "true" : "false", env.environmentValid ? "true" : "false", env.gasValid ? "true" : "false", env.heaterStable ? "true" : "false", env.fieldStatus);
  if (env.environmentValid) {
    Serial.printf(",\"temperature_c\":%.2f,\"humidity_pct\":%.2f,\"pressure_pa\":%lu,\"pressure_hpa\":%.2f",
      env.temperatureC, env.humidityPct, static_cast<unsigned long>(env.pressurePa), env.pressurePa / 100.0f);
  } else Serial.print(",\"temperature_c\":null,\"humidity_pct\":null,\"pressure_pa\":null,\"pressure_hpa\":null");
  if (env.gasValid) Serial.printf(",\"gas_resistance_ohm\":%lu,\"gas_resistance_kohm\":%.3f",
    static_cast<unsigned long>(env.gasResistanceOhm), env.gasResistanceOhm / 1000.0f);
  else Serial.print(",\"gas_resistance_ohm\":null,\"gas_resistance_kohm\":null");
  Serial.printf(",\"mq135_adc_mv\":%lu,\"mq3_adc_mv\":%lu,\"mq135_average_raw\":%.2f,\"mq3_average_raw\":%.2f,\"mq135_average_mv\":%.2f,\"mq3_average_mv\":%.2f",
    static_cast<unsigned long>(mq135.calibratedMv), static_cast<unsigned long>(mq3.calibratedMv), mq135.averageRaw, mq3.averageRaw, mq135.averageMv, mq3.averageMv);
  Serial.printf(",\"bme680_heater_enabled\":%s,\"bme680_heater_temperature_c\":%u,\"bme680_heater_duration_ms\":%u,\"bme680_recovery_reason\":\"%s\",\"bme680_simulated\":false",
    bmeHeaterEnabled ? "true" : "false", bmeHeaterEnabled ? 300 : 0, bmeHeaterEnabled ? 100 : 0, bmeRecoveryReason);
  Serial.printf(",\"quality\":{\"mq135\":\"%s\",\"mq3\":\"%s\",\"temperature\":\"%s\",\"humidity\":\"%s\",\"pressure\":\"%s\",\"gas_resistance\":\"%s\"}",
    mqQuality(mq135), mqQuality(mq3), env.environmentQuality, env.environmentQuality, env.environmentQuality, env.gasQuality);
  Serial.printf(",\"sensors\":{\"mq135\":{\"id\":\"MQ-135\",\"gpio\":34,\"raw_adc\":%d,\"raw_unit\":\"count\",\"quality\":\"%s\",\"calibration\":\"uncalibrated\"},\"mq3\":{\"id\":\"MQ-3\",\"gpio\":35,\"raw_adc\":%d,\"raw_unit\":\"count\",\"quality\":\"%s\",\"calibration\":\"uncalibrated\"},\"bme680\":{\"id\":\"BME680\",\"i2c_address\":\"0x76\",\"temperature\":{\"value\":",
    mq135.raw, mqQuality(mq135), mq3.raw, mqQuality(mq3));
  if (env.environmentValid) Serial.printf("%.2f,\"unit\":\"Cel\",\"quality\":\"%s\"},\"humidity\":{\"value\":%.2f,\"unit\":\"%%\",\"quality\":\"%s\"},\"pressure\":{\"value\":%lu,\"unit\":\"Pa\",\"quality\":\"%s\"},",
    env.temperatureC, env.environmentQuality, env.humidityPct, env.environmentQuality, static_cast<unsigned long>(env.pressurePa), env.environmentQuality);
  else Serial.printf("null,\"unit\":\"Cel\",\"quality\":\"%s\"},\"humidity\":{\"value\":null,\"unit\":\"%%\",\"quality\":\"%s\"},\"pressure\":{\"value\":null,\"unit\":\"Pa\",\"quality\":\"%s\"},",
    env.environmentQuality, env.environmentQuality, env.environmentQuality);
  if (env.gasValid) Serial.printf("\"gas_resistance\":{\"value\":%lu,\"unit\":\"ohm\",\"quality\":\"valid\"}}}\n",
    static_cast<unsigned long>(env.gasResistanceOhm));
  else Serial.printf("\"gas_resistance\":{\"value\":null,\"unit\":\"ohm\",\"quality\":\"%s\"}}}\n", env.gasQuality);
  if (networkConfigurationPresent()) {
    if (!enqueueNetworkTelemetry(sourceSequence, sampleUptimeMs, mq135, mq3, env)) {
      Serial.println("[NETWORK] Frame not queued: time/API sequence unavailable or persistent outbox full.");
    }
  }
}

void beginSample() {
  pendingMq135 = readMqSensor(Config::MQ135_PIN); // Preserve exact single raw conversion.
  pendingMq3 = readMqSensor(Config::MQ3_PIN);
  pendingBme = BmeReading{};
  if (!bmeDetected) {
    pendingBme.environmentQuality = pendingBme.gasQuality = "missing";
    emitTelemetry();
    return;
  }
  bmeConversionDeadline = bme.beginReading();
  if (bmeConversionDeadline == 0) {
    pendingBme.environmentQuality = pendingBme.gasQuality = "invalid";
    bmeDetected = false;
    bmeInitAttempts = 0;
    nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
    bmeRetryScheduled = true;
    emitTelemetry();
    return;
  }
  samplePending = true;
}

void serviceSample() {
  if (!samplePending || static_cast<int32_t>(millis() - bmeConversionDeadline) < 0) return;
  samplePending = false;
  // remainingReadingMillis is zero here, so this call performs no conversion wait.
  if (!bme.endReading()) {
    pendingBme.environmentQuality = pendingBme.gasQuality = "invalid";
    if (bmeHeaterEnabled) { bmeHeaterEnabled = false; bmeRecoveryReason = "heated_conversion_failed"; }
    bmeDetected = false;
    bmeInitAttempts = 0;
    nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
    bmeRetryScheduled = true;
    emitTelemetry();
    return;
  }
  pendingBme.temperatureC = bme.temperature + temperatureOffset;
  pendingBme.humidityPct = bme.humidity;
  pendingBme.pressurePa = bme.pressure;
  pendingBme.gasResistanceOhm = bme.gas_resistance;
  pendingBme.environmentValid = isfinite(pendingBme.temperatureC) && pendingBme.temperatureC >= -40.0f
    && pendingBme.temperatureC <= 85.0f && isfinite(pendingBme.humidityPct)
    && pendingBme.humidityPct >= 0.0f && pendingBme.humidityPct <= 100.0f
    && pendingBme.pressurePa >= 30000 && pendingBme.pressurePa <= 120000;
  pendingBme.environmentQuality = pendingBme.environmentValid ? "valid" : "invalid";
  const bool statusRead = bmeHeaterEnabled && readBmeFieldStatus(pendingBme.fieldStatus);
  pendingBme.heaterStable = statusRead && (pendingBme.fieldStatus & Config::BME680_HEATER_STABLE_MASK) != 0;
  const bool gasStatusValid = statusRead && (pendingBme.fieldStatus & Config::BME680_GAS_VALID_MASK) != 0;
  pendingBme.gasValid = pendingBme.environmentValid && pendingBme.heaterStable && gasStatusValid
    && pendingBme.gasResistanceOhm > 0;
  pendingBme.gasQuality = pendingBme.gasValid ? "valid"
    : (!statusRead ? "invalid" : ((!bmeHeaterEnabled || !pendingBme.heaterStable) ? "warming_up" : "invalid"));
  emitTelemetry();
}
void setup() {
  Serial.begin(Config::SERIAL_BAUD);
  delay(250);
  networkPrefsMutex = xSemaphoreCreateMutex();
  // Bootloader seeds the RNG; session identity is not an authentication secret.
  snprintf(bootId, sizeof(bootId), "%08lx%08lx%08lx%08lx",
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()),
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));

  Serial.println();
  Serial.println("IoTSense ESP32 USB sensor validation starting...");

  Serial.println("IOTSENSE_JSON_V1");
  Wire.begin(Config::I2C_SDA_PIN, Config::I2C_SCL_PIN);
  Wire.setTimeOut(100);
  Serial.println("I2C started: SDA GPIO21, SCL GPIO22.");

  Serial.println("Initializing BME680 at fixed I2C address 0x76...");
  attemptBmeInitialization();
  if (!bmeDetected) {
    Serial.println("{\"type\":\"startup_error\",\"device_id\":\"ESP32-WASH-001\",\"code\":\"BME680_INIT_OR_CONFIG_FAILED\",\"address\":118}");
    Serial.println("WARNING: BME680 initialization failed at 0x76; bounded retries continue while MQ reads run.");
    Serial.println("Check 3.3V, GND, SDA GPIO21, SCL GPIO22, and the sensor connection.");
  }

  analogReadResolution(12);
  analogSetPinAttenuation(Config::MQ135_PIN, ADC_11db);
  analogSetPinAttenuation(Config::MQ3_PIN, ADC_11db);
  pinMode(Config::MQ135_PIN, INPUT);
  pinMode(Config::MQ3_PIN, INPUT);
  Serial.println("ESP32 ADC configured: 12-bit, ADC_11db attenuation.");

  // Analog MQ modules have no software initialization handshake. Take a
  // startup sample to verify each ADC channel can be read and report its value.
  const int mq135StartupRaw = analogRead(Config::MQ135_PIN);
  const int mq3StartupRaw = analogRead(Config::MQ3_PIN);
  Serial.print("MQ-135 ADC channel GPIO34: ");
  Serial.print(mq135StartupRaw);
  Serial.println(" (channel read SUCCESS; compare with sensor/wiring)");
  Serial.print("MQ-3 ADC channel GPIO35: ");
  Serial.print(mq3StartupRaw);
  Serial.println(" (channel read SUCCESS; compare with sensor/wiring)");

  Serial.print("Temperature offset: ");
  Serial.print(temperatureOffset, 2);
  Serial.println(" °C");
  Serial.println("System ready. Sensor frames report every 10 seconds over USB Serial.");
  if (networkConfigurationPresent() && networkPrefsMutex != nullptr) {
    Serial.println("Direct HTTPS telemetry configured; Wi-Fi/API setup runs in background.");
    if (xTaskCreatePinnedToCore(networkTask, "IoTSense HTTPS", 8192, nullptr, 1, nullptr, 0) != pdPASS) {
      Serial.println("Direct HTTPS unavailable: network task could not be started.");
    }
  } else {
    Serial.println("Direct HTTPS disabled: configure private IoTSenseNetworkConfig.h with HTTPS API and CA.");
  }
  lastSampleAt = millis();
}

void loop() {
  const uint32_t now = millis();
  if (!bmeDetected && bmeRetryScheduled && static_cast<int32_t>(now - nextBmeRetryAt) >= 0) {
    // Cap each retry burst but keep a slow retry path so a reconnected sensor is discovered.
    if (bmeInitAttempts >= Config::BME_MAX_INIT_ATTEMPTS) bmeInitAttempts = 0;
    attemptBmeInitialization();
  }
  serviceSample();
  if (!samplePending && now - lastSampleAt >= Config::SAMPLE_INTERVAL_MS) {
    lastSampleAt = now;
    beginSample();
  }
}

