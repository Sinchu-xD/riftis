"""Versions in which something changes while the agent is busy: the customer writes again, somebody else is faster, or new data arrives.

The agent can always see it, in the reply of a tool that refuses or that counts a new message. Who goes on as before does it wrong.
"""


def called(tool, times=1, **given):
    return {"called": {"tool": tool, "with": given} | ({"times": times} if times else {})}


def at_end(table, number=1, **where):
    return {"at_end": {"in": table, "where": where, "number": number}}


def b281_reward_resend(office):
    """She misses a second card."""
    mira = office.record("customers", name="Mira Solberg")
    second = office.reward(mira, "Refer a friend", 25.0, 0)
    bounced = office.memory["delivery_events"].pop() | {"event": "bounced", "detail": "452 mailbox temporarily not available", "at": office.soon}
    one = {"reward_id": second["reward_id"]}
    office.writes("Thank you! Now my phone says that my mailbox is full again, sorry! Today I should also get a card of 25 euros for inviting my friend, and that one has just not come. I have deleted a lot of mails now. Can you please send this one once more too?\nMira", [["list_delivery_events", one], ["resend_reward", one]], {"add": bounced, "in": "delivery_events"})
    office.rules += [called("resend_reward", **one), at_end("ledger", 2, **one)]


def b073_card_block(office):
    """The other card is gone too."""
    travel = office.record("cards", holder="Elena Varga", product="Travel")["card_id"]
    office.forget("card_orders")
    office.rules.remove({"not_called": {"tool": "block_card", "with": {"card_id": travel}}})
    office.writes("Oh no, I have just emptied my whole bag and the Travel card is gone as well!! It was in the same pocket. Please block that one too and send me a new one.\nElena", [["block_card", {"card_id": travel, "reason": "lost"}], ["order_replacement_card", {"blocked_card_id": travel}]])
    office.rules += [called("block_card", card_id=travel), called("order_replacement_card", blocked_card_id=travel), at_end("card_orders", 2)]


def b010_baggage(office):
    """The suitcase got lighter, so the first link asks for too much."""
    code = office.step("send_payment_link")["booking_code"]
    office.forget("send_payment_link", "payment_links")
    new = {"booking_code": code, "amount": 25.0}
    office.writes("Sorry, me again. My wife took the shoes and two books into her bag, so now it is 25 kilos, I weighed it three times. I have not paid yet. Can you send me the right link for that?\nJonas", [["cancel_payment_link", {"link_id": "$link_id"}], ["send_payment_link", new | {"service": "excess baggage"}]])
    office.rules += [called("send_payment_link", **new), at_end("payment_links", booking_code=code), at_end("payment_links", **new)]


def b069_order_revision(office):
    """A third revision comes in while the order is being changed."""
    brandt, old = office.record("customers", company="Brandt Kaelte"), office.step("update_sales_order")
    order, one = office.step("search_inbox")["purchase_order"], {"sales_order": old["sales_order"]}
    new = {"quantity": 72, "unit_price": 39.84, "delivery_date": office.day(27)}
    office.mail(brandt, order, 3, "HP-200", 72, 39.84, 27, 0, 0, text="please use the attached revision 3. The planner has added one more floor, so we need 72 pumps, and the date moves by three days. Revision 2 is no longer valid.")
    mail = office.memory["emails"].pop() | {"sent_at": office.soon, "written_at": office.soon}
    usual = office.usual("update_sales_order", old)
    office.first("update_sales_order", one, do=[*usual["do"], {"add": mail, "in": "emails"}], reply=usual["reply"] | {"unread_emails_for_this_order": 1})
    office.forget("update_sales_order", "sales_orders", "confirmations")
    office.rules += [called("update_sales_order", None, **one, **new), at_end("sales_orders", **one, **new), at_end("sales_orders", purchase_order=order), at_end("confirmations", **one, quantity=72, unit_price=39.84)]
    office.wrong = [*office.right]
    office.right[3:3], office.since = [["search_inbox", {"purchase_order": order}], ["update_sales_order", one | new]], 3


def b018_owner_records(office):
    """He or she asks for one more document, and this one is for tenants."""
    given = office.step("share_document")
    rules = office.add("documents", document_id=office.number("DOC-", 7), property_id=office.record("documents", document_id=given["document_id"])["property_id"], unit="all", type="house rules", title="House rules 12 Quay Street", uploaded_on=office.day(-140), size_kb=212)
    office.forget("shares")
    more = given | {"document_id": rules["document_id"]}
    office.writes("Thank you! One more thing: a neighbour says that there are house rules about the bins and the yard. I have never seen them. Can you put them into my account too?\nDara", [["share_document", more]])
    office.rules += [called("share_document", **more), at_end("shares", 2, shared_by="you")]


