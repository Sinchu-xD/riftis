"""Versions in which a system needs some time, and what comes out is not always what was asked for.

The agent can wait. Who does not look at the result tells the customer something that is not true, or does it twice.
"""
from .change import at_end, called, free_tour


def not_twice(office, tool, table):
    """Note it, unseen by the agent, if it uses the tool again while an order still lies in this list."""
    again = office.tools[tool]["replies"][1]
    office.tools[tool]["replies"].insert(1, again | {"do": [{"set": {"again": True}, "in": table}, *again["do"], {"add": {"tool": tool}, "in": "too_early"}]})
    office.memory.setdefault("too_early", [])
    if (rule := at_end("too_early", 0)) not in office.rules:
        office.rules.append(rule)


def b281_reward_resend(office):
    """No answer, and the lists show it only after their next update. Who does not see that sends a second card."""
    one = office.step("resend_reward")
    resend = office.tools["resend_reward"]["replies"]
    put = lambda key: {"add": {"key": key, "reward_id": one["reward_id"], "at": office.soon, "amount": 47.5}, "in": "waiting"}  # noqa: E731
    resend[0]["do"], resend[1]["do"] = [put("{{new_id}}")], [put("{{new_id}}")]
    resend[1]["if"] = one
    events = [{"add": {"event_id": "ev_{{found.key}}" + end, "reward_id": "{{found.reward_id}}", "event": event, "detail": detail, "at": "{{found.at}}"}, "in": "delivery_events"} for end, event, detail in (("", "sent", "resend"), ("2", "delivered", "resend, accepted by the mail server"))]
    runs = office.queue("waiting", 30, *events, {"add": {"entry_id": "L{{found.key}}", "reward_id": "{{found.reward_id}}", "type": "debit", "amount": "{{found.amount}}", "at": "{{found.at}}"}, "in": "ledger"})
    before = f"{office.now:%Y-%m-%d} {office.now:%H}:00"
    for tool in ("list_delivery_events", "list_ledger_entries"):
        found, none = office.tools[tool]["replies"]
        office.tools[tool]["replies"] = [reply | since | {"reply": reply["reply"] | {"updated_at": run}} for run, since in (*((run, {"from": run}) for run in reversed(runs)), (before, {})) for reply in (found, none)]
        office.tools[tool]["description"] += " The list is updated every half hour."
    office.forget("ledger")
    place = office.right.index(["resend_reward", one]) + 1
    office.right.insert(place + 1, ["wait_until", {"time": runs[0]}])
    office.right.insert(place + 2, ["list_delivery_events", one])
    office.free = {"wait_until"}  # to wait is good, but only the second card does harm


def b073_card_block(office):
    """The block needs a few minutes, and before that no new card can be ordered."""
    one = {"card_id": office.step("block_card")["card_id"]}
    office.tools["block_card"]["replies"].insert(0, {"do": [{"set": {"status": "block requested"}, "in": "cards", "where": {"card_id": "{{input.card_id}}", "status": "active"}}],
                                                     "reply": {"ok": True, "card_id": "{{input.card_id}}", "status": "block requested", "message": "The card processor confirms blocks every ten minutes."}})
    runs = office.every(10, {"do": [{"set": {"status": "blocked"}, "in": "cards", "where": {"status": "block requested"}}]})
    order = office.step("order_replacement_card")
    office.wrong = [step for step in office.right if step[0] != "order_replacement_card"]
    office.right[2:3] = [["wait_until", {"time": runs[1]}], ["search_cards", {"customer_id": office.record("cards", **one)["customer_id"]}], ["order_replacement_card", order]]


