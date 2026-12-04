
#include <Wire.h>
#include <math.h>

// ================= CONFIGURATION =================

#define MPU_ADDR 0x68
#define SDA_PIN 21
#define SCL_PIN 22

#define SAMPLE_COUNT 512
#define SAMPLE_RATE 200
#define SAMPLE_INTERVAL_US 5000

#define ACCEL_SCALE 2048.0f

// ================= SAMPLE STORAGE =================

float ax[SAMPLE_COUNT];
float ay[SAMPLE_COUNT];
float az[SAMPLE_COUNT];

unsigned long windowNumber = 0;

// ================= FEATURE STRUCTURE =================

struct Features {
  float rms;
  float peak;
  float p2p;
};

// ================= REGISTER FUNCTIONS =================

bool writeRegister(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(value);

  return Wire.endTransmission() == 0;
}

// ================= SENSOR INITIALIZATION =================

bool initializeMPU() {

  // Reset sensor
  if (!writeRegister(0x6B, 0x80)) return false;
  delay(100);

  // Wake up and select clock
  if (!writeRegister(0x6B, 0x01)) return false;
  delay(100);

  // Digital low-pass filter: approximately 94 Hz
  if (!writeRegister(0x1A, 0x02)) return false;

  // Internal sample rate: 1000 / (1 + 4) = 200 Hz
  if (!writeRegister(0x19, 0x04)) return false;

  // Accelerometer range: +/-16g
  if (!writeRegister(0x1C, 0x18)) return false;

  return true;
}

// ================= READ ACCELERATION =================

bool readAcceleration(float &x, float &y, float &z) {

  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);

  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  if (Wire.requestFrom(
        (uint8_t)MPU_ADDR,
        (uint8_t)6,
        true
      ) != 6) {
    return false;
  }

  int16_t rawX = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );

  int16_t rawY = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );

  int16_t rawZ = (int16_t)(
    ((uint16_t)Wire.read() << 8) | Wire.read()
  );

  x = rawX / ACCEL_SCALE;
  y = rawY / ACCEL_SCALE;
  z = rawZ / ACCEL_SCALE;

  return true;
}

// ================= FEATURE EXTRACTION =================

Features calculateFeatures(float *data) {

  Features result;

  double sum = 0.0;

  for (int i = 0; i < SAMPLE_COUNT; i++) {
    sum += data[i];
  }

  float mean = sum / SAMPLE_COUNT;

  double sumSquares = 0.0;

  float peak = 0.0;
  float minimum = data[0] - mean;
  float maximum = data[0] - mean;

  for (int i = 0; i < SAMPLE_COUNT; i++) {

    float centered = data[i] - mean;

    sumSquares += (double)centered * centered;

    float absoluteValue = fabsf(centered);

    if (absoluteValue > peak) {
      peak = absoluteValue;
    }

    if (centered < minimum) {
      minimum = centered;
    }

    if (centered > maximum) {
      maximum = centered;
    }
  }

  result.rms = sqrt(sumSquares / SAMPLE_COUNT);
  result.peak = peak;
  result.p2p = maximum - minimum;

  return result;
}

// ================= SETUP =================

void setup() {

  Serial.begin(115200);

  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);
  Wire.setTimeOut(20);

  delay(1000);

  while (!initializeMPU()) {
    Serial.println("MPU6050 INIT ERROR");
    delay(1000);
  }

  Serial.println("MPU6050 READY");

  Serial.println(
    "Window,Samples,Actual_Hz,Errors,"
    "X_RMS,X_Peak,X_P2P,"
    "Y_RMS,Y_Peak,Y_P2P,"
    "Z_RMS,Z_Peak,Z_P2P"
  );
}

// ================= MAIN LOOP =================

void loop() {

  windowNumber++;

  int errors = 0;

  uint32_t nextSample = micros();

  uint32_t firstSampleTime = 0;
  uint32_t lastSampleTime = 0;

  // Collect one measurement window

  for (int i = 0; i < SAMPLE_COUNT; i++) {

    while ((int32_t)(micros() - nextSample) < 0) {
      delayMicroseconds(50);
    }

    uint32_t sampleTime = micros();

    if (i == 0) {
      firstSampleTime = sampleTime;
    }

    lastSampleTime = sampleTime;

    bool success = readAcceleration(
      ax[i],
      ay[i],
      az[i]
    );

    if (!success) {
      errors++;
      break;
    }

    nextSample += SAMPLE_INTERVAL_US;

    // Reject a window if sampling misses its deadline
    if ((int32_t)(micros() - nextSample) >= 0) {
      errors++;
      break;
    }
  }

  // Ignore incomplete or invalid windows

  if (errors > 0) {

    Serial.print("WINDOW ERROR,");
    Serial.println(errors);

    delay(100);
    return;
  }

  // Calculate actual average sampling frequency

  float durationSeconds =
    (lastSampleTime - firstSampleTime) / 1000000.0f;

  float actualHz =
    (SAMPLE_COUNT - 1) / durationSeconds;

  // Calculate vibration features

  Features x = calculateFeatures(ax);
  Features y = calculateFeatures(ay);
  Features z = calculateFeatures(az);

  // Send CSV output

  Serial.print(windowNumber);
  Serial.print(",");

  Serial.print(SAMPLE_COUNT);
  Serial.print(",");

  Serial.print(actualHz, 2);
  Serial.print(",");

  Serial.print(errors);
  Serial.print(",");

  Serial.print(x.rms, 6);
  Serial.print(",");

  Serial.print(x.peak, 6);
  Serial.print(",");

  Serial.print(x.p2p, 6);
  Serial.print(",");

  Serial.print(y.rms, 6);
  Serial.print(",");

  Serial.print(y.peak, 6);
  Serial.print(",");

  Serial.print(y.p2p, 6);
  Serial.print(",");

  Serial.print(z.rms, 6);
  Serial.print(",");

  Serial.print(z.peak, 6);
  Serial.print(",");

  Serial.println(z.p2p, 6);
}
