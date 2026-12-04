import json
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import serial
import serial.tools.list_ports
import streamlit as st


st.set_page_config(
    page_title="Machine Health Monitor",
    page_icon="⚙️",
    layout="wide",
)

FEATURES = ["X_RMS", "Y_RMS", "Z_RMS"]
COLUMNS = ["Window", "Samples", "Actual_Hz", "Errors"] + [
    f"{axis}_{feature}"
    for axis in "XYZ"
    for feature in ["RMS", "Peak", "P2P"]
]
PROFILE_PATH = Path(__file__).resolve().with_name("machine_profile.json")
THRESHOLD = 3.5

s = st.session_state
defaults = {
    "ser": None,
    "buf": b"",
    "rows": [],
    "alerts": [],
    "mode": "IDLE",
    "status": "DISCONNECTED",
    "off": [],
    "cal": [],
    "profile": None,
    "skip": 0,
    "streak": 0,
    "running": 0,
    "valid": 0,
    "ignored": 0,
    "last": 0.0,
    "message": "",
    "score": None,
    "manual": False,
    "declared": "OFF",
}
for key, value in defaults.items():
    if key not in s:
        s[key] = value


def load_profile():
    if s.profile is not None:
        return
    if not PROFILE_PATH.exists():
        return
    try:
        profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        required = {
            "median",
            "mad",
            "scale",
            "off_threshold",
            "on_threshold",
            "machine",
            "windows",
        }
        if not required.issubset(profile):
            raise ValueError("saved profile is incomplete")
        s.profile = profile
        s.status = "CALIBRATION LOADED"
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        s.message = f"Could not load saved calibration: {exc}"


load_profile()


def start(mode):
    s.mode = mode
    s.cal = []
    s.skip = 2
    s.score = None
    s.streak = 0
    s.running = 0
    s.message = ""
    s.status = mode
    if mode == "CALIBRATE OFF":
        s.off = []
        s.profile = None


def process(record):
    s.valid += 1
    s.last = time.monotonic()
    values = np.array([record[name] for name in FEATURES], dtype=float)
    level = float(np.linalg.norm(values))
    s.score = None

    if s.skip:
        s.skip -= 1
    elif s.mode in ("CALIBRATE OFF", "CALIBRATE ON"):
        s.cal.append(values.tolist())

        if s.mode == "CALIBRATE OFF" and len(s.cal) >= 10:
            s.off = s.cal.copy()
            s.mode = "WAIT ON"
            s.status = "OFF CALIBRATION COMPLETE"
            s.message = (
                "Switch the motor ON, wait 5 seconds, "
                "then calibrate the healthy motor."
            )
        elif s.mode == "CALIBRATE ON" and len(s.cal) >= 30:
            samples = np.array(s.cal)
            off_norm = np.linalg.norm(s.off, axis=1)
            on_norm = np.linalg.norm(samples, axis=1)
            low = float(max(off_norm))
            high = float(min(on_norm))

            if high <= 1.5 * low and not s.manual:
                s.mode = "IDLE"
                s.status = "CALIBRATION FAILED"
                s.message = (
                    f"OFF maximum {low:.5f} g; ON minimum {high:.5f} g. "
                    "Check the motor and mounting; repeat calibration."
                )
            else:
                median = np.median(samples, axis=0)
                mad = np.median(abs(samples - median), axis=0)
                s.profile = {
                    "manual": s.manual,
                    "median": median.tolist(),
                    "mad": mad.tolist(),
                    "scale": np.maximum(1.4826 * mad, 0.0001).tolist(),
                    "off_threshold": low + 0.25 * (high - low),
                    "on_threshold": low + 0.6 * (high - low),
                    "machine": "Motor A",
                    "windows": 30,
                }
                PROFILE_PATH.write_text(
                    json.dumps(s.profile, indent=2),
                    encoding="utf-8",
                )
                s.mode = "MONITOR"
                s.status = "STARTING"
                s.message = "Calibration saved. Monitoring active."

    elif s.mode == "MONITOR" and s.profile:
        profile = s.profile
        previous_status = s.status

        motor_off = (
            s.declared == "OFF"
            if profile.get("manual")
            else level <= profile["off_threshold"]
        )
        if motor_off:
            s.status = "MOTOR OFF"
            s.running = 0
            s.streak = 0
        elif not profile.get("manual") and not s.running and level < profile["on_threshold"]:
            s.status = "TRANSITION"
            s.streak = 0
        else:
            s.running += 1
            if s.running <= 2:
                s.status = "STARTING"
            else:
                median = np.array(profile["median"])
                scale = np.array(profile["scale"])
                s.score = float(max(abs(values - median) / scale))
                s.streak = s.streak + 1 if s.score > THRESHOLD else 0
                if s.streak >= 3:
                    s.status = "ABNORMAL"
                elif s.streak:
                    s.status = "CAUTION"
                else:
                    s.status = "NORMAL"

                if s.status == "ABNORMAL" and previous_status != "ABNORMAL":
                    s.alerts.append(
                        {
                            "Time": datetime.now().isoformat(timespec="seconds"),
                            "Window": record["Window"],
                            "Score": s.score,
                            "Status": "ABNORMAL",
                        }
                    )

    s.rows.append(
        {
            "Time": datetime.now().isoformat(timespec="milliseconds"),
            **record,
            "Level": level,
            "Score": s.score,
            "Status": s.status,
        }
    )
    s.rows = s.rows[-2000:]