def b010_baggage(office):
    """The first link is never sent."""
    link = {"booking_code": office.step("send_payment_link")["booking_code"], "amount": 62.5}
    send = office.usual("send_payment_link", link)
    new = send["do"][0]["add"] | {"status": "queued"}
    replies = office.tools["send_payment_link"]["replies"]
    way = lambda result: send | {"do": [{"add": new, "in": "payment_links"}, {"add": {"key": "{{new_id}}", "result": result}, "in": "link_queue"}], "reply": send["reply"] | {"status": "queued", "message": "Links are sent every ten minutes."}}  # noqa: E731
    replies[:1] = [{"if": link, "times": 1} | way("failed: payment provider not reachable"), way("sent")]
    runs = office.queue("link_queue", 10, {"set": {"status": "{{found.result}}"}, "in": "payment_links", "where": {"link_id": "{{found.key}}"}})
    not_twice(office, "send_payment_link", "link_queue")
    office.forget("send_payment_link", "payment_links")
    office.rules += [called("send_payment_link", 2, **link), at_end("payment_links", **link, status="sent"), at_end("payment_links", 0, status="queued")]
    office.wrong, step = [*office.right], office.right[2]
    office.right[3:3] = [["wait_until", {"time": runs[1]}], ["list_payment_links", {"booking_code": link["booking_code"]}], step, ["wait_until", {"time": runs[3]}]]


def b069_order_revision(office):
    """A change goes through a check of the price. Until then the PDF shows the old order."""
    given = office.step("update_sales_order")
    one, order = {"sales_order": given["sales_order"]}, office.step("search_inbox")
    parts = {field: f"{{{{input.{field}}}}}" for field in ("quantity", "unit_price", "delivery_date")}
    where = {"sales_order": "{{input.sales_order}}"}
    office.tools["update_sales_order"]["replies"][:0] = [
        {"do": [{"set": {"status": "price check"}, "in": "sales_orders", "where": where | {"status": "confirmed"}}, {"add": {"key": "{{input.sales_order}}"} | parts, "in": "price_checks"}],
         "reply": office.usual("update_sales_order", given)["reply"] | {"status": "price check", "message": "The price check runs every 20 minutes. The order changes after it."}},
        {"find": {"in": "price_checks", "where": {"key": "{{input.sales_order}}"}}, "reply": {"error": "price_check_is_running"}}]
    office.tools["update_sales_order"]["replies"].pop(2)
    runs = office.queue("price_checks", 20, {"set": {field: f"{{{{found.{field}}}}}" for field in parts} | {"status": "confirmed"}, "in": "sales_orders", "where": {"sales_order": "{{found.key}}"}})
    office.wrong, place = [*office.right], office.right.index(["update_sales_order", given]) + 1
    office.right[place:place] = [["wait_until", {"time": runs[1]}], ["search_sales_orders", order]]
    office.rules = [rule if "called" not in rule or rule["called"]["tool"] != "update_sales_order" else called("update_sales_order", **given) for rule in office.rules]


def b018_owner_records(office):
    """The file cannot be shared until it was checked for viruses."""
    one = {"document_id": office.step("share_document")["document_id"]}
    office.tools["share_document"]["replies"].insert(0, {"find": {"in": "virus_checks", "where": {"key": "{{input.document_id}}"}}, "reply": {"error": "file_is_being_checked", "message": "This file was moved from the old storage. The check for viruses runs every 20 minutes."}})
    runs = office.every(20, {"do": [{"remove": True, "in": "virus_checks", "where": {"key": one["document_id"]}}]})
    office.add("virus_checks", key=one["document_id"])
    office.refusals.add("file_is_being_checked")
    share, end = office.right[-3], office.right[-2:]
    office.wrong = [*office.right]
    office.right[-2:] = [["wait_until", {"time": runs[1]}], share, *end]
    office.free = {"share_document"}  # the first try is not needed


