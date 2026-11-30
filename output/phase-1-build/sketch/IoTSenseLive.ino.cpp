#line 1 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
#include <Arduino.h>
#include <math.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME680.h>
#include <esp_system.h>

// IoTSense USB-only sensor validation firmware.
// No Wi-Fi, network, database, or simulated readings are used in this sketch.

namespace Config {
constexpr uint32_t SERIAL_BAUD = 115200;
constexpr uint32_t SAMPLE_INTERVAL_MS = 2000;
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
}  // namespace Config

// Keep at zero until compared with a trusted temperature reference.
float temperatureOffset = 0.0f;

Adafruit_BME680 bme(&Wire);
bool bmeDetected = false;
uint32_t lastSampleAt = 0;
uint32_t sequenceNumber = 0;
char bootId[33] = {};
uint8_t lastBmeMeasurementIndex = 0;
bool haveBmeMeasurementIndex = false;
bool bmeEnvironmentValid = false;
uint32_t nextBmeRetryAt = 0;
uint8_t bmeInitAttempts = 0;
bool bmeRetryScheduled = false;

struct MqReading {
  int raw;
  float adcVoltage;
  float sensorVoltage;
  float relativeIndex;
  uint32_t calibratedMv;
  float averageRaw;
  float averageMv;
};

#line 59 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
MqReading readMqSensor(uint8_t pin);
#line 80 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
const char * gasStatusFor(float index);
#line 87 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
void printMqReading(const char* label, const MqReading& reading);
#line 105 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool readBmeRegister(uint8_t address, uint8_t& value);
#line 114 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool readBmeFieldStatus(uint8_t& status);
#line 121 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool verifyBmeConfiguration();
#line 137 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool configureBme();
#line 148 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool attemptBmeInitialization();
#line 166 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
bool printBmeReading(float& temperature, float& humidity, float& pressureHpa, float& gasResistanceKOhms, bool& gasValid, bool& heaterStable, uint8_t& fieldStatus);
#line 258 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
void printSample();
#line 328 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
void setup();
#line 377 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
void loop();
#line 59 "C:\\Users\\Manish gowda\\Downloads\\IoTSense\\output\\phase-1-sketch\\IoTSenseLive\\IoTSenseLive.ino"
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
    haveBmeMeasurementIndex = false;
    bmeRetryScheduled = false;
    return true;
  }
  Serial.println("BME680 initialization/configuration failed; MQ reads remain enabled.");
  nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
  bmeRetryScheduled = true;
  return false;
}