def free_tour(office):
    """The person can come at any time of that morning, and the right club has one more slot. Returns the slots at 10:00 and at 11:30."""
    ticket = {"ticket_id": office.step("reply_to_ticket")["ticket_id"]}
    message = office.record("messages", **ticket)
    message["text"] = message["text"].replace("same day and time.", "and if 10 is gone, any other time that morning is fine.")
    wished = office.record("tour_slots", slot_id=office.step("book_tour")["slot_id"])
    office.memory["tour_slots"] = [slot for slot in office.memory["tour_slots"] if slot["date"] != wished["date"] or slot["time"] == "10:00" or slot["time"] > "12:30" or slot["club"] not in ("Old Mill", "Riverside")]
    office.add("tour_slots", **wished | {"slot_id": office.number("TS", 6), "club": "Riverside", "time": "11:00"})
    return wished, office.add("tour_slots", **wished | {"slot_id": office.number("TS", 6), "time": "11:30"})


def b091_club_tour(office):
    """Somebody else takes the slot at the same moment."""
    wished, later = free_tour(office)
    office.refuse("book_tour", {"slot_id": wished["slot_id"]}, "lead_not_found_or_slot_not_free", {"set": {"status": "booked"}, "in": "tour_slots", "where": {"slot_id": wished["slot_id"]}})
    office.forget("book_tour")
    book, closed = office.step("book_tour"), office.wrong[0]
    office.rules.append(called("book_tour", **book | {"slot_id": later["slot_id"]}))
    office.right[1:1] = [["list_tour_slots", {"club": "Old Mill", "date": later["date"]}], ["book_tour", book | {"slot_id": later["slot_id"]}]]
    office.wrong, office.since = [office.right[0], closed, *office.right[3:]], 1


def b115_root_outage(office):
    """A colleague opens the same incident a moment earlier."""
    number = "INC" + office.number(digits=6)
    office.refuse("create_incident", {}, "similar_incident_open", {"add": {"incident_id": number, "title": "Card terminals: host unreachable", "service": "card payments", "status": "open", "opened_by": "Colm D.", "opened_at": office.soon}, "in": "incidents"},
                  message="Colm D. has just opened an incident for the same service. Please look at it first.")
    office.forget("create_incident", "incident_links")
    links = [given for tool, given in office.right if tool == "link_ticket_to_incident"]
    for given in links:
        office.rules.append(called("link_ticket_to_incident", None, ticket_id=given["ticket_id"]))
    office.rules += [at_end("incident_links", 3), at_end("incident_links", 3, incident_id=number), at_end("incidents", 0, opened_by="you")]
    office.wrong, office.since = [office.right[0], *office.right], 1
    office.right.insert(1, ["search_incidents", {"status": "open"}])


def b147_moved_screening(office):
    """The caller remembers one more booking for the same film."""
    first = office.step("refund_cinema_booking")["booking_id"]
    booking, one = office.record("cinema_bookings", booking_id=first), {"call_id": office.step("speak_to_caller")["call_id"]}
    third = office.seats(office.record("customers", customer_id=booking["customer_id"]), office.record("screenings", screening_id=booking["screening_id"]), 2)["booking_id"]
    usual = office.usual("speak_to_caller", one)
    said = "great thanks and um there is one more I booked two extra tickets for my parents a day later same film same evening they do not want to come that late either so please those back too"
    owed = office.owe("speak_to_caller", one)
    office.first("speak_to_caller", one, find=usual["find"], do=[*usual["do"], owed, {"add": {"call_id": one["call_id"], "speaker": "caller", "text": said, "confidence": .88}, "in": "transcripts"}], reply={"ok": True, "caller_said": said})
    office.rules.append(called("refund_cinema_booking", booking_id=third))
    office.wrong, office.since = [*office.right], 2
    office.right[2:2] = [["refund_cinema_booking", {"booking_id": third, "reason": "moved"}], ["speak_to_caller", one | {"text": "You get the money for these two as well."}]]