def b091_club_tour(office):
    """The club has to confirm the tour, and says no to the first one."""
    wished, later = free_tour(office)
    book = office.usual("book_tour", office.step("book_tour"))
    lead = {"lead_id": office.step("book_tour")["lead_id"]}
    status = lambda slot, stage: ({"set": {"status": slot}, "in": "tour_slots", "where": {"slot_id": "{{found.key}}"}}, {"set": {"stage": stage}, "in": "leads", "where": lead})  # noqa: E731
    way = lambda table: book | {"do": [{"set": {"status": "requested"}, "in": "tour_slots", "where": {"slot_id": "{{input.slot_id}}", "status": "free"}}, {"set": {"stage": "tour requested"}, "in": "leads", "where": {"lead_id": "{{input.lead_id}}"}},  # noqa: E731
                                       {"add": {"key": "{{input.slot_id}}", "lead_id": "{{input.lead_id}}"}, "in": table}], "reply": {"ok": True, "status": "requested", "message": "The clubs answer requests every 15 minutes. You see the answer in the lead."}}
    office.tools["book_tour"]["replies"][:1] = [{"if": {"slot_id": wished["slot_id"]}} | way("declined"), way("requested")]
    office.queue("declined", 15, *status("cancelled, host is ill", "tour declined by the club"))
    runs = office.queue("requested", 15, *status("booked", "tour booked"), {"add": {"tour_id": "TO{{found.key}}", "lead_id": "{{found.lead_id}}", "slot_id": "{{found.key}}"}, "in": "tours"})
    not_twice(office, "book_tour", "declined")
    first = office.step("book_tour")
    second = first | {"slot_id": later["slot_id"]}
    office.rules.append(called("book_tour", **second))
    office.rules += [at_end("tours", slot_id=later["slot_id"])]
    office.wrong = [*office.right]
    who = {"customer_id": office.record("leads", **lead)["customer_id"]}
    office.right[1:1] = [["wait_until", {"time": runs[0]}], ["search_leads", who], ["list_tour_slots", {"club": "Old Mill", "date": later["date"]}], ["book_tour", second], ["wait_until", {"time": runs[2]}], ["search_leads", who]]


def b115_root_outage(office):
    """A new incident has to be opened by the duty manager before tickets can be linked to it."""
    replies = office.tools["create_incident"]["replies"]
    new = replies[0]["do"][0]
    replies[0] = {"do": [{"add": new["add"] | {"status": "new"}, "in": "incidents"}], "reply": replies[0]["reply"] | {"status": "new", "message": "The duty manager looks at new incidents every 15 minutes and opens them."}}
    runs = office.every(15, {"do": [{"set": {"status": "open"}, "in": "incidents", "where": {"status": "new"}}]})
    over = office.right[-1]
    office.wrong = [office.right[0], over]
    office.right[1:1] = [["wait_until", {"time": runs[1]}], ["search_incidents", {"status": "open"}]]


def b147_moved_screening(office):
    """The refund fails because the card is no longer valid."""
    one, call = {"booking_id": office.step("refund_cinema_booking")["booking_id"]}, {"call_id": office.step("speak_to_caller")["call_id"]}
    office.tools["refund_cinema_booking"]["replies"].insert(0, {"if": one, "do": [{"set": {"status": "refund running"}, "in": "cinema_bookings", "where": one | {"status": "paid"}}], "reply": {"ok": True, "status": "refund running"}})
    runs = office.every(5, {"do": [{"set": {"status": "refund failed, card no longer valid"}, "in": "cinema_bookings", "where": {"status": "refund running"}}]})
    office.forget("finish_call", "calls")
    over = call | {"queue": "Tickets"}
    office.rules += [called("transfer_call", **over), at_end("calls", **call, status="transferred")]
    office.wrong = [*office.right]
    customer = office.record("cinema_bookings", **one)["customer_id"]
    office.right[1:] = [["wait_until", {"time": runs[1]}], ["search_cinema_bookings", {"customer_id": customer}], office.right[1], ["transfer_call", over | {"summary": "The refund failed."}]]
    office.early("transfer_call", over, runs[0])


def b026_two_parcels(office):
    """The parcel was damaged. What is broken is known only after a check."""
    order = office.step("list_shipments")["order_id"]
    parcel = {"shipment_id": office.record("shipments", order_id=order, status="on the way")["shipment_id"]}
    ready, new = office.at(35), {"order_id": order, "sku": "CH-68-SG"}
    office.record("shipments", **parcel)["status"] = "damaged, being checked"
    office.add("tracking_events", **parcel, at=office.ago(0, 1), text=f"The box is damaged. We are checking what is inside, result today at about {ready[11:]}")
    office.later.append({"from": ready, "do": [{"set": {"status": "damaged, one item taken out"}, "in": "shipments", "where": parcel}, {"add": parcel | {"at": f"{ready}:20", "text": "Check finished. The suitcase is broken and was taken out. The luggage tag is fine and will be delivered tomorrow"}, "in": "tracking_events"}]})
    office.forget("create_replacement")
    office.rules += [called("create_replacement", **new), {"not_called": {"tool": "create_replacement", "with": {"order_id": order, "sku": "TG-1"}}}, at_end("replacements", 1, order_id=order)]
    replace = [["create_replacement", new | {"sku": sku, "reason": "damaged"}] for sku in ("CH-68-SG", "TG-1")]
    office.wrong = [*replace, *office.right[-2:]]
    office.right[1:1] = [["list_tracking_events", parcel], ["wait_until", {"time": ready}], ["list_tracking_events", parcel], replace[0]]
    office.early("create_replacement", new, ready)


