# Hardware and wiring

## Required parts

- ESP32 development board with USB data connection.
- MPU6050 accelerometer/gyroscope breakout module.
- Jumper wires and a stable way to mount the sensor to the machine.
- Computer for uploading firmware and running the Streamlit dashboard.

## ESP32 to MPU6050 connections

| MPU6050 module | ESP32 |
| --- | --- |
| SDA | GPIO 21 |
| SCL | GPIO 22 |
| GND | GND |
| VCC | Supply supported by the specific breakout board |

Check the MPU6050 breakout's documentation for its allowed supply voltage and logic levels before connecting power. Share ground between the ESP32 and sensor. Secure the sensor firmly to the machine while it is powered off; loose mounting produces unreliable vibration measurements.

## Firmware configuration

The main sketch is configured for:

- I2C address `0x68`.
- SDA GPIO 21 and SCL GPIO 22.
- Accelerometer range of ±16 g.
- 512 samples per window at a target rate of 200 Hz.
- Serial output at 115200 baud.

If your ESP32 board uses different I2C pins, update `SDA_PIN` and `SCL_PIN` in the main sketch and the pins in the I2C test sketch. Do not change the firmware's CSV column order without updating the Python dashboard parser.

## Sensor check

Upload `firmware/test_i2c/test_i2c.ino` before the main sketch. Open Serial Monitor at 115200 baud. A detected MPU6050 should be reported at `0x68`. Resolve wiring or address issues before proceeding to live monitoring.
