"""Unified production entry for Paper IDs, resin content, and oven line readings."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from auth import require_role
from db import get_all_logs, init_db, insert_roll, shift_for_datetime, update_roll_fields
from nav import render_footer, render_nav

FACTORY_TIMEZONE = ZoneInfo("Africa/Nairobi")
OVEN_FIELDS = [f"oven_{number}" for number in range(1, 7)]

st.set_page_config(page_title="Production Entry | Biashara Masters Sawmill", page_icon="🪵", layout="wide")
user = require_role({"Admin", "Supervisor", "Operator", "Secretary", "Production Manager"})
render_nav()
init_db()

records = get_all_logs(descending=False)
now = datetime.now(FACTORY_TIMEZONE)
current_shift_date, current_shift_name = shift_for_datetime(now)
current_shift_count = sum(
    record.get("shift_date") == current_shift_date and record.get("shift_name") == current_shift_name
    for record in records
)
next_paper_id = current_shift_count + 1

st.title("Production Entry")
st.caption("Paper ID, resin content (RC), oven temperatures, and line settings in one place · East Africa Time")

if user["rank"] == "Production Manager":
    st.caption("Production records · read-only")
    if records:
        frame = pd.DataFrame(records)
        columns = [
            "id", "name", "shift_date", "shift_name", "right_resin", "center_resin", "left_resin",
            "gsm", "output", *OVEN_FIELDS, "line_speed", "log_time",
        ]
        st.dataframe(frame[columns], use_container_width=True, hide_index=True)
    else:
        st.info("No production records are available yet.")
else:
    # Secretaries retain their existing Paper ID-only access within the combined page.
    if user["rank"] != "Secretary":
        st.subheader("Paper ID, RC & Oven Line")
    else:
        st.subheader("Paper ID")

    st.caption(f"Upcoming Paper ID for {current_shift_name} shift: **#{next_paper_id}**")
    with st.form("paper_id_form", clear_on_submit=True):
        name_input = st.text_input("Wood Lamination Paper Name", placeholder="Enter paper name")
        gsm = st.number_input("GSM", min_value=0.0, value=0.0, step=1.0, format="%.2f")
        output = st.number_input("Output", min_value=0.0, value=0.0, step=1.0, format="%.2f")
        create_submitted = st.form_submit_button("Create Paper ID", type="primary", use_container_width=True)
    if create_submitted:
        name = name_input.strip()
        if not name:
            st.error("Please enter a paper name.")
        else:
            name = name[0].upper() + name[1:]
            insert_roll(name, gsm, output, actor=user["username"], rank=user["rank"])
            st.success(f"Paper ID #{next_paper_id} created: {name}")

    if user["rank"] != "Secretary":
        if records:
            labels = {int(record["id"]): f"ID #{record['id']} - {record.get('name') or ''}" for record in records}
            records_by_id = {int(record["id"]): record for record in records}
            selected_id = st.selectbox(
                "Select Paper ID to update",
                options=list(labels),
                format_func=lambda roll_id: labels[roll_id],
            )
            selected_record = records_by_id[selected_id]

            def current_value(field: str) -> float:
                value = pd.to_numeric(selected_record.get(field), errors="coerce")
                return float(value) if pd.notna(value) else 0.0

            st.caption("Existing values are loaded for the selected Paper ID. Save all RC and oven-line readings together.")
            with st.form("production_readings_form"):
                st.markdown("**Resin Content (RC)**")
                resin_cols = st.columns(3)
                with resin_cols[0]:
                    right_resin = st.number_input("Right resin", min_value=0.0, value=current_value("right_resin"), step=0.1, format="%.3f")
                with resin_cols[1]:
                    center_resin = st.number_input("Center resin", min_value=0.0, value=current_value("center_resin"), step=0.1, format="%.3f")
                with resin_cols[2]:
                    left_resin = st.number_input("Left resin", min_value=0.0, value=current_value("left_resin"), step=0.1, format="%.3f")

                st.markdown("**Oven Line Temperature**")
                oven_values = []
                oven_cols = st.columns(3)
                for index, field in enumerate(OVEN_FIELDS):
                    with oven_cols[index % 3]:
                        oven_values.append(
                            st.number_input(
                                f"Oven {index + 1}", value=current_value(field), step=1.0, format="%.1f"
                            )
                        )
                line_speed = st.number_input("Line Speed (L/S)", min_value=0.0, value=current_value("line_speed"), step=0.1, format="%.2f")
                log_time = st.text_input(
                    "Time (EAT, HH:MM:SS)",
                    value=str(selected_record.get("log_time") or datetime.now(FACTORY_TIMEZONE).strftime("%H:%M:%S")),
                )
                readings_submitted = st.form_submit_button(
                    "Save RC & Oven Line", type="primary", use_container_width=True
                )
            if readings_submitted:
                if not log_time.strip():
                    st.error("Please enter a time.")
                else:
                    values = {
                        "right_resin": right_resin,
                        "center_resin": center_resin,
                        "left_resin": left_resin,
                        **dict(zip(OVEN_FIELDS, oven_values)),
                        "line_speed": line_speed,
                        "log_time": log_time.strip(),
                    }
                    if update_roll_fields(
                        selected_id, values, actor=user["username"], rank=user["rank"], station="Production Entry"
                    ):
                        st.success(f"RC and oven line readings saved for {labels[selected_id]}.")
                    else:
                        st.error("The selected Paper ID no longer exists. Refresh this page and try again.")
        else:
            st.info("Create a Paper ID first, then select it here to record RC and oven line readings.")

    st.divider()
    st.subheader("Shift Paper ID register")
    if records:
        counters: dict[tuple[str, str], int] = {}
        register_rows = []
        for record in records:
            shift_date = record.get("shift_date") or "Unassigned"
            shift_name = record.get("shift_name") or "Unassigned"
            key = (shift_date, shift_name)
            counters[key] = counters.get(key, 0) + 1
            register_rows.append({
                "Paper ID": counters[key],
                "Name": record.get("name") or "",
                "Shift date": shift_date,
                "Shift": shift_name,
            })
        st.dataframe(pd.DataFrame(register_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No Paper IDs have been created yet.")

render_footer()