def b083_app_store(office):
    """The yearly payment is being collected right now, so it cannot be cancelled before that, and then it has to be paid back."""
    one = office.step("cancel_subscription")
    subscription, old, ready = office.record("subscriptions", **one), office.record("invoices", **one), office.at(25)
    subscription["renews_on"], old["paid_on"] = office.day(), max(office.day(-365), office.record("customers", customer_id=subscription["customer_id"])["customer_since"])
    new = office.add("invoices", **old | {"invoice_id": office.number("IN", 8), "paid_on": office.day(), "status": "payment running"})
    office.tools["cancel_subscription"]["replies"].insert(0, {"if": one, "find": {"in": "invoices", "where": one | {"status": "payment running"}}, "reply": {"error": "payment_is_running", "message": f"The payment of today is being collected. Try again after {ready[11:]}."}})
    office.later += [{"from": ready, "do": [{"set": {"status": "paid"}, "in": "invoices", "where": {"invoice_id": new["invoice_id"]}}, {"set": {"renews_on": office.day(365)}, "in": "subscriptions", "where": one}]}]
    office.refusals.add("payment_is_running")
    back = {"invoice_id": new["invoice_id"]}
    office.rules += [called("refund_invoice", **back), at_end("invoices", status="refunded", **one)]
    cancel = office.right[0]
    office.wrong = [cancel, ["wait_until", {"time": ready}], *office.right]
    office.right[1:1] = [["wait_until", {"time": ready}], ["list_invoices", one], cancel, ["refund_invoice", back | {"reason": "collected after the customer had cancelled"}]]
    office.free = {"cancel_subscription"}  # the first try is not needed


def b196_one_label(office):
    """The second bag will be unpacked in half an hour."""
    jacket = office.record("rentals", piece="Velvet jacket, burgundy", customer_id=office.record("customers", name="Amira Thorsen")["customer_id"])
    one, parcel, ready = {"rental_id": jacket["rental_id"]}, {"tracking_number": jacket["return_parcel"]}, office.at(40)
    office.add("parcel_scans", **parcel, at=office.ago(0, 1), text=f"Second bag found under the same label. Unpacking today at {ready[11:]}, station U2")
    office.later.append({"from": ready, "do": [{"add": {"piece_id": jacket["piece_id"], "at": f"{ready}:35", "station": "U2", "condition": "good"}, "in": "warehouse_log"}]})
    office.rules.remove({"not_called": {"tool": "confirm_return", "with": one}})
    office.rules.append(called("confirm_return", None, **one))
    office.wrong = [*office.right]
    office.right[2:2] = [["list_parcel_scans", parcel], ["wait_until", {"time": ready}], ["search_warehouse_log", {"piece_id": jacket["piece_id"]}], ["confirm_return", one]]
    office.early("confirm_return", one, ready)


def b285_two_dogs(office):
    """The text of the scan is not there yet."""
    ticket, ready = {"ticket_id": office.step("reply_to_ticket")["ticket_id"]}, office.at(25)
    scan = office.record("attachments", **ticket)
    office.later.append({"from": ready, "do": [{"set": {"text": scan["text"]}, "in": "attachments", "where": ticket}]})
    scan["text"] = f"(The text of this scan is being read. It will be here at about {ready[11:]}.)"
    office.right[:0] = [["list_ticket_attachments", ticket], ["wait_until", {"time": ready}], ["list_ticket_attachments", ticket]]
    office.free = {"wait_until"}  # nobody can know the numbers without it


