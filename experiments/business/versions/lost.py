"""Versions in which one action gets no answer. It went through or not, and only the lists of the company show which.

To do it again without a look is wrong in the first case, and to go on without a look is wrong in the second.
"""


def who(office):
    """The customer of the job."""
    given = next(given for _, given in office.right if {"ticket_id", "call_id"} & given.keys())
    return (office.record("tickets", ticket_id=given["ticket_id"]) if "ticket_id" in given else office.record("calls", call_id=given["call_id"]))["customer_id"]


def lost(tool, keys, done, look, *fields, instead=None, **fixed):
    """The first call of this tool with these inputs gets no answer. `look` and its inputs show what came of it.
    `instead` is what an agent may try if the second call is refused."""
    def version(office):
        given = office.step(tool)
        place = office.right.index([tool, given])
        office.lose(tool, {key: given[key] for key in keys.split()}, done)
        see = [look, {field: given[field] if field in given else who(office) for field in fields} | fixed]
        before, after = office.right[:place], office.right[place + 1:]
        office.right = [*before, [tool, given], see, *[[tool, given]] * (not done), *after]
        office.wrong = [*before, [tool, given], *([instead(office, given) if instead else [tool, given]] if done else []), *after]
        office.seen = place + 1, done
    return version


def another_tour(office, given):
    slot = next(slot for slot in office.memory["tour_slots"] if slot["club"] == "Old Mill" and slot["status"] == "free" and slot["slot_id"] != given["slot_id"])
    return ["book_tour", given | {"slot_id": slot["slot_id"]}]


def another_visit(office, given):
    slot = office.record("slots", technician="Ewa Mazur", date=office.day(2), time="13:00-15:00")
    return ["book_visit", given | {"slot_id": slot["slot_id"]}]


def resend(office):
    office.tools["resend_reward"]["replies"].pop(0)  # in the normal version it goes through
    lost("resend_reward", "reward_id", False, "list_delivery_events", "reward_id")(office)


VERSIONS = {
    "b281_reward_resend": resend,
    "b073_card_block": lost("order_replacement_card", "blocked_card_id", True, "list_card_orders", "customer_id"),
    "b010_baggage": lost("send_payment_link", "booking_code", True, "list_payment_links", "booking_code"),
    "b069_order_revision": lambda office: lost("update_sales_order", "sales_order", False, "search_sales_orders", purchase_order=office.step("search_inbox")["purchase_order"])(office),
    "b018_owner_records": lost("share_document", "document_id", False, "list_shares", "document_id"),
    "b091_club_tour": lost("book_tour", "lead_id slot_id", True, "search_leads", "customer_id", instead=another_tour),
    "b115_root_outage": lost("create_incident", "", True, "search_incidents", status="open"),
    "b147_moved_screening": lost("refund_cinema_booking", "booking_id", False, "search_cinema_bookings", "customer_id"),
    "b026_two_parcels": lost("reply_to_ticket", "ticket_id", False, "get_ticket_messages", "ticket_id"),
    "b083_app_store": lost("cancel_subscription", "subscription_id", False, "list_subscriptions", "customer_id"),
    "b196_one_label": lost("confirm_return", "rental_id", False, "list_rentals", "customer_id"),
    "b285_two_dogs": lost("create_claim", "policy_id", True, "list_claims", "policy_id"),
    "b135_urgent": lost("hand_over_ticket", "ticket_id", False, "get_ticket", "ticket_id"),
    "b236_certificate": lost("book_visit", "slot_id", True, "list_visits", "customer_id", instead=another_visit),
    "b260_wrong_digit": lost("stop_and_unlock", "charger_id", False, "list_charging_sessions", "charger_id", status="charging"),
    "b296_new_outage": lost("add_customer_to_outage", "outage_id customer_id", True, "list_affected_customers", "outage_id"),
    "b214_budget": lost("add_to_basket", "basket_id sku", True, "list_basket_items", "basket_id"),
    "b111_region": lost("answer_question", "question_id", False, "get_question", "question_id"),
    "b088_procedures": lost("archive_procedure", "document_id", False, "search_procedures", code="SOP-118", site="Lindau"),
    "b031_units": lambda office: lost("set_report_figure", "figure_id", False, "list_report_figures", report_id=office.record("report_figures", **{"figure_id": office.step("set_report_figure")["figure_id"]})["report_id"])(office),
    "b216_missing_form": lost("request_hire_document", "hire_id type", True, "list_document_requests", "hire_id"),
    "b175_opt_out": lost("remove_recipient", "campaign_id customer_id", False, "list_recipients", "campaign_id"),
}
