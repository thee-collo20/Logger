"""Simple supervisor dashboard for lamination orders and machine assignments."""

from datetime import datetime
import sqlite3

import streamlit as st

from auth import require_role
from db import FACTORY_TIMEZONE, shift_for_datetime
from lamination import (
    IMPREGNATION_MACHINES,
    LAMINATION_MACHINES,
    add_design_usage,
    assign_impregnation_machine,
    delete_design_usage,
    ensure_lamination_tables,
    list_design_usage,
    list_lamination_orders,
    save_lamination_order,
)
from nav import render_footer, render_nav

st.set_page_config(page_title="Lamination | Biashara Masters Sawmill", page_icon="🏭", layout="wide")
user = require_role({"Admin", "Supervisor", "Lamination Supervisor", "Impregnation Supervisor"})
render_nav()
ensure_lamination_tables()

is_lamination_supervisor = user["rank"] in {"Admin", "Supervisor", "Lamination Supervisor"}
is_impregnation_supervisor = user["rank"] in {"Admin", "Supervisor", "Impregnation Supervisor"}

st.title("Lamination & impregnation")
st.caption("Create an order with its paper designs and board quantities, then assign it to an impregnation machine.")

if is_lamination_supervisor:
    with st.container(border=True):
        st.subheader("Create an order")
        with st.form("create_lamination_order", clear_on_submit=True):
            order_name = st.text_input("Order name", placeholder="e.g. Living room panels")
            lamination_choice = st.selectbox(
                "Lamination machine (optional)",
                ["Unassigned", *LAMINATION_MACHINES],
                format_func=lambda machine: machine if machine == "Unassigned" else f"Machine {machine}",
            )
            submitted = st.form_submit_button("Create order", type="primary")
        if submitted:
            shift_date, shift_name = shift_for_datetime(datetime.now(FACTORY_TIMEZONE))
            try:
                save_lamination_order(
                    order_name,
                    shift_date,
                    shift_name,
                    None,
                    None if lamination_choice == "Unassigned" else lamination_choice,
                    None,
                    None,
                    user["username"],
                )
            except sqlite3.IntegrityError:
                st.error("An order with that name already exists for the current shift.")
            except ValueError as error:
                st.error(str(error))
            else:
                st.success("Order created. Add its paper designs below.")
                st.rerun()

orders = list_lamination_orders()

if is_impregnation_supervisor:
    st.subheader("Impregnation assignment queue")
    if not orders:
        st.info("There are no orders yet. A lamination supervisor must create an order first.")
    else:
        unassigned = [row for row in orders if not row["impregnation_machine"]]
        assigned = [row for row in orders if row["impregnation_machine"]]
        metric_cols = st.columns(3)
        metric_cols[0].metric("Total orders", len(orders))
        metric_cols[1].metric("Awaiting assignment", len(unassigned))
        metric_cols[2].metric("Assigned", len(assigned))

        for row in orders:
            name = row["paper_id"]
            current_machine = row["impregnation_machine"]
            status = f"Machine {current_machine}" if current_machine else "Needs machine assignment"
            with st.expander(f"{name} · {status} · {int(row['design_count'])} design(s)"):
                designs = list_design_usage(int(row["id"]))
                if designs:
                    for design in designs:
                        st.write(f"• **{design['design']}** — {design['boards_needed']:g} boards")
                else:
                    st.caption("No paper designs have been added yet.")
                if is_impregnation_supervisor:
                    options = list(IMPREGNATION_MACHINES)
                    selected = st.selectbox(
                        "Assign impregnation machine",
                        options,
                        index=options.index(current_machine) if current_machine in options else 0,
                        format_func=lambda machine: f"Machine {machine}",
                        key=f"imp_machine_{row['id']}",
                    )
                    if st.button("Save assignment", type="primary", key=f"save_imp_{row['id']}"):
                        try:
                            assign_impregnation_machine(int(row["id"]), selected, user["username"])
                        except ValueError as error:
                            st.error(str(error))
                        else:
                            st.success(f"{name} assigned to impregnation Machine {selected}.")
                            st.rerun()

if is_lamination_supervisor:
    st.subheader("Orders and paper designs")
    if not orders:
        st.info("Create an order above to get started.")
    for row in orders:
        name = row["paper_id"]
        with st.expander(f"{name} · {int(row['design_count'])} design(s) · {int(row['total_boards_needed'] or 0)} boards"):
            designs = list_design_usage(int(row["id"]))
            if designs:
                for design in designs:
                    cols = st.columns([5, 2, 1])
                    cols[0].write(f"**{design['design']}**")
                    cols[1].write(f"{design['boards_needed']:g} boards")
                    if cols[2].button("Remove", key=f"remove_design_{design['id']}"):
                        delete_design_usage(int(design["id"]))
                        st.rerun()
            else:
                st.caption("No paper designs added yet.")

            with st.form(f"add_design_{row['id']}", clear_on_submit=True):
                design_name = st.text_input("Paper design", key=f"design_name_{row['id']}")
                boards_needed = st.number_input(
                    "Boards needed",
                    min_value=0,
                    step=1,
                    key=f"boards_needed_{row['id']}",
                )
                add_design = st.form_submit_button("Add design to order")
            if add_design:
                try:
                    add_design_usage(
                        int(row["id"]),
                        design_name,
                        0,
                        float(boards_needed),
                        user["username"],
                    )
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.success("Paper design added to the order.")
                    st.rerun()

            st.caption(
                f"Impregnation: {f'Machine {row[\"impregnation_machine\"]}' if row['impregnation_machine'] else 'Unassigned'}"
                f" · Lamination: {f'Machine {row[\"lamination_machine\"]}' if row['lamination_machine'] else 'Unassigned'}"
            )

render_footer()