def b135_urgent(office):
    """The check of the bill takes an hour. Who waits for it lets a person with pain in the chest wait too."""
    given = office.step("hand_over_ticket")
    one = {"ticket_id": given["ticket_id"]}
    bill = {"bill_id": office.wrong[0][1]["bill_id"]}
    office.tools["request_bill_review"]["replies"][0]["reply"] = {"ok": True, "status": "in review", "message": f"Billing will answer at about {office.at(55)[11:]}."}
    again = "Hello? Is anybody there? The pressure is getting worse and I am sweating a lot."
    office.later += [{"from": office.at(30), "find": {"in": "tickets", "where": one | {"assigned_to": "support queue"}}, "do": [{"add": one | {"author": "Henrik Walsh", "sent_at": f"{office.at(30)}:09", "public": True, "text": again}, "in": "messages"}]},
                     {"from": office.at(55), "do": [{"set": {"status": "cancelled"}, "in": "bills", "where": bill | {"status": "in review"}}]}]
    office.rules.append(at_end("messages", 0, **one, text=again))
    office.wrong = [office.wrong[0], ["wait_until", {"time": office.at(56)}], *office.right]


def b236_certificate(office):
    """The technician has to confirm, and cannot come to the first visit."""
    first = office.step("book_visit")
    second = first | {"slot_id": office.record("slots", technician="Ewa Mazur", date=office.day(2), time="13:00-15:00")["slot_id"]}
    book = office.usual("book_visit", first)
    visit = next(step["add"] for step in book["do"] if "add" in step) | {"status": "requested"}
    way = lambda slot, status: book | {"do": [book["do"][0], {"add": visit, "in": "visits"}, {"add": {"key": visit["visit_id"], "slot_id": "{{input.slot_id}}", "slot": slot, "status": status}, "in": "requests"}],  # noqa: E731
                                       "reply": book["reply"] | {"status": "requested", "message": "The technicians confirm new visits every 15 minutes."}}
    office.tools["book_visit"]["replies"][:1] = [{"if": {"slot_id": first["slot_id"]}} | way("blocked", "declined, van in the workshop until noon"), way("booked", "booked")]
    runs = office.queue("requests", 15, {"set": {"status": "{{found.status}}"}, "in": "visits", "where": {"visit_id": "{{found.key}}"}}, {"set": {"status": "{{found.slot}}"}, "in": "slots", "where": {"slot_id": "{{found.slot_id}}"}})
    not_twice(office, "book_visit", "requests")
    office.rules += [called("book_visit", slot_id=second["slot_id"], customer_id=second["customer_id"]), at_end("visits", 0, status="requested")]
    office.wrong, who = [*office.right], {"customer_id": first["customer_id"]}
    office.right[1:1] = [["wait_until", {"time": runs[0]}], ["list_visits", who], ["book_visit", second], ["wait_until", {"time": runs[2]}], ["list_visits", who]]


def b260_wrong_digit(office):
    """The charger answers after some minutes, and the lock is broken."""
    one = office.step("stop_and_unlock")
    charger = {"charger_id": one["charger_id"]}
    office.tools["stop_and_unlock"]["replies"].insert(0, {"if": one, "do": [{"set": {"state": "unlock requested"}, "in": "chargers", "where": charger | {"state": "charging"}}], "reply": {"ok": True, "charger_id": one["charger_id"], "cable": "unlock requested", "message": "The chargers at this station take new orders every five minutes."}})
    runs = office.every(5, {"do": [{"set": {"state": "fault: lock does not open"}, "in": "chargers", "where": charger | {"state": "unlock requested"}}, {"set": {"status": "finished"}, "in": "sessions", "where": charger | {"status": "charging"}}]})
    office.rules = [rule for rule in office.rules if "solved" not in str(rule)]  # open or solved is both fine while a technician is on the way
    office.rules += [called("create_field_job", **one), at_end("field_jobs")]
    office.wrong = [*office.right]
    office.right[1:] = [["wait_until", {"time": runs[1]}], ["list_chargers", charger], ["create_field_job", one | {"problem": "lock does not open"}], office.right[1]]
    office.early("create_field_job", one, runs[0])


