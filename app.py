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
refresh_sec = st.sidebar.selectbox("Live refresh interval (sec)", [1, 2, 5, 10, 60, 300, 900, 1800, 3600], index=2)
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


# --- ADAPTATION_TAB_ADDED ---
import json as _json, sqlite3 as _sqlite3, pandas as _pd, streamlit as _st
with _st.expander("AI Adaptation & 4-Week Proof", expanded=False):
    _state = _json.loads(Path("adaptation_state.json").read_text()) if Path("adaptation_state.json").exists() else {}
    _base = _json.loads(Path("baseline_week1_snapshot.json").read_text()) if Path("baseline_week1_snapshot.json").exists() else {}
    c1, c2, c3, c4 = _st.columns(4)
    c1.metric("Evaluated Days", str(_state.get("evaluated_days", 0)))
    c2.metric("EWMA Ratio", f"x{_state.get('residual_ratio', 1.0):.4f}")
    _m7 = _state.get("latest_7d_mae_w")
    c3.metric("Latest 7d MAE", f"{_m7:.2f} W" if _m7 is not None else "--")
    _mb = _base.get("mae_w")
    c4.metric("Week 1 Baseline MAE", f"{_mb:.2f} W" if _mb is not None else "--")
    try:
        _conn = _sqlite3.connect("power_log.db")
        _df = _pd.read_sql_query("SELECT * FROM prediction_comparisons ORDER BY target_date DESC", _conn)
        _conn.close()
        if not _df.empty:
            _st.line_chart(_df.sort_values("target_date").set_index("target_date")[["actual_power", "predicted_power"]])
            _st.dataframe(_df, width="stretch", hide_index=True)
        else:
            _st.info("No evaluated comparison rows yet.")
    except Exception as _e:
        _st.caption(f"Comparison table not ready yet: {_e}")


# --- DUAL_AXIS_TEMP_PRED ---
import altair as _alt
import json as _json
import pandas as _pd
import streamlit as _st

_st.subheader("Banting Temperature vs. Predicted Load (Synced Axes)")
_live_path = Path("live_reading.json")
_outlook = []
if _live_path.exists():
    try:
        _outlook = _json.loads(_live_path.read_text(encoding="utf-8")).get("forecast_outlook") or []
    except Exception:
        _outlook = []

if _outlook:
    _df = _pd.DataFrame(_outlook)
    _base = _alt.Chart(_df).encode(x=_alt.X("date:N", title="Forecast Date"))
    _temp = _base.mark_line(point=True, color="#e67e22").encode(
        y=_alt.Y("temp_c:Q", title="Temperature (°C)", scale=_alt.Scale(zero=False)),
        tooltip=["date", "temp_c", "weather_pred_w"],
    )
    _pred = _base.mark_line(point=True, strokeDash=[4, 2], color="#1f77b4").encode(
        y=_alt.Y("weather_pred_w:Q", title="Predicted Load (W)", scale=_alt.Scale(zero=False)),
        tooltip=["date", "temp_c", "weather_pred_w"],
    )
    _st.altair_chart(_alt.layer(_temp, _pred).resolve_scale(y="independent"), width="stretch")
else:
    _st.info("Waiting for forecast_outlook in live_reading.json to plot synced temperature vs. predicted load.")


# --- BUCKETED_INTERVAL_VIEW ---
import json as _json
import pandas as _pd
import streamlit as _st

_st.subheader("Bucketed Sensor View (1m / 30m / 1h)")
_bucket_label = _st.selectbox(
    "Aggregation interval",
    ["Live (raw)", "1 minute", "30 minutes", "1 hour"],
    index=1,
    key="bucket_interval_select",
)
_rule_map = {"1 minute": "1min", "30 minutes": "30min", "1 hour": "1h"}

_live_path = Path("live_reading.json")
_rows = []
if _live_path.exists():
    try:
        _d = _json.loads(_live_path.read_text(encoding="utf-8"))
        _rows = _d.get("recent_readings") or []
    except Exception:
        _rows = []

if _rows:
    _df = _pd.DataFrame(_rows)
    if _bucket_label == "Live (raw)":
        _st.dataframe(_df, width="stretch", hide_index=True)
    elif "timestamp" in _df.columns:
        _df["ts"] = _pd.to_datetime(_df["timestamp"], errors="coerce")
        _df = _df.dropna(subset=["ts"]).set_index("ts")
        _num_cols = [c for c in ["voltage_v", "current_a", "power_w", "energy_kwh", "next_day_pred_w"] if c in _df.columns]
        _agg = _df[_num_cols].resample(_rule_map[_bucket_label]).mean().dropna(how="all").reset_index()
        _st.dataframe(_agg.sort_values("ts", ascending=False), width="stretch", hide_index=True)
        if not _agg.empty and "power_w" in _agg.columns:
            _st.line_chart(_agg.set_index("ts")[["power_w"]], height=220)
    else:
        _st.info("No timestamps available in recent_readings yet.")
else:
    _st.info("Waiting for recent_readings in live_reading.json.")


# --- INTERVAL_SELECTOR_1M_PLUS ---
import time as _time
import streamlit as _st

_INTERVAL_OPTIONS = {
    "1 minute": 60,
    "5 minutes": 300,
    "15 minutes": 900,
    "30 minutes": 1800,
    "1 hour": 3600,
    "6 hours": 21600,
    "24 hours": 86400,
}

with _st.sidebar:
    _st.markdown("### Auto-Refresh (1m+)")
    _label = _st.selectbox(
        "Refresh cadence",
        list(_INTERVAL_OPTIONS.keys()),
        index=0,
        key="refresh_cadence_1m_plus",
    )
    _enabled = _st.checkbox(
        "Enable auto-refresh",
        value=False,
        key="enable_auto_refresh_1m_plus",
    )
    if _st.button("Refresh now", key="btn_refresh_now_1m_plus"):
        _st.session_state["last_manual_refresh_1m_plus"] = _time.time()
        _st.rerun()

    _period = _INTERVAL_OPTIONS[_label]
    _now = _time.time()
    _next_at = _st.session_state.get("next_refresh_at_1m_plus", _now + _period)

    if _enabled:
        _remaining = max(0, int(_next_at - _now))
        _st.caption(f"Next auto-refresh in {_remaining}s ({_label})")
        if _now >= _next_at:
            _st.session_state["next_refresh_at_1m_plus"] = _now + _period
            _st.rerun()
        else:
            _time.sleep(1)
            _st.rerun()
    else:
        _st.session_state["next_refresh_at_1m_plus"] = _now + _period
        _st.caption(f"Selected: {_label} (manual/on-interaction)")