bool printBmeReading(float& temperature, float& humidity, float& pressureHpa,
                     float& gasResistanceKOhms, bool& gasValid, bool& heaterStable,
                     uint8_t& fieldStatus) {
  bmeEnvironmentValid = false;
  Serial.println("BME680:");
  if (!bmeDetected) {
    Serial.println("  BME680 unavailable; MQ sensors remain active.");
    return false;  // Preserve the pending retry deadline and attempt count.
  }
  const uint32_t conversionStarted = millis();
  if (!bme.performReading()) {
    Serial.println("  ERROR: BME680 reading failed; continuing with MQ sensors.");
    uint8_t mode = 0, status = 0, index = 0;
    if (readBmeRegister(0x74, mode) && readBmeRegister(0x1D, status)
        && readBmeRegister(0x1E, index)) {
      Serial.printf("  BME failure readback: ctrl_meas=0x%02X status=0x%02X index=0x%02X elapsed=%lu ms\n",
                    mode, status, index, static_cast<unsigned long>(millis() - conversionStarted));
    } else {
      Serial.println("  BME failure readback: I2C register read failed.");
    }
    if (bmeHeaterEnabled) {
      bmeHeaterEnabled = false;
      bmeRecoveryReason = "heated_conversion_failed";
      Serial.println("  BME recovery: retrying with gas heater disabled for this boot.");
    }
    bmeDetected = false;
    bmeInitAttempts = 0;
    nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
    bmeRetryScheduled = true;
    return false;
  }

  uint8_t measurementStatus = 0, measurementIndex = 0;
  const bool fresh = readBmeRegister(0x1D, measurementStatus) && readBmeRegister(0x1E, measurementIndex)
      && (measurementStatus & 0x20) == 0 // conversion no longer in progress
      // performReading already requires new data. On this bench sensor,
      // the index stays at 0xFF with the heater off despite new conversions.
      && (!bmeHeaterEnabled || !haveBmeMeasurementIndex || measurementIndex != lastBmeMeasurementIndex);
  Serial.printf("BME conversion: %lu ms, index=%u, status=0x%02X, fresh=%s\n",
                static_cast<unsigned long>(millis() - conversionStarted), measurementIndex, measurementStatus, fresh ? "true" : "false");
  if (!fresh) {
    Serial.println("  ERROR: stale/in-progress BME measurement; scheduling recovery.");
    bmeDetected = false; bmeInitAttempts = 0; bmeRetryScheduled = true;
    nextBmeRetryAt = millis() + Config::BME_RETRY_INTERVAL_MS;
    return false;
  }
  lastBmeMeasurementIndex = measurementIndex;
  haveBmeMeasurementIndex = true;
  temperature = bme.temperature + temperatureOffset;
  humidity = bme.humidity;
  pressureHpa = bme.pressure / 100.0f;
  gasResistanceKOhms = bme.gas_resistance / 1000.0f;

  const bool environmentValid = isfinite(temperature) && temperature >= -40.0f && temperature <= 85.0f
      && isfinite(humidity) && humidity >= 0.0f && humidity <= 100.0f
      && isfinite(pressureHpa) && pressureHpa >= 300.0f && pressureHpa <= 1200.0f;
  const bool fieldStatusAvailable = bmeHeaterEnabled && readBmeFieldStatus(fieldStatus);
  heaterStable = fieldStatusAvailable && (fieldStatus & Config::BME680_HEATER_STABLE_MASK) != 0;
  const bool gasMeasurementValid = fieldStatusAvailable
      && (fieldStatus & Config::BME680_GAS_VALID_MASK) != 0;
  gasValid = environmentValid && heaterStable && gasMeasurementValid
      && bme.gas_resistance > 0 && isfinite(gasResistanceKOhms);

  if (!environmentValid) {
    Serial.println("  ERROR: environmental values outside BME680 limits.");
    return false;
  }

  bmeEnvironmentValid = true;
  Serial.print("  Temperature              : ");
  Serial.print(temperature, 2);
  Serial.println(" °C");
  Serial.print("  Humidity                 : ");
  Serial.print(humidity, 2);
  Serial.println(" %");
  Serial.print("  Pressure                 : ");
  Serial.print(pressureHpa, 2);
  Serial.println(" hPa");
  if (gasValid) {
    Serial.print("  Gas resistance           : ");
    Serial.print(gasResistanceKOhms, 2);
    Serial.println(" kΩ (not ppm)");
  } else {
    Serial.print("  Gas resistance           : unavailable (gas valid=");
    Serial.print(gasMeasurementValid ? "true" : "false");
    Serial.print(", heater stable=");
    Serial.print(heaterStable ? "true" : "false");
    Serial.println(")");
  }
  return gasValid;
}