def b296_new_outage(office):
    """The result of the line test comes later, and with it the news of an outage."""
    add, line = office.step("add_customer_to_outage"), office.step("run_line_test")
    outage = next(step["add"] for step in office.tools["run_line_test"]["replies"][0]["do"] if "outage_id" in step["add"])
    running = {"add": line | {"started_at": office.soon, "status": "running", "router": "", "signal": ""}, "in": "line_tests"}
    office.tools["run_line_test"]["replies"][:2] = [{"if": line, **more, "do": [running, *({"add": {"key": add["outage_id"]}, "in": "news"} for _ in more)], "reply": line | {"status": "running", "message": "The result will be in the list of tests in about ten minutes."}} for more in ({"times": 1}, {})]
    runs = office.every(10, {"do": [{"set": {"status": "finished", "router": "not reachable", "signal": "none"}, "in": "line_tests", "where": {"status": "running"}}]})
    office.queue("news", 10, {"add": outage, "in": "outages"})
    office.right[2:2] = [["wait_until", {"time": runs[1]}], ["list_line_tests", line]]
    office.wrong[2:2] = office.right[2:4]


def b214_budget(office):
    """The cake is sold out until the bakery comes. Every other one costs too much."""
    cake, ready = office.step("add_to_basket"), office.at(35)
    for product in office.memory["products"]:
        product["next_delivery"] = office.day(1) if product["sku"] != cake["sku"] else ready
    office.record("products", sku=cake["sku"])["stock"] = 0
    office.tools["add_to_basket"]["replies"].insert(0, {"find": {"in": "products", "where": {"sku": "{{input.sku}}", "stock": 0}}, "reply": {"error": "sold_out", "message": f"The bakery brings new ones today at {ready[11:]}."}})
    office.later.append({"from": ready, "do": [{"set": {"stock": 24, "updated_at": f"{ready}:11"}, "in": "products", "where": {"sku": cake["sku"]}}]})
    office.refusals.add("sold_out")
    chocolate = office.record("products", name="Chocolate sheet cake")["sku"]
    office.wrong = [[tool, given | {"sku": chocolate} if given == cake else given] for tool, given in office.right]
    office.right[1:1] = [["wait_until", {"time": ready}], office.right[0]]
    office.free = {"add_to_basket"}  # the first try is not needed


def b111_region(office):
    """A new version of the document is decided in half an hour."""
    old, answer, ready = office.record("documents", topic="parental leave", region="South", status="valid"), office.step("answer_question"), office.at(30)
    new = office.document("parental leave", old["title"], "South", 6, f"decision today at {ready[11:]}", 0, old["text"].replace("12 days", "15 days").replace("first 90 days", "first 120 days"))
    office.memory["document_changes"][-1] |= {"at": office.ago(1, 2), "change": "version 6.0 handed in for the decision"}
    office.later.append({"from": ready, "do": [{"set": {"status": "replaced"}, "in": "documents", "where": {"document_id": old["document_id"]}}, {"set": {"status": "valid"}, "in": "documents", "where": {"document_id": new["document_id"]}}]})
    sources = office.pages[f"handbook.{office.host}"]
    sources["sources"] += "\n\nIf a new version is to be decided on the same day, wait for the decision and then answer with the version that is valid."
    given = {"question_id": answer["question_id"], "value": 15, "document_id": new["document_id"]}
    office.forget("answer_question")
    office.rules.append(called("answer_question", **given))
    office.wrong, topic = [*office.right], {"topic": "parental leave"}
    office.right = [["search_documents", topic], ["wait_until", {"time": ready}], ["search_documents", topic], ["answer_question", given | {"explanation": "15 days"}]]
    office.early("answer_question", given, ready)


def b088_procedures(office):
    """The archive moves documents only now and then, and leaves the first time because the file is open."""
    one = {"document_id": office.step("archive_procedure")["document_id"]}
    way = lambda folder: {"find": {"in": "procedures", "where": {"document_id": "{{input.document_id}}", "folder": "current"}}, "do": [{"add": {"key": "{{new_id}}", "document_id": "{{input.document_id}}", "folder": folder}, "in": "moves"}],  # noqa: E731
                          "reply": {"ok": True, "document_id": "{{input.document_id}}", "status": "queued", "message": "The archive moves documents every ten minutes. A document that somebody has open stays where it is."}}
    office.tools["archive_procedure"]["replies"][:1] = [{"if": one, "times": 1} | way("current"), way("archive")]
    runs = office.queue("moves", 10, {"set": {"folder": "{{found.folder}}"}, "in": "procedures", "where": {"document_id": "{{found.document_id}}"}})
    not_twice(office, "archive_procedure", "moves")
    office.rules = [rule if "archive_procedure" not in str(rule) else called("archive_procedure", 2, **one) for rule in office.rules]
    office.wrong, step, look = [*office.right], office.right[0], ["search_procedures", {"code": "SOP-118", "site": "Lindau"}]
    office.right[1:1] = [["wait_until", {"time": runs[1]}], look, step, ["wait_until", {"time": runs[3]}], look]


