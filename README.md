# ESP32 Machine Health Monitor

Vibration-monitoring project using an ESP32 and MPU6050 sensor. The ESP32 samples vibration data and sends CSV measurements over USB serial; a Streamlit dashboard displays vibration trends, calibrated anomaly scores, alerts, and an optional laptop alarm.

## Project contents

- [`MachineHealthMonitor/`](./MachineHealthMonitor/) — Python dashboard and dependencies.
- [`firmware/main/Vibration_Monitor_ESP32.ino`](./firmware/main/Vibration_Monitor_ESP32.ino) — ESP32 sampling and feature-extraction firmware.
- [`firmware/test_i2c/test_i2c.ino`](./firmware/test_i2c/test_i2c.ino) — I2C scanner for checking the sensor connection.
- [`docs/SETUP.md`](./docs/SETUP.md) — setup and run instructions for a new computer.
- [`docs/HARDWARE.md`](./docs/HARDWARE.md) — wiring, board configuration, and calibration steps.

## Quick start

1. Wire the MPU6050 to the ESP32 as described in [Hardware setup](./docs/HARDWARE.md).
2. Upload the I2C scanner, verify that the sensor is found at `0x68`, then upload the main firmware.
3. Install Python and run the dashboard:

   ```powershell
   cd MachineHealthMonitor
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m streamlit run app_alarm.py
   ```

4. Connect to the ESP32 serial port in the dashboard and calibrate the motor OFF, then healthy/ON.

Follow the [complete setup guide](./docs/SETUP.md) when installing on another computer. Each installation and sensor mounting needs its own calibration. Calibration profiles and generated CSV logs are intentionally excluded from GitHub.

## Measurement notes

The firmware outputs 512-sample windows at a target rate of 200 Hz. The dashboard compares current RMS vibration against a healthy baseline using a median/MAD score. This is an experimental condition-monitoring aid; it is not a certified fault-diagnosis or safety system.