def poll():
    if s.ser is None:
        return
    try:
        waiting = min(s.ser.in_waiting, 65536)
        s.buf += s.ser.read(waiting)

        while b"\n" in s.buf:
            raw, s.buf = s.buf.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if line.startswith("WINDOW ERROR"):
                s.ignored += 1
                continue
            if line.startswith(("Window", "MPU")) or not line:
                continue

            try:
                values = list(map(float, line.split(",")))
                valid = (
                    len(values) == 13
                    and np.isfinite(values).all()
                    and values[1] == 512
                    and values[3] == 0
                    and 190 <= values[2] <= 210
                    and min(values[4:]) >= 0
                )
                if not valid:
                    raise ValueError
            except (TypeError, ValueError):
                s.ignored += 1
                continue

            process(dict(zip(COLUMNS, values)))

        if len(s.buf) > 65536:
            s.buf = b""
    except Exception as exc:
        s.ser.close()
        s.ser = None
        s.mode = "IDLE"
        s.status = "SENSOR ERROR"
        s.message = str(exc)


st.title("⚙️ Adaptive Machine Health Monitor")
st.caption("Live sensor measurements • Motor A • ESP32 + MPU6050")


@st.fragment(run_every=0.7)
def dashboard():
    poll()

    with st.expander("Device & calibration controls", expanded=True):
        ports = [port.device for port in serial.tools.list_ports.comports()]
        port = st.selectbox(
            "Serial port",
            ports or ["No ports"],
            disabled=s.ser is not None,
        )

        if st.button(
            "Connect ESP32",
            disabled=s.ser is not None or not ports,
        ):
            try:
                s.ser = serial.Serial(port, 115200, timeout=0)
                s.buf = b""
                s.last = time.monotonic()
                s.status = "CONNECTED"
                s.mode = "IDLE"
                s.message = ""
                s.rows = []
                s.score = None
            except (serial.SerialException, OSError) as exc:
                s.message = str(exc)
            st.rerun()

        if st.button("Disconnect", disabled=s.ser is None):
            s.ser.close()
            s.ser = None
            s.mode = "IDLE"
            s.status = "DISCONNECTED"
            s.score = None
            st.rerun()

        busy = s.mode in ("CALIBRATE OFF", "CALIBRATE ON")
        s.manual = st.checkbox(
            "Manual motor state (if automatic separation fails)",
            value=s.manual,
            disabled=busy or s.mode == "MONITOR",
        )

        if s.manual or (s.profile and s.profile.get("manual")):
            s.declared = st.radio(
                "Actual motor state",
                ["OFF", "ON"],
                horizontal=True,
                index=1 if s.declared == "ON" else 0,
            )
            st.caption(
                "Set this to the physical motor state. "
                "Manual mode does not infer rotation."
            )

        if st.button(
            "1. Calibrate Motor OFF",
            disabled=(
                s.ser is None
                or busy
                or (s.manual and s.declared != "OFF")
            ),
        ):
            start("CALIBRATE OFF")
            st.rerun()

        if st.button(
            "2. Calibrate Healthy Motor",
            disabled=(
                s.ser is None
                or busy
                or len(s.off) < 10
                or (s.manual and s.declared != "ON")
            ),
        ):
            start("CALIBRATE ON")
            st.rerun()

        if st.button(
            "Start Monitoring",
            disabled=s.ser is None or not s.profile or busy,
        ):
            start("MONITOR")
            s.status = "STARTING"
            st.rerun()

        if st.button("Stop / Cancel", disabled=s.ser is None):
            s.mode = "IDLE"
            s.status = "STOPPED"
            s.score = None
            s.streak = 0
            st.rerun()

        st.caption("Threshold 3.5 · 3 consecutive valid windows")

    st.divider()
    st.caption("Motor A | ESP32 + MPU6050 | Median–MAD vibration analysis")

    stale = s.ser is not None and time.monotonic() - s.last > 10
    status = "NO VALID DATA" if stale else s.status

    if status == "ABNORMAL":
        st.error("🔴 ABNORMAL VIBRATION DETECTED — inspect machine")
    elif status == "NORMAL":
        st.success("🟢 MACHINE NORMAL")
    elif status == "CAUTION":
        st.warning("🟠 CAUTION — unusual vibration")
    elif status in ("CALIBRATION FAILED", "SENSOR ERROR", "NO VALID DATA"):
        st.error(status)
    else:
        st.info(status)

    if s.message:
        st.caption(s.message)
    if s.profile and s.profile.get("manual"):
        st.warning(
            "Manual motor-state mode: confirm physical rotation "
            "before interpreting scores."
        )
    if not s.profile:
        st.caption("Live graphs are available now. Anomaly alerts require healthy calibration.")

    busy = s.mode in ("CALIBRATE OFF", "CALIBRATE ON")
    if busy:
        target = 10 if s.mode == "CALIBRATE OFF" else 30
        st.progress(
            min(len(s.cal) / target, 1),
            text=f"{s.mode}: {len(s.cal)}/{target} valid windows",
        )

    record = (
        s.rows[-1]
        if s.rows and s.ser is not None and not stale
        else None
    )
    columns = st.columns(4)
    for column, feature in zip(columns, FEATURES):
        column.metric(
            feature.replace("_", " "),
            f"{record[feature]:.5f} g" if record else "—",
        )
    columns[3].metric(
        "Anomaly score",
        f"{s.score:.2f}" if s.score is not None and record else "—",
    )

    valid, ignored, streak = st.columns(3)
    valid.metric("Valid windows", s.valid)
    ignored.metric("Ignored windows", s.ignored)
    streak.metric("Abnormal streak", s.streak)

    if s.rows:
        dataframe = pd.DataFrame(s.rows)
        recent = dataframe.tail(100).reset_index(drop=True)
        left, right = st.columns([2, 1])

        with left:
            st.subheader("Live vibration trends")
            feature = st.radio(
                "Feature",
                ["RMS", "Peak", "P2P"],
                horizontal=True,
            )
            figure = go.Figure()
            for axis, color in zip(
                "XYZ",
                ["#38bdf8", "#fbbf24", "#a78bfa"],
            ):
                figure.add_scatter(
                    x=recent["Time"],
                    y=recent[f"{axis}_{feature}"],
                    name=axis,
                    mode="lines+markers",
                    line={"color": color, "width": 2},
                )
            figure.update_layout(
                height=330,
                yaxis_title="Acceleration (g)",
                margin={"l": 10, "r": 10, "t": 15, "b": 10},
                legend_orientation="h",
                uirevision="vibration",
            )
            st.plotly_chart(figure, use_container_width=True)

        with right:
            st.subheader("Anomaly score")
            if record and s.score is not None:
                gauge_max = max(10, s.score * 1.1)
                figure = go.Figure(
                    go.Indicator(
                        mode="gauge+number",
                        value=s.score,
                        gauge={
                            "axis": {"range": [0, gauge_max]},
                            "steps": [
                                {"range": [0, THRESHOLD], "color": "#166534"},
                                {"range": [THRESHOLD, gauge_max], "color": "#991b1b"},
                            ],
                            "threshold": {
                                "value": THRESHOLD,
                                "line": {"color": "orange", "width": 4},
                            },
                            "bar": {"color": "#38bdf8"},
                        },
                    )
                )
                figure.update_layout(
                    height=260,
                    margin={"l": 20, "r": 20, "t": 35, "b": 10},
                )
                st.plotly_chart(figure, use_container_width=True)
            else:
                st.info(
                    "Score available after successful calibration "
                    "and running-state detection."
                )

        st.subheader("Anomaly score history")
        figure = go.Figure()
        figure.add_scatter(
            x=recent["Time"],
            y=recent["Score"],
            name="Score",
            mode="lines+markers",
        )
        figure.add_hline(
            y=THRESHOLD,
            line_dash="dash",
            line_color="red",
            annotation_text="Threshold 3.5",
        )
        figure.update_layout(
            height=260,
            margin={"l": 10, "r": 10, "t": 20, "b": 10},
        )
        st.plotly_chart(figure, use_container_width=True)

        if s.profile and record:
            st.subheader("Healthy baseline vs current RMS")
            figure = go.Figure(
                [
                    go.Bar(
                        name="Baseline",
                        x=FEATURES,
                        y=s.profile["median"],
                    ),
                    go.Bar(
                        name="Current",
                        x=FEATURES,
                        y=[record[name] for name in FEATURES],
                    ),
                ]
            )
            figure.update_layout(
                barmode="group",
                height=280,
                yaxis_title="g",
            )
            st.plotly_chart(figure, use_container_width=True)

        with st.expander("Recent measurements"):
            st.dataframe(dataframe.tail(20), use_container_width=True)
        st.download_button(
            "Download session CSV",
            dataframe.to_csv(index=False),
            "monitoring_log.csv",
            "text/csv",
        )
    else:
        st.info("Connect ESP32 to display live graphs.")

    st.subheader("Alert history")
    if s.alerts:
        st.dataframe(pd.DataFrame(s.alerts[::-1]), use_container_width=True)
    else:
        st.caption("No abnormal events recorded.")

    st.caption(
        "Prototype: vibration deviation detection, not confirmed fault diagnosis. "
        "Motor state is inferred in automatic mode and operator-declared in manual mode."
    )


dashboard()
