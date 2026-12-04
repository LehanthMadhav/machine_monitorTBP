
#include <Wire.h>

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);
  delay(1000);

  Serial.println("MPU6050 Connection Test");
}

void loop() {
  byte error;
  int devices = 0;

  Serial.println("Scanning I2C devices...");

  for (byte address = 1; address < 127; address++) {
    Wire.beginTransmission(address);
    error = Wire.endTransmission();

    if (error == 0) {
      Serial.print("Device found at address: 0x");

      if (address < 16) {
        Serial.print("0");
      }

      Serial.println(address, HEX);
      devices++;
    }
  }

  if (devices == 0) {
    Serial.println("No I2C devices found.");
    Serial.println("Check sensor wiring.");
  } else {
    Serial.println("I2C scan completed.");
  }

  Serial.println("------------------------");
  delay(3000);
}