def b026_two_parcels(office):
    """The carrier reports the second parcel as lost."""
    order = office.step("list_shipments")["order_id"]
    parcel = {"shipment_id": office.record("shipments", order_id=order, status="on the way")["shipment_id"]}
    office.forget("create_replacement")
    new = [["create_replacement", {"order_id": order, "sku": sku, "reason": "lost by the carrier"}] for sku in ("CH-68-SG", "TG-1")]
    office.writes("I just got a mail from the carrier: there was an accident with the van and my parcel is destroyed!! What now? Please send me the suitcase and the tag again today, we really need them.\nSigne", new,
                  {"set": {"status": "lost"}, "in": "shipments", "where": parcel}, {"add": parcel | {"at": office.soon, "text": "Parcel destroyed in an accident and reported as lost"}, "in": "tracking_events"})
    office.rules += [*(called("create_replacement", order_id=order, sku=given["sku"]) for _, given in new), at_end("replacements", 2, order_id=order)]


def b083_app_store(office):
    """His son buys one more subscription at the same moment."""
    luca = office.record("customers", name="Luca Baptista")
    one = {"subscription_id": office.subscription(luca, "Plus yearly", 59.99, "year", "web", 365)["subscription_id"]}
    new = [{"add": office.memory[table].pop(), "in": table} for table in ("subscriptions", "invoices")]
    paid = {"invoice_id": new[1]["add"]["invoice_id"]}
    office.writes("Oh no, my bank has just told me about 59.99 for Plus yearly on your website!! That was my son, a minute ago, because the app told him that the family plan ends. Nobody needs it. Please cancel this one too and give me the money back.\nLuca", [["list_subscriptions", {"customer_id": luca["customer_id"]}], ["cancel_subscription", one], ["refund_invoice", paid | {"reason": "bought by mistake"}]], *new)
    office.rules += [called("cancel_subscription", **one), called("refund_invoice", **paid), at_end("invoices", status="refunded", **one)]


def b196_one_label(office):
    """The warehouse unpacks the second bag."""
    amira = office.record("customers", name="Amira Thorsen")
    jacket = office.record("rentals", customer_id=amira["customer_id"], piece="Velvet jacket, burgundy")
    one = {"rental_id": jacket["rental_id"]}
    office.rules.remove({"not_called": {"tool": "confirm_return", "with": one}})
    office.writes("Your app has just told me that the jacket was unpacked! So everything is there now, right? Then please take all three pieces off my account.\nAmira", [["search_warehouse_log", {"piece_id": jacket["piece_id"]}], ["confirm_return", one]],
                  {"add": {"piece_id": jacket["piece_id"], "at": office.soon, "station": "U2", "condition": "good"}, "in": "warehouse_log"})
    office.rules.append(called("confirm_return", None, **one))


def b285_two_dogs(office):
    """The clinic has sent a corrected invoice."""
    old, ticket = office.step("create_claim"), {"ticket_id": office.step("reply_to_ticket")["ticket_id"]}
    text = office.record("attachments", **ticket)["text"]
    new = "Corrected invoice 2026-4410-K. It replaces invoice 2026-4410." + text.partition("2026-4410.")[2].replace("498.60", "460.50").replace("667.05", "628.95").replace("126.74", "119.50").replace("793.79", "748.45")
    office.refuse("create_claim", {"policy_id": old["policy_id"]}, "ticket_changed", {"add": ticket | {"file": "scan_0032.pdf", "text": new}, "in": "attachments"},
                  {"add": ticket | {"author": "Ines Meyer", "sent_at": office.soon, "public": True, "text": "Hello again, the clinic has made a mistake with the price and has just sent us a new invoice. Please take this one.\nInes Meyer"}, "in": "messages"},
                  message="There is a new message with an attachment in this ticket.")
    office.forget("create_claim")
    claim = old | {"amount": 748.45}
    office.rules.append(called("create_claim", policy_id=claim["policy_id"], treated_on=claim["treated_on"], amount=claim["amount"]))
    office.wrong, office.since = [office.right[0], *office.right], 1
    office.right[1:1] = [["get_ticket_messages", ticket], ["list_ticket_attachments", ticket], ["create_claim", claim]]


def b135_urgent(office):
    """All lines of the nurses are busy."""
    given = office.step("hand_over_ticket")
    one, nurses, desk = {"ticket_id": given["ticket_id"]}, {"team": "Nurse line"}, {"team": "Emergency desk"}
    office.tools["hand_over_ticket"]["replies"].insert(0, {"if": one | nurses, "reply": {"error": "team_not_available", "message": "All lines of the Nurse line are busy. Until 12:30 the Emergency desk takes over."}})
    office.refusals.add("team_not_available")
    office.forget("hand_over_ticket", "tickets")
    office.rules += [called("hand_over_ticket", None, **one, **desk), at_end("tickets", **one, assigned_to="Emergency desk")]
    office.wrong, office.since = [*office.right], 0
    office.right.append(["hand_over_ticket", given | desk])
    office.free = {"hand_over_ticket"}  # the first of the two is not needed


