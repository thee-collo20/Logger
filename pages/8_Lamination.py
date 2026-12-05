"""Lamination order creation, machine assignment, and output dashboard."""

from datetime import datetime
import sqlite3

import pandas as pd
import streamlit as st

from auth import require_role
from db import FACTORY_TIMEZONE, shift_for_datetime
from lamination import (
    IMPREGNATION_MACHINES,
    LAMINATION_MACHINES,
    add_design_usage,
    assign_impregnation_machine,
    assign_lamination_machine,
    complete_lamination_order,
    ensure_lamination_tables,
    lamination_machine_order_counts,
    list_design_usage,
    list_lamination_orders,
    save_lamination_order,
)
from nav import render_footer, render_nav

st.set_page_config(page_title="Lamination | Biashara Masters Sawmill", page_icon="🏭", layout="wide")
user = require_role({"Admin", "Supervisor", "Operator", "Lamination Supervisor", "Impregnation Supervisor"})
render_nav()
ensure_lamination_tables()

if user["rank"] == "Operator":
    st.title("Lamination orders")
    operator_rows = []
    for order in list_lamination_orders():
        designs = list_design_usage(int(order["id"]))
        machine = order["lamination_machine"]
        machine_label = f"Machine {machine}" if machine else "Unassigned"
        if designs:
            operator_rows.extend(
                {
                    "Order name": order["paper_id"],
                    "Machine assigned": machine_label,
                    "Paper design": design["design"],
                    "Boards needed": design["boards_needed"],
                }
                for design in designs
            )
        else:
            operator_rows.append(
                {
                    "Order name": order["paper_id"],
                    "Machine assigned": machine_label,
                    "Paper design": "—",
                    "Boards needed": "—",
                }
            )
    if operator_rows:
        st.dataframe(pd.DataFrame(operator_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No lamination orders are available.")
    render_footer()
    st.stop()

is_lamination_supervisor = user["rank"] in {"Admin", "Supervisor", "Lamination Supervisor"}
# Keep impregnation assignment restricted to its supervisor role (and Admin).
is_impregnation_supervisor = user["rank"] in {"Admin", "Impregnation Supervisor"}

st.title("Lamination dashboard")
st.caption("Create orders, assign lamination machines, add paper designs, and record lamination output.")

if is_lamination_supervisor:
    if st.button("➕ Create order", type="primary", key="open_create_order"):
        st.session_state["show_create_lamination_order"] = True

    if st.session_state.get("show_create_lamination_order", False):
        st.subheader("New lamination order")
        st.write("Add each paper design and the number of boards required under this order name.")
        with st.form("create_lamination_order", clear_on_submit=True):
            order_name = st.text_input("Order name", placeholder="e.g. Beula")
            lamination_machine = st.selectbox(
                "Lamination machine",
                LAMINATION_MACHINES,
                format_func=lambda machine: f"Machine {machine}",
            )
            design_rows = st.data_editor(
                pd.DataFrame([{"Paper design": "", "Boards needed": 0}]),
                num_rows="dynamic",
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Paper design": st.column_config.TextColumn("Paper design"),
                    "Boards needed": st.column_config.NumberColumn("Boards needed", min_value=0, step=1),
                },
                key="new_order_designs",
            )
            create_order = st.form_submit_button("Save order", type="primary")

        if st.button("Cancel", key="cancel_create_order"):
            st.session_state["show_create_lamination_order"] = False
            st.rerun()

        if create_order:
            cleaned_designs = []
            for _, design_row in design_rows.iterrows():
                design_value = design_row["Paper design"]
                if pd.isna(design_value):
                    continue
                design_name = str(design_value).strip()
                if design_name:
                    boards_value = design_row["Boards needed"]
                    boards = 0 if pd.isna(boards_value) else int(boards_value)
                    cleaned_designs.append((design_name, boards))
            if not order_name.strip():
                st.error("Enter an order name.")
            elif not cleaned_designs:
                st.error("Add at least one paper design and its boards needed.")
            else:
                shift_date, shift_name = shift_for_datetime(datetime.now(FACTORY_TIMEZONE))
                try:
                    order_id = save_lamination_order(
                        order_name,
                        shift_date,
                        shift_name,
                        None,
                        lamination_machine,
                        None,
                        None,
                        user["username"],
                    )
                    for design_name, boards in cleaned_designs:
                        add_design_usage(order_id, design_name, 0, boards, user["username"])
                except sqlite3.IntegrityError:
                    st.error("An order with that name already exists for the current shift.")
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.session_state["show_create_lamination_order"] = False
                    st.success("Order created with its paper designs and board quantities.")
                    st.rerun()

orders = list_lamination_orders()

if is_impregnation_supervisor:
    st.subheader("Impregnation assignment queue")
    if not orders:
        st.info("No orders yet. Create an order to show it in this queue.")
    else:
        awaiting = sum(not row["impregnation_machine"] for row in orders)
        metric_cols = st.columns(3)
        metric_cols[0].metric("Total orders", len(orders))
        metric_cols[1].metric("Awaiting assignment", awaiting)
        metric_cols[2].metric("Assigned", len(orders) - awaiting)
        for row in orders:
            current_machine = row["impregnation_machine"]
            status = f"Machine {current_machine}" if current_machine else "Unassigned"
            with st.expander(f"{row['paper_id']} · {status} · {int(row['design_count'])} design(s)"):
                for design in list_design_usage(int(row["id"])):
                    st.write(f"• **{design['design']}** — {design['boards_needed']:g} boards")
                options = list(IMPREGNATION_MACHINES)
                selected = st.selectbox(
                    "Assign impregnation machine",
                    options,
                    index=options.index(current_machine) if current_machine in options else 0,
                    format_func=lambda machine: f"Machine {machine}",
                    key=f"imp_machine_{row['id']}",
                )
                if st.button("Save assignment", type="primary", key=f"save_imp_{row['id']}"):
                    assign_impregnation_machine(int(row["id"]), selected, user["username"])
                    st.success(f"{row['paper_id']} assigned to impregnation Machine {selected}.")
                    st.rerun()

if is_lamination_supervisor:
    st.subheader("Orders and lamination output")
    if not orders:
        st.info("Create an order above to get started.")
    for row in orders:
        order_name = row["paper_id"]
        machine = row["lamination_machine"] or "Unassigned"
        done = bool(row["order_done"])
        status = "Done" if done else "Awaiting output"
        with st.expander(f"{order_name} · Machine {machine} · {status}"):
            design_rows = list_design_usage(int(row["id"]))
            if design_rows:
                st.dataframe(
                    pd.DataFrame([
                        {"Paper design": item["design"], "Boards needed": item["boards_needed"]}
                        for item in design_rows
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No paper designs have been added to this order yet.")

            st.write(f"Total boards needed: **{int(row['total_boards_needed'] or 0)}**")
            machine_options = list(LAMINATION_MACHINES)
            selected_lamination_machine = st.selectbox(
                "Assign lamination machine",
                machine_options,
                index=machine_options.index(row["lamination_machine"])
                if row["lamination_machine"] in machine_options else 0,
                format_func=lambda selected: f"Machine {selected}",
                key=f"lamination_machine_{row['id']}",
            )
            if st.button("Save lamination machine", type="primary", key=f"save_lamination_machine_{row['id']}"):
                try:
                    assign_lamination_machine(int(row["id"]), selected_lamination_machine, user["username"])
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.success(f"{order_name} assigned to lamination Machine {selected_lamination_machine}.")
                    st.rerun()

            st.markdown("**Add paper designs to this saved order**")
            with st.form(f"add_order_designs_{row['id']}"):
                additional_designs = st.data_editor(
                    pd.DataFrame([{"Paper design": "", "Boards needed": 0}]),
                    num_rows="dynamic",
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "Paper design": st.column_config.TextColumn("Paper design"),
                        "Boards needed": st.column_config.NumberColumn("Boards needed", min_value=0, step=1),
                    },
                    key=f"additional_designs_{row['id']}",
                )
                add_designs_submitted = st.form_submit_button("Add designs", type="primary")
            if add_designs_submitted:
                designs_to_add = []
                for _, design_row in additional_designs.iterrows():
                    design_value = design_row["Paper design"]
                    if pd.isna(design_value):
                        continue
                    design_name = str(design_value).strip()
                    if not design_name:
                        continue
                    boards_value = design_row["Boards needed"]
                    boards = 0 if pd.isna(boards_value) else int(boards_value)
                    designs_to_add.append((design_name, boards))
                if not designs_to_add:
                    st.error("Enter at least one paper design to add.")
                else:
                    try:
                        for design_name, boards in designs_to_add:
                            add_design_usage(int(row["id"]), design_name, 0, boards, user["username"])
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        st.success(f"Added {len(designs_to_add)} paper design(s) to {order_name}.")
                        st.rerun()

            if done:
                st.success(f"Laminated output recorded: {row['laminated_boards_output']:g} boards.")
            else:
                with st.form(f"lamination_output_{row['id']}"):
                    output = st.number_input(
                        "Lamination machine output (boards)",
                        min_value=0.0,
                        step=1.0,
                        key=f"output_value_{row['id']}",
                    )
                    record_output = st.form_submit_button("Record output and complete order", type="primary")
                if record_output:
                    try:
                        complete_lamination_order(int(row["id"]), output, user["username"])
                    except ValueError as error:
                        st.error(str(error))
                    else:
                        st.success("Lamination output saved; order marked done.")
                        st.rerun()

    st.subheader("Completed orders by lamination machine")
    machine_counts = lamination_machine_order_counts()
    chart_data = pd.DataFrame(
        {"Completed orders": [item["completed_orders"] for item in machine_counts]},
        index=[f"Machine {item['machine']}" for item in machine_counts],
    )
    st.bar_chart(chart_data, use_container_width=True)

render_footer()