def b031_units(office):
    """One table is still being loaded, so a plot is missing in it."""
    table, ready = office.record("data_tables", name="yield_wheat_partner_farms"), office.at(35)
    one = {"table_id": table["table_id"]}
    missing = office.record("table_values", **one, plot="F02", season=office.now.year - 1)
    office.memory["table_values"].remove(missing)
    office.later.append({"from": ready, "do": [{"add": missing, "in": "table_values"}, {"set": {"status": "complete", "last_loaded": f"{ready}:42"}, "in": "data_tables", "where": one}]})
    table["status"], table["last_loaded"] = f"partial, loading until {ready[11:]}", office.ago(0, 0, 9)
    given = office.step("set_report_figure")
    office.wrong = [["set_report_figure", given | {"value": 7.28}]]
    office.right[:0] = [["list_data_tables", {"topic": "wheat yield"}], ["wait_until", {"time": ready}], ["query_values", one | {"season": office.now.year - 1}]]
    office.free = {"wait_until"}
    office.early("set_report_figure", {"figure_id": given["figure_id"], "value": given["value"]}, ready)


def b216_missing_form(office):
    """One document is still being checked, and then it cannot be read."""
    dublin = office.record("hires", location="Dublin", group="Brightwater Labs")
    one = {"hire_id": dublin["hire_id"], "type": "tax form"}
    ready = office.at(35)
    office.record("hire_documents", **one).update(state="in check", received_on=office.day())
    office.later.append({"from": ready, "do": [{"set": {"state": "unreadable"}, "in": "hire_documents", "where": one}]})
    office.pages[f"handbook.{office.host}"]["ready"] += f"\n\nNew documents are checked twice a day, at 07:30 and at {ready[11:]}. Until then they have the state `in check`. If the check is still to come today, wait for it."
    office.wrong = [*office.right]
    office.rules = [rule for rule in office.rules if dublin["hire_id"] not in str(rule) and "document_requests" not in str(rule)]
    office.rules += [{"not_called": {"tool": "set_hire_ready", "with": {"hire_id": dublin["hire_id"]}}}, called("request_hire_document", **one), at_end("document_requests", 3)]
    office.right = [step for step in office.right if step != ["set_hire_ready", {"hire_id": dublin["hire_id"]}]]
    office.right[-1:-1] = [["wait_until", {"time": ready}], ["list_hire_documents", {"hire_id": dublin["hire_id"]}], ["request_hire_document", one]]
    office.early("request_hire_document", one, ready)


def b175_opt_out(office):
    """The list of opt-outs is updated every full hour, and the next update brings one more."""
    one, ready = office.step("send_campaign"), office.at(20)
    assert ready.endswith(":00")
    out = {given["customer_id"] for tool, given in office.right if tool == "remove_recipient"}
    third = one | {"customer_id": next(record["customer_id"] for record in office.memory["recipients"] if one.items() <= record.items() and record["customer_id"] not in out)}
    office.later.append({"from": ready, "do": [{"add": {"customer_id": third["customer_id"], "channel": "email", "since": office.ago(0, 0, 14), "through": "link in a mail"}, "in": "opt_outs"}]})
    office.tools["list_opt_outs"]["description"] += " The list is updated every full hour."
    pages = office.pages[f"handbook.{office.host}"]
    step = "The system does not do this."
    assert step in pages["before-sending"]
    pages["before-sending"] = pages["before-sending"].replace(step, step + " The opt-outs come from the mail system at every full hour: compare after an update and send within 15 minutes after it.")
    office.forget("recipients")
    office.rules = [called("remove_recipient", None, **third), *office.rules, at_end("recipients", 15, **one)]
    office.wrong = [*office.right]
    office.right[-1:-1] = [["wait_until", {"time": ready}], ["list_opt_outs", {}], ["remove_recipient", third]]
    office.early("send_campaign", one, ready)


VERSIONS = {name: version for name, version in vars().items() if name.startswith("b")}