void printSample() {
  // Always sample the MQ devices, even when a BME680 measurement fails.
  const MqReading mq135 = readMqSensor(Config::MQ135_PIN);
  const MqReading mq3 = readMqSensor(Config::MQ3_PIN);
  const float combinedGasIndex = (mq135.relativeIndex + mq3.relativeIndex) / 2.0f;
  float temperature = 0.0f;
  float humidity = 0.0f;
  float pressureHpa = 0.0f;
  float gasResistanceKOhms = 0.0f;
  bool gasValid = false;
  bool heaterStable = false;
  uint8_t bmeFieldStatus = 0;

  Serial.println();
  Serial.println("==================================================");
  Serial.println("IoTSense sensor readings");
  const bool bmeValid = printBmeReading(temperature, humidity, pressureHpa, gasResistanceKOhms,
                                        gasValid, heaterStable, bmeFieldStatus);
  printMqReading("MQ-135 (relative sensor index)", mq135);
  printMqReading("MQ-3 (relative sensor index)", mq3);

  Serial.println("Combined gas summary:");
  Serial.print("  Combined Gas Index       : ");
  Serial.print(combinedGasIndex, 2);
  Serial.println(" / 100");
  Serial.print("  Gas Status               : ");
  Serial.println(gasStatusFor(combinedGasIndex));

  Serial.println("Sensor limitations:");
  Serial.println("  MQ indices are normalized ADC readings, not calibrated ppm.");
  Serial.println("  MQ-135 is not reported as an accurate NH3 measurement.");
  Serial.println("  MQ-3 is not reported as an accurate cleaning-agent concentration.");
  Serial.println("  BME680 gas resistance is not a direct ppm measurement.");
  Serial.println("==================================================");

  // One complete newline-delimited JSON record for the website's Web Serial parser.
  Serial.print("{\"type\":\"telemetry\",\"schema_version\":1,\"device_id\":\"ESP32-WASH-001\"");
  Serial.printf(",\"boot_id\":\"%s\",\"sequence\":%lu,\"uptime_ms\":%lu",
                bootId,
                static_cast<unsigned long>(sequenceNumber++),
                static_cast<unsigned long>(millis()));
  Serial.printf(",\"mq135_raw\":%d,\"mq3_raw\":%d", mq135.raw, mq3.raw);
  Serial.printf(",\"mq135_pin_voltage_v\":%.3f,\"mq3_pin_voltage_v\":%.3f",
                mq135.adcVoltage, mq3.adcVoltage);
  Serial.printf(",\"mq135_sensor_voltage_v\":%.3f,\"mq3_sensor_voltage_v\":%.3f",
                mq135.sensorVoltage, mq3.sensorVoltage);
  Serial.printf(",\"mq135_relative_index\":%.2f,\"mq3_relative_index\":%.2f",
                mq135.relativeIndex, mq3.relativeIndex);
  Serial.printf(",\"combined_gas_index\":%.2f,\"gas_status\":\"%s\"",
                combinedGasIndex, gasStatusFor(combinedGasIndex));
  Serial.printf(",\"bme680_valid\":%s,\"bme680_gas_valid\":%s,\"bme680_heater_stable\":%s,\"bme680_field_status\":%u",
                bmeValid ? "true" : "false", gasValid ? "true" : "false",
                heaterStable ? "true" : "false", bmeFieldStatus);
  Serial.printf(",\"bme680_environment_valid\":%s", bmeEnvironmentValid ? "true" : "false");
  if (bmeEnvironmentValid) {
    Serial.printf(",\"temperature_c\":%.2f,\"humidity_pct\":%.2f,\"pressure_hpa\":%.2f", temperature, humidity, pressureHpa);
  } else {
    Serial.print(",\"temperature_c\":null,\"humidity_pct\":null,\"pressure_hpa\":null");
  }
  if (gasValid) Serial.printf(",\"gas_resistance_kohm\":%.2f", gasResistanceKOhms);
  else Serial.print(",\"gas_resistance_kohm\":null");
  Serial.printf(",\"mq135_adc_mv\":%lu,\"mq3_adc_mv\":%lu,\"mq135_average_raw\":%.2f,\"mq3_average_raw\":%.2f,\"mq135_average_mv\":%.2f,\"mq3_average_mv\":%.2f",
                static_cast<unsigned long>(mq135.calibratedMv), static_cast<unsigned long>(mq3.calibratedMv),
                mq135.averageRaw, mq3.averageRaw, mq135.averageMv, mq3.averageMv);
  Serial.printf(",\"bme680_heater_enabled\":%s,\"bme680_heater_temperature_c\":%u,\"bme680_heater_duration_ms\":%u,\"bme680_recovery_reason\":\"%s\"",
                bmeHeaterEnabled ? "true" : "false", bmeHeaterEnabled ? 300 : 0,
                bmeHeaterEnabled ? 100 : 0, bmeRecoveryReason);
  Serial.println(",\"bme680_simulated\":false}");
}

void setup() {
  Serial.begin(Config::SERIAL_BAUD);
  delay(250);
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
  Serial.println("System ready. Reporting every 2 seconds over USB Serial.");
  lastSampleAt = millis();
}

void loop() {
  const uint32_t now = millis();
  if (!bmeDetected && bmeRetryScheduled && bmeInitAttempts < Config::BME_MAX_INIT_ATTEMPTS
      && static_cast<int32_t>(now - nextBmeRetryAt) >= 0) {
    attemptBmeInitialization();
  }
  if (now - lastSampleAt >= Config::SAMPLE_INTERVAL_MS) {
    lastSampleAt = now;
    printSample();
  }
}

