"""Lamination orders, machine assignments, plate temperatures, and paper usage."""

from datetime import date
import sqlite3

import pandas as pd
import streamlit as st

from auth import require_role
from db import FACTORY_TIMEZONE, SHIFT_NAMES, shift_for_datetime
from lamination import (
    IMPREGNATION_MACHINES, LAMINATION_MACHINES, add_design_usage,
    assign_impregnation_machine, complete_lamination_order, delete_design_usage,
    delete_lamination_order, ensure_lamination_tables, list_design_usage,
    list_lamination_orders, save_lamination_order,
)
from nav import render_footer, render_nav

st.set_page_config(page_title="Lamination | Biashara Masters Sawmill", page_icon="🪵", layout="wide")
user = require_role({"Admin", "Supervisor"})
render_nav()
ensure_lamination_tables()
st.title("Lamination orders")
st.caption("Orders guide impregnation. Supervisors assign impregnation machines; only Admins manage lamination details.")

orders = list_lamination_orders()
if user["rank"] == "Admin":
    st.subheader("Create or edit an order")
    edit_options = [None, *[int(row["id"]) for row in orders]]
    selected_order_id = st.selectbox(
        "Order to edit (or create a new order)", edit_options,
        format_func=lambda oid: "Create new order" if oid is None else next(
            f"Paper ID {row['paper_id']} · {row['shift_date']} {row['shift_name']}" for row in orders if int(row["id"]) == oid
        ), key="lamination_edit_order",
    )
    selected_order = next((row for row in orders if int(row["id"]) == selected_order_id), None)
    now = date.fromisoformat(shift_for_datetime(__import__("datetime").datetime.now(FACTORY_TIMEZONE))[0])
    with st.form("lamination_order_form"):
        paper_id = st.text_input("Paper ID", value=str(selected_order["paper_id"]) if selected_order else "")
        cols = st.columns(2)
        shift_date = cols[0].date_input("Shift start date", value=date.fromisoformat(selected_order["shift_date"]) if selected_order else now)
        shift_name = cols[1].selectbox("Shift", SHIFT_NAMES, index=SHIFT_NAMES.index(selected_order["shift_name"]) if selected_order else 0)
        imp_options = ["Unassigned", *IMPREGNATION_MACHINES]
        lam_options = ["Unassigned", *LAMINATION_MACHINES]
        imp_current = selected_order.get("impregnation_machine") if selected_order else None
        lam_current = selected_order.get("lamination_machine") if selected_order else None
        machine_cols = st.columns(2)
        impregnation_machine = machine_cols[0].selectbox("Impregnation machine", imp_options, index=imp_options.index(imp_current) if imp_current in imp_options else 0)
        lamination_machine = machine_cols[1].selectbox("Lamination machine", lam_options, index=lam_options.index(lam_current) if lam_current in lam_options else 0)
        temp_cols = st.columns(2)
        gloss_temperature = temp_cols[0].number_input("Gloss plate temperature (°C)", min_value=0.0, value=float(selected_order["gloss_temperature"] or 0) if selected_order else 0.0, step=1.0)
        textured_temperature = temp_cols[1].number_input("Textured plate temperature (°C)", min_value=0.0, value=float(selected_order["textured_temperature"] or 0) if selected_order else 0.0, step=1.0)
        save = st.form_submit_button("Save order", type="primary")
    if save:
        try:
            save_lamination_order(
                paper_id, shift_date.isoformat(), shift_name,
                None if impregnation_machine == "Unassigned" else impregnation_machine,
                None if lamination_machine == "Unassigned" else lamination_machine,
                gloss_temperature, textured_temperature, user["username"],
                order_id=selected_order_id,
            )
        except sqlite3.IntegrityError:
            st.error("An order already exists for that Paper ID and shift.")
        except ValueError as error:
            st.error(str(error))
        else:
            st.success("Order saved.")
            st.rerun()

    if selected_order:
        st.subheader("Laminated boards output")
        with st.form("lamination_completion_form"):
            laminated_boards_output = st.number_input(
                "Laminated boards output",
                min_value=0.0,
                value=float(selected_order["laminated_boards_output"] or 0),
                step=1.0,
            )
            order_done = st.form_submit_button("Order done", type="primary")
        if order_done:
            try:
                complete_lamination_order(selected_order_id, laminated_boards_output, user["username"])
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("Order marked as done.")
                st.rerun()

    st.subheader("Design-specific paper usage")
    if selected_order:
        usage_rows = list_design_usage(selected_order_id)
        if usage_rows:
            st.dataframe(pd.DataFrame([{
                "Design entry": row["id"],
                "Decorative paper design": row["design"],
                "Paper usage": row["paper_usage"],
                "Boards needed": row["boards_needed"],
            } for row in usage_rows]), use_container_width=True, hide_index=True)
            delete_id = st.selectbox("Design entry to remove", [None, *[row["id"] for row in usage_rows]], format_func=lambda uid: "Choose entry" if uid is None else f"Entry {uid}")
            if delete_id is not None and st.button("Remove design entry"):
                delete_design_usage(delete_id)
                st.rerun()
        with st.form("lamination_usage_form", clear_on_submit=True):
            design = st.text_input("Decorative paper design")
            paper_usage = st.number_input("Paper usage", min_value=0.0, step=1.0)
            boards_needed = st.number_input("Amount of boards needed", min_value=0, step=1)
            add_usage = st.form_submit_button("Add design usage")
        if add_usage:
            try:
                add_design_usage(selected_order_id, design, paper_usage, boards_needed, user["username"])
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("Paper usage and boards needed saved.")
                st.rerun()
    elif selected_order_id is None:
        st.info("Save an order, then select it above to enter its design-specific paper usage and boards needed.")

    if selected_order and st.button("Delete selected order", type="secondary"):
        delete_lamination_order(selected_order_id)
        st.rerun()
else:
    st.subheader("Assign orders to impregnation machines")
    if not orders:
        st.info("No lamination orders have been created yet.")
    else:
        labels = {int(row["id"]): f"Paper ID {row['paper_id']} · {row['shift_date']} {row['shift_name']} · currently {row['impregnation_machine'] or 'unassigned'}" for row in orders}
        order_id = st.selectbox("Order", list(labels), format_func=lambda oid: labels[oid])
        current = next(row for row in orders if int(row["id"]) == order_id)
        machine = st.selectbox("Assign to impregnation machine", IMPREGNATION_MACHINES, index=IMPREGNATION_MACHINES.index(current["impregnation_machine"]) if current["impregnation_machine"] in IMPREGNATION_MACHINES else 0)
        if st.button("Save machine assignment", type="primary"):
            assign_impregnation_machine(order_id, machine, user["username"])
            st.success("Impregnation assignment saved.")
            st.rerun()

if orders:
    st.divider()
    st.subheader("All orders")
    st.dataframe(pd.DataFrame([{
        "Paper ID": row["paper_id"], "Shift date": row["shift_date"], "Shift": row["shift_name"],
        "Impregnation machine": row["impregnation_machine"] or "Unassigned",
        "Lamination machine": row["lamination_machine"] or "Unassigned",
        "Gloss plate (°C)": row["gloss_temperature"], "Textured plate (°C)": row["textured_temperature"],
        "Laminated boards output": row["laminated_boards_output"],
        "Order status": "Done" if row["order_done"] else "Open",
        "Design count": row["design_count"], "Paper usage": row["total_paper_usage"],
        "Boards needed": row["total_boards_needed"],
    } for row in orders]), use_container_width=True, hide_index=True)
render_footer()