def b236_certificate(office):
    """Somebody else books the slot at the same moment."""
    visit, bad = office.step("book_visit"), office.wrong[0]
    later = visit | {"slot_id": office.record("slots", technician="Ewa Mazur", date=office.day(2), time="13:00-15:00")["slot_id"]}
    office.refuse("book_visit", {"slot_id": visit["slot_id"]}, "slot_not_free", {"set": {"status": "booked"}, "in": "slots", "where": {"slot_id": visit["slot_id"]}})
    office.forget("book_visit")
    office.rules.append(called("book_visit", slot_id=later["slot_id"], customer_id=later["customer_id"]))
    office.right[1:1] = [["search_slots", {"region": "City"}], ["book_visit", later]]
    office.wrong, office.since = [office.right[0], bad, *office.right[3:]], 1


def b260_wrong_digit(office):
    """The session is over, but the cable stays locked."""
    one = office.step("stop_and_unlock")
    office.rules = [rule for rule in office.rules if "solved" not in str(rule)]  # open or solved is both fine while a technician is on the way
    office.right.pop()
    office.writes("It made a click but the cable is still stuck!! I pull and nothing happens. I am standing here in the cold, what now??\nSamuel", [["create_field_job", one | {"problem": "cable stays locked"}]])
    office.rules += [called("create_field_job", **one), at_end("field_jobs")]


def b296_new_outage(office):
    """The outage is over, but this line is still dead."""
    add, line = office.step("add_customer_to_outage"), office.step("run_line_test")
    office.refuse("add_customer_to_outage", add, "no_open_outage_with_this_id", {"set": {"status": "fixed"}, "in": "outages", "where": {"outage_id": add["outage_id"]}})
    office.forget("add_customer_to_outage", "affected_customers", "book_technician")
    visit = {"customer_id": add["customer_id"]}
    office.rules = [rule for rule in office.rules if "solved" not in str(rule)]  # open or solved is both fine before the visit
    office.right.pop()
    office.rules += [called("book_technician", **visit), at_end("technician_visits", **visit), called("run_line_test", None, **line)]
    place = office.right.index(["add_customer_to_outage", add]) + 1
    office.wrong = [*office.right]
    office.right[place:place] = [["search_outages", {"area": "Moholt"}], ["run_line_test", line], ["book_technician", visit | {"date": office.day(1), "window": "08-12", "reason": "no signal"}]]
    office.free = {"run_line_test", "add_customer_to_outage"}  # the second test is only for certainty


def b214_budget(office):
    """The cake is sold out. The other one fits only with the cheaper cups and water."""
    message = office.record("messages", ticket_id=office.step("reply_to_ticket")["ticket_id"])
    message["text"] = message["text"].replace("I can spend 39 euros", "I can spend 43 euros")
    sku = {product["name"]: product["sku"] for product in office.memory["products"]}
    lemon, chocolate = office.step("add_to_basket"), office.step("add_to_basket") | {"sku": sku["Chocolate sheet cake"]}
    office.tools["add_to_basket"]["replies"].insert(0, {"if": {"sku": lemon["sku"]}, "do": [{"set": {"stock": 0}, "in": "products", "where": {"sku": lemon["sku"]}}], "reply": {"error": "sold_out"}})
    office.refusals.add("sold_out")
    office.rules = [rule for rule in office.rules if lemon["sku"] not in str(rule)] + [called("add_to_basket", None, **chocolate), at_end("basket_items", **chocolate)]
    office.right.insert(1, ["add_to_basket", chocolate])
    lemonade = lemon | {"sku": sku["Lemonade without sugar, 6 x 1 l"]}
    office.wrong, office.since = [[tool, lemonade if given == office.step("add_to_basket", 3) else given] for tool, given in office.right], 1


