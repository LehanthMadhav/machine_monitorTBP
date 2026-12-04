# Setup on a new computer

These steps install the dashboard and flash the firmware using the existing ESP32 and MPU6050 hardware.

## 1. Get the project

Install Git if needed, then clone the repository:

```powershell
git clone https://github.com/LehanthMadhav/machine_health_monitor.git
cd machine_health_monitor
```

Alternatively, download the repository as a ZIP from GitHub and extract it.

## 2. Install and upload the ESP32 firmware

1. Install Arduino IDE 2.x.
2. In Arduino IDE Boards Manager, install the Espressif ESP32 board package.
3. Connect the ESP32 by USB and select the correct ESP32 board and COM port in Arduino IDE.
4. Open `firmware/test_i2c/test_i2c.ino`, upload it, and open Serial Monitor at `115200` baud. Confirm that the MPU6050 is found at address `0x68`.
5. If the sensor is found, open `firmware/main/Vibration_Monitor_ESP32.ino`, upload it, and use Serial Monitor at `115200` baud to confirm that it prints the CSV header and measurement rows.

If upload fails, check the selected board/port, USB data cable, driver, sensor wiring, and board-specific boot-button instructions.

## 3. Install and run the Python dashboard

Install Python 3.11 or newer. From the project root, run:

```powershell
cd MachineHealthMonitor
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app_alarm.py
```

Open the local URL printed by Streamlit (usually `http://localhost:8501`). To run the dashboard without the audible alarm controls, use `app.py` instead:

```powershell
python -m streamlit run app.py
```

If PowerShell prevents environment activation, run the app using the virtual environment directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app_alarm.py
```

## 4. Connect and calibrate

1. Keep the ESP32 connected by USB and close Arduino Serial Monitor so it releases the COM port.
2. In the dashboard, choose the ESP32 COM port and select **Connect ESP32**.
3. Stop the motor and select **1. Calibrate Motor OFF**. Wait for the OFF calibration to complete.
4. Start the motor, wait until it is running steadily, and select **2. Calibrate Healthy Motor**.
5. Select **Start Monitoring** after calibration succeeds.
6. Use **Test alarm sound** to check the laptop sound independently of sensor readings. The built-in audible alarm uses Windows system sound support.

If the dashboard cannot distinguish the motor states automatically, enable manual motor-state mode and explicitly set the physical state during each calibration and while monitoring. Use stable mounting and repeat calibration if the sensor position or machine changes.

## Local output and privacy

The app writes its calibration profile and downloadable measurement CSV beside the Python application. These machine-specific files are ignored by Git and are not part of this repository. Recalibrate on every computer or sensor mounting; do not copy another machine's profile and treat it as a valid baseline.

## Troubleshooting

- **No COM port appears:** reconnect the ESP32, check its USB data cable and driver, and close other serial tools.
- **I2C scanner finds no sensor:** check SDA/SCL, common ground, module power requirements, and the sensor address. The firmware expects address `0x68`.
- **No live readings:** confirm the main firmware is uploaded, Serial Monitor is closed, and the selected baud rate is `115200`.
- **Invalid windows are ignored:** the firmware targets 512 samples at 200 Hz; check for timing errors and sensor connection problems.
- **Alarm is silent:** laptop beeps require a supported Windows system sound device and may be muted by operating-system settings.
- **Python dependency error:** activate the project virtual environment and reinstall `MachineHealthMonitor/requirements.txt`.
