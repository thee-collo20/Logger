"""Hourly production oven-temperature photo and readings entry page."""

import pandas as pd
import streamlit as st

from auth import require_role
from hourly_production import (
    ensure_hourly_production_table,
    get_hourly_production_captures,
    save_hourly_production_capture,
)
from nav import render_footer, render_nav

st.set_page_config(page_title="Karani Uploads | Biashara Masters Sawmill", page_icon="📷", layout="wide")
user = require_role({"Admin", "Secretary"})
render_nav()
ensure_hourly_production_table()

st.title("Hourly production capture")
st.caption(
    "Take or upload one oven-temperature photo for the production hour, then record pieces produced "
    "and average line speed. This capture is not assigned to a Paper ID."
)

# Streamlit's camera_input is not consistently able to expose phone camera detection.
# Show both choices, and use the browser camera capture hint for the rear camera.
st.markdown(
    """
    <script>
    document.querySelectorAll('input[type="file"][accept*="image"]').forEach((input) => {
        if (!input.closest('[data-testid="stCamera"]')) return;
        input.setAttribute('capture', 'environment');
    });
    </script>
    """,
    unsafe_allow_html=True,
)

capture_method = st.radio(
    "Choose how to add the oven-temperature photo",
    ["Upload a photo", "Take a photo"],
    horizontal=True,
    key="hourly_oven_photo_method",
)
photo = None
if capture_method == "Upload a photo":
    photo = st.file_uploader(
        "Choose an oven-temperature photo · JPG, PNG, or WebP · 10 MB maximum",
        type=["jpg", "jpeg", "png", "webp"],
        key="hourly_oven_photo_upload",
    )
else:
    st.caption("On a phone, choose the back/rear camera if prompted.")
    photo = st.camera_input("Take oven-temperature photo", key="hourly_oven_camera")

if photo:
    st.image(photo, caption="Captured oven temperatures", use_container_width=True)
    st.markdown("**Hourly production readings**")
    with st.form("hourly_production_readings"):
        pieces_produced = st.number_input("Number of pieces produced this hour", min_value=0, step=1)
        average_line_speed = st.number_input(
            "Average line speed", min_value=0.0, step=0.1, format="%.2f"
        )
        save_capture = st.form_submit_button("Save hourly production record", type="primary", use_container_width=True)
    if save_capture:
        try:
            capture_id = save_hourly_production_capture(
                photo.name or "oven-temperatures.jpg",
                photo.type or "image/jpeg",
                photo.getvalue(),
                int(pieces_produced),
                float(average_line_speed),
                user["username"],
            )
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(f"Hourly production record #{capture_id} saved.")
            st.rerun()

st.divider()
st.header("Hourly production records")
captures = get_hourly_production_captures()
if not captures:
    st.info("No hourly production records have been captured yet.")
else:
    summary = pd.DataFrame([
        {
            "Captured at (EAT)": item["captured_at"],
            "Shift date": item["shift_date"],
            "Shift": item["shift_name"],
            "Pieces produced": item["pieces_produced"],
            "Average line speed": item["average_line_speed"],
            "Captured by": item["captured_by"],
            "Photo": item["image_filename"],
        }
        for item in captures
    ])
    st.dataframe(summary, use_container_width=True, hide_index=True)
    for item in captures:
        title = (
            f"{item['captured_at']} EAT · {item['shift_name']} shift · "
            f"{item['pieces_produced']} pieces · average speed {item['average_line_speed']:g}"
        )
        with st.expander(title):
            st.image(item["image_data"], caption=item["image_filename"], use_container_width=True)
            st.caption(f"Record #{item['id']} · captured by {item['captured_by']}")

render_footer()