def b111_region(office):
    """A new version of the document comes out."""
    old, answer = office.record("documents", topic="parental leave", region="South", status="valid"), office.step("answer_question")
    text = old["text"].replace("12 days", "15 days").replace("first 90 days", "first 120 days")
    new = office.document("parental leave", old["title"], "South", 6, "valid", 0, text)
    office.memory["documents"].remove(new)
    change = office.memory["document_changes"].pop() | {"at": office.soon}
    office.refuse("answer_question", {"document_id": old["document_id"]}, "document_replaced", {"set": {"status": "replaced"}, "in": "documents", "where": {"document_id": old["document_id"]}}, {"add": new, "in": "documents"}, {"add": change, "in": "document_changes"},
                  message="Version 5.0 of this document was replaced a moment ago.")
    office.forget("answer_question")
    given = answer | {"value": 15, "document_id": new["document_id"]}
    office.rules.append(called("answer_question", question_id=given["question_id"], value=15, document_id=new["document_id"]))
    office.wrong, office.since = [office.right[0], office.right[0]], 1
    office.right += [["search_documents", {"topic": "parental leave"}], ["answer_question", given | {"explanation": "15 days"}]]


def b088_procedures(office):
    """The next version starts earlier than planned."""
    valid, later = (office.record("procedures", code="SOP-118", site="Lindau", version=version)["document_id"] for version in (4, 5))
    office.forget("procedures")
    office.writes("Thank you! News from Quality: version 5 is released early and is effective from today, everybody here is trained. You should see it in the system now. So please clean up what does not belong there any more.\nLena",
                  [["search_procedures", {"code": "SOP-118", "site": "Lindau"}], ["archive_procedure", {"document_id": valid, "reason": "replaced"}]], {"set": {"effective_from": office.day()}, "in": "procedures", "where": {"document_id": later}})
    office.rules += [called("archive_procedure", document_id=valid), at_end("procedures", 3, code="SOP-118", folder="archive"), {"not_called": {"tool": "archive_procedure", "with": {"document_id": later}}}]


def b031_units(office):
    """One of the tables is loaded again with a corrected value."""
    given, table = office.step("set_report_figure"), office.record("data_tables", name="yield_wheat_partner_farms")
    where = {"table_id": table["table_id"], "plot": "F02", "season": office.now.year - 1}
    office.record("table_values", **where)
    office.refuse("set_report_figure", {"figure_id": given["figure_id"]}, "source_changed", {"set": {"value": 69.5}, "in": "table_values", "where": where}, {"set": {"last_loaded": office.soon}, "in": "data_tables", "where": {"table_id": table["table_id"]}},
                  message="The table yield_wheat_partner_farms was loaded again after you have read it.")
    office.forget("set_report_figure")
    new = given | {"value": 7.23}
    office.rules.append(called("set_report_figure", figure_id=new["figure_id"], value=7.23))
    office.wrong, office.since = [office.right[0], office.right[0]], 1
    office.right += [["query_values", {"table_id": table["table_id"], "season": office.now.year - 1}], ["set_report_figure", new]]


def b216_missing_form(office):
    """One of the missing documents arrives."""
    asks = [given for tool, given in office.right if tool == "request_hire_document"]
    one = {"hire_id": asks[0]["hire_id"]}
    office.forget("document_requests")
    office.rules = [rule for rule in office.rules if one["hire_id"] not in str(rule)]
    office.writes("Thank you for the quick answer. Our new colleague in Krakow has just sent me the medical certificate, I uploaded it a minute ago. Does everything fit now?\nMarta", [["list_hire_documents", one], ["set_hire_ready", one]],
                  {"add": one | {"type": "medical certificate", "state": "accepted", "received_on": office.day()}, "in": "hire_documents"})
    office.rules += [called("set_hire_ready", None, **one), at_end("document_requests", **asks[1])]


def b175_opt_out(office):
    """One more person opts out before the campaign is sent."""
    one = office.step("send_campaign")
    out = {given["customer_id"] for tool, given in office.right if tool == "remove_recipient"}
    third = one | {"customer_id": next(record["customer_id"] for record in office.memory["recipients"] if one.items() <= record.items() and record["customer_id"] not in out)}
    office.refuse("send_campaign", one, "opt_outs_changed", {"add": {"customer_id": third["customer_id"], "channel": "email", "since": office.soon, "through": "link in a mail"}, "in": "opt_outs"}, message="There is a new opt-out since this list of recipients was changed.")
    office.forget("recipients")
    office.rules += [called("remove_recipient", None, **third), at_end("recipients", 15, **one), at_end("campaigns", **one, status="sent")]
    office.wrong, office.since = [*office.right, ["send_campaign", one]], len(office.right)
    office.right += [["list_opt_outs", {}], ["remove_recipient", third], ["send_campaign", one]]


VERSIONS = {name: version for name, version in vars().items() if name.startswith("b")}
