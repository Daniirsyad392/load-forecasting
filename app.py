import json
import os
import sqlite3
import time
import pandas as pd
import streamlit as st

DB_FILE = "power_log.db"
LIVE_STATE_FILE = "live_reading.json"
COMFORT_TEMP_C = 27.5

st.set_page_config(page_title="AI Load Forecasting — Banting", layout="wide")
st.title("AI-Based Load Forecasting Dashboard")
st.caption("Banting, Selangor • Continuous live PZEM-004T reading • Saved once daily • Weather-driven next-day load forecast")

st.sidebar.header("Dashboard Controls")
days_limit = st.sidebar.slider("Saved days history", 1, 90, 14)
refresh_sec = st.sidebar.selectbox("Live refresh interval (sec)", [1, 2, 5, 10], index=2)
auto_refresh = st.sidebar.toggle("Continuous live reading", value=True)


def load_live_snapshot():
    if not os.path.exists(LIVE_STATE_FILE):
        return None
    try:
        with open(LIVE_STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def load_daily_logs(limit: int) -> pd.DataFrame:
    conn = sqlite3.connect(DB_FILE)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_power_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                log_date TEXT UNIQUE NOT NULL,
                day_of_week INTEGER NOT NULL,
                avg_voltage REAL NOT NULL,
                avg_current REAL NOT NULL,
                avg_power REAL NOT NULL,
                max_power REAL NOT NULL,
                energy REAL NOT NULL,
                next_day_date TEXT NOT NULL,
                next_day_temp_c REAL,
                next_day_predicted_power REAL NOT NULL
            )
            """
        )
        conn.commit()
        query = """
            SELECT
                id,
                log_date,
                avg_voltage,
                avg_current,
                avg_power,
                max_power,
                energy,
                next_day_date,
                next_day_temp_c,
                next_day_predicted_power
            FROM daily_power_logs
            ORDER BY log_date DESC
            LIMIT ?
        """
        return pd.read_sql_query(query, conn, params=(limit,))
    finally:
        conn.close()


live = load_live_snapshot()
df_daily = load_daily_logs(days_limit)

if live:
    temp_c = float(live.get("next_day_temp_c") or COMFORT_TEMP_C)
    temp_diff = round(temp_c - COMFORT_TEMP_C, 1)
    base_pred = float(live.get("base_predicted_power") or live.get("next_day_predicted_power", 0.0))
    next_pred = float(live.get("next_day_predicted_power", 0.0))
    pred_diff = round(next_pred - base_pred, 1)
    condition = live.get("next_day_condition", "Tropical Weather")
    next_date = live.get("next_day_date", "Tomorrow")

    if temp_diff > 0.5:
        st.warning(
            f"Hot Weather Alert ({live.get('location', 'Banting, Selangor')}): Tomorrow ({next_date}) is forecast at "
            f"**{temp_c:.1f} °C** ({condition}, **+{temp_diff:.1f} °C** above {COMFORT_TEMP_C}°C baseline) — "
            f"cooling/fan load forecast rises by **+{pred_diff:.1f} W** over base model."
        )
    elif temp_diff < -0.5:
        st.info(
            f"Cooler Weather Outlook ({live.get('location', 'Banting, Selangor')}): Tomorrow ({next_date}) is forecast at "
            f"**{temp_c:.1f} °C** ({condition}, **{temp_diff:.1f} °C** vs {COMFORT_TEMP_C}°C baseline) — "
            f"predicted load adjusts by **{pred_diff:.1f} W** compared to base model."
        )
    else:
        st.success(
            f"Mild Tropical Baseline ({live.get('location', 'Banting, Selangor')}): Tomorrow ({next_date}) is forecast at "
            f"**{temp_c:.1f} °C** ({condition}) near the {COMFORT_TEMP_C}°C comfort reference."
        )

    c1, c2, c3, c4 = st.columns(4, divider=True)
    c1.metric(
        "Live Power Draw",
        f"{live['power']:.1f} W",
        delta=f"Today Avg: {live.get('daily_avg_power', live['power']):.1f} W",
        delta_color="off",
    )
    c2.metric(
        "Live Voltage / Current",
        f"{live['voltage']:.1f} V",
        delta=f"{live['current']:.3f} A",
        delta_color="off",
    )
    c3.metric(
        f"Banting Temp ({next_date})",
        f"{temp_c:.1f} °C",
        delta=f"{temp_diff:+.1f} °C vs {COMFORT_TEMP_C}°C",
        delta_color="inverse",
    )
    c4.metric(
        f"Next-Day Forecast ({next_date})",
        f"{next_pred:.1f} W",
        delta=f"{pred_diff:+.1f} W from weather",
        delta_color="inverse",
    )
    st.caption(
        f"Live sensor stream active • Last poll: {live['timestamp']} • "
        f"Samples today: {live.get('samples_today', 0)} • Saved once per day to SQLite"
    )

    st.subheader("Live Sensor Readings Table")
    recent = live.get("recent_readings") or [
        {
            "timestamp": live["timestamp"],
            "voltage_v": round(float(live["voltage"]), 1),
            "current_a": round(float(live["current"]), 3),
            "power_w": round(float(live["power"]), 1),
            "energy_kwh": round(float(live["energy"]), 3),
            "next_day_pred_w": round(next_pred, 1),
        }
    ]
    st.dataframe(pd.DataFrame(recent), width="stretch", hide_index=True)
else:
    st.info("Start `sensor_logger.py` to stream live PZEM-004T readings and populate the live table.")

tab1, tab2, tab3 = st.tabs(["Load Trend & Forecast", "Banting Weather Outlook", "Daily Saved Log"])

with tab1:
    if not df_daily.empty:
        df_chart = df_daily.sort_values(by="log_date", ascending=True).set_index("log_date")
        st.line_chart(
            df_chart[["avg_power", "next_day_predicted_power"]],
            x_label="Date",
            y_label="Power (W)",
            height=340,
            alt="Daily average power compared with weather-adjusted next-day predicted power",
        )
    else:
        st.info("No daily rows saved yet. Once `sensor_logger.py` runs, daily records appear here.")

with tab2:
    outlook = live.get("forecast_outlook") if live else None
    if outlook:
        df_outlook = pd.DataFrame(outlook)
        st.dataframe(df_outlook, width="stretch", hide_index=True)
        st.line_chart(
            df_outlook.set_index("date")[["temp_c", "weather_pred_w"]],
            x_label="Forecast Date",
            y_label="Temp (°C) / Predicted Load (W)",
            height=300,
            alt="Upcoming Banting temperatures and weather-adjusted predicted load",
        )
    else:
        st.info("Banting weather outlook will populate automatically once `sensor_logger.py` fetches forecast data.")

with tab3:
    if not df_daily.empty:
        st.dataframe(df_daily, width="stretch", hide_index=True)
    else:
        st.info("No daily saved records yet in `daily_power_logs`.")

if auto_refresh:
    time.sleep(refresh_sec)
    st.rerun()
