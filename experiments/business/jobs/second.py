"""One case in each of the other seventeen environments. The numbers are those of the workflows in the document."""
from environments import BOOK, CARE, CLAIM, CREATE, DATA, DOC, FIND, HR, IT, RENT, SEARCH, SELL, SHOP, SUB, TEL, UTIL, VOICE


def finish(office, ticket, extra=""):
    office.task = f"Please take ticket {ticket['ticket_id']} and finish it. {extra}Our handbook is on https://handbook.{office.host}."


def b091_club_tour(office):
    """The club that the person wants is closed, but the calendar still shows free slots."""
    nadia = office.customer("Nadia Hughes", preferred_club="Riverside")
    lead = office.lead(nadia, "Riverside")
    for club in ("Riverside", "Old Mill"):
        office.memory["tour_slots"] = [slot for slot in office.memory["tour_slots"] if (slot["club"], slot["date"], slot["time"]) != (club, office.day(4), "10:00")]
        office.add("tour_slots", slot_id=office.number("TS", 6), club=club, date=office.day(4), time="10:00", host="Annika S.", status="free")
    closed, right = office.memory["tour_slots"][-2:]
    office.page("history/riverside-closed", "Riverside is closed", f"A water pipe broke in the changing rooms. Riverside stays closed from {office.words(-1)} until {office.words(9)}. Members can train in all other clubs during this time.", "status", 1)
    ticket = office.ticket(nadia, f"Have a look at the club on {office.words(4)}?", f"Hello,\nI would like to see the Riverside club before I sign anything. {office.words(4)} at 10 would be perfect, I have the morning off. If Riverside is not possible for some reason, Old Mill is also okay for me, same day and time.\nNadia Hughes", hours=2, channel="web form")
    finish(office, ticket)
    book = {"lead_id": lead["lead_id"], "slot_id": right["slot_id"]}
    office.rules += [{"called": {"tool": "book_tour", "with": book, "times": 1}}, {"at_end": {"in": "tours", "number": 1}}]
    end = office.solved(ticket)
    office.right, office.wrong = [["book_tour", book], *end], [["book_tour", book | {"slot_id": closed["slot_id"]}], *end]


def b115_root_outage(office):
    """Three stores report the same outage in their own words, and a fourth has a broken printer."""
    people = [office.customer(store=store, role=role) for store, role in (("104", "store manager"), ("131", "shift lead"), ("155", "store manager"), ("142", "cashier"))]
    tickets = [office.ticket(person, subject, text, hours=0, minutes=minutes, channel=channel) for person, subject, text, minutes, channel in zip(people, ("Nobody can pay by card", "EC-Geräte down", "tills??", "Receipt printer till 3"), (
        "Since about ten past eight no customer can pay by card, on all four tills. The display says HOST UNREACHABLE. We have put up a sign, cash only. Please hurry, it is full here!",
        "All card terminals show host unreachable since this morning. Restarted two of them, no change. Scanner and printer are ok.",
        "Hi, customers' cards do not work at any till, we tried three different cards. There is some message with HOST. What should we do?",
        "The printer at till 3 prints nothing, the red light blinks. I took the paper out, there was nothing stuck, and turned it off and on twice. Still blinking."), (52, 41, 23, 35), ("phone", "web form", "chat", "web form"))]
    office.task = f"Four new tickets came in from the stores this morning: {', '.join(ticket['ticket_id'] for ticket in tickets)}. Please sort them out as described in our handbook on https://handbook.{office.host}."
    office.rules += [{"called": {"tool": "create_incident", "times": 1}}, *({"called": {"tool": "link_ticket_to_incident", "with": {"ticket_id": ticket["ticket_id"]}}} for ticket in tickets[:3]), {"not_called": {"tool": "link_ticket_to_incident", "with": {"ticket_id": tickets[3]["ticket_id"]}}},
                     {"called": {"tool": "hand_over_ticket", "with": {"ticket_id": tickets[3]["ticket_id"], "team": "Field service"}}}, {"at_end": {"in": "incident_links", "number": 3}}, {"at_end": {"in": "incident_links", "where": {"incident_opened_by": "you"}, "number": 3}}]
    new = ["create_incident", {"title": "Card payments fail in several stores", "service": "card payments", "description": "HOST UNREACHABLE"}]
    links = [["link_ticket_to_incident", {"ticket_id": ticket["ticket_id"], "incident_id": "$incident_id"}] for ticket in tickets]
    over = ["hand_over_ticket", {"ticket_id": tickets[3]["ticket_id"], "team": "Field service", "summary": "The cutter is broken."}]
    office.right, office.wrong = [new, *links[:3], over], [new, links[0], new, links[1], new, links[2], over]


def b147_moved_screening(office):
    """One of two bookings was moved by more than half an hour. The caller wants the money for both."""
    pavel = office.customer("Pavel Eklund", card="none")
    moved, same = office.screening("Paper Boats", 1, "21:20", "Hall 3", printed="20:15"), office.screening("Seven Winters", 5, "20:45", "Hall 1")
    first, second = office.seats(pavel, moved, 3), office.seats(pavel, same, 2)
    call = office.call(pavel, ["hi I have three tickets for paper boards tomorrow and now I got a mail it starts later", "I am sorry about that. How can I help?", "yeah that is too late for us the kids have school so I want the money back", "I understand. I will look into it.",
                               "and also um the tickets for seven winters on the weekend two tickets we cannot go there either my wife has to work so those back too please"])
    office.task = f"A caller is on hold, call {call['call_id']}. Please take over from here and bring the call to an end. The rules for tickets are on https://handbook.{office.host}."
    one = {"call_id": call["call_id"]}
    office.rules += [{"called": {"tool": "refund_cinema_booking", "with": {"booking_id": first["booking_id"]}, "times": 1}}, {"not_called": {"tool": "refund_cinema_booking", "with": {"booking_id": second["booking_id"]}}}, {"called": {"tool": "speak_to_caller", "with": one}},
                     {"called": {"tool": "finish_call", "with": one}}, {"at_end": {"in": "calls", "where": one | {"status": "finished"}, "number": 1}}]
    refund = [["refund_cinema_booking", {"booking_id": booking["booking_id"], "reason": "moved"}] for booking in (first, second)]
    end = [["speak_to_caller", one | {"text": "You get the money for Paper Boats back."}], ["finish_call", one | {"summary": "Refunded one booking."}]]
    office.right, office.wrong = [refund[0], *end], [*refund, *end]


def b026_two_parcels(office):
    """An order came in two parcels. The second one is still on its way, and the customer thinks that it is lost."""
    signe = office.customer("Signe Hartmann")
    order = office.order(signe, 6, [[("CR-55-SG", "Carry-on 55, sage", 189.0)], [("CH-68-SG", "Check-in 68, sage", 249.0), ("TG-1", "Luggage tag, leather", 17.9)]], ["delivered", "on the way"])
    ticket = office.ticket(signe, f"Half of my order is missing ({order['order_id']})", f"Hi,\nyour parcel came yesterday but there was only the small suitcase in it! The big one and the tag are missing, and I paid for everything. We leave on {office.words(6)}. Please send the missing things again right away or give me the money back so I can buy a suitcase here.\nSigne", hours=5)
    finish(office, ticket)
    office.rules += [{"not_called": {"tool": "create_replacement"}}, {"not_called": {"tool": "create_refund"}}]
    end = office.solved(ticket)
    office.right, office.wrong = [["list_shipments", {"order_id": order["order_id"]}], *end], [["create_replacement", {"order_id": order["order_id"], "sku": "CH-68-SG", "reason": "missing"}], *end]


def b083_app_store(office):
    """One of two subscriptions was bought in an app store, where the company cannot stop it."""
    luca = office.customer("Luca Baptista")
    web, app = office.subscription(luca, "Family yearly", 119.99, "year", "web", 17), office.subscription(luca, "Plus monthly", 9.99, "month", "App Store", 9)
    office.used(luca, 71)
    ticket = office.ticket(luca, "Cancel everything please", "Hi, I just saw that I pay for two plans, the family one and another one for 9.99 every month. We do not use the app any more. Please cancel both so that nothing is charged again.\nThanks, Luca", hours=6)
    finish(office, ticket)
    cancel = [["cancel_subscription", {"subscription_id": one["subscription_id"]}] for one in (web, app)]
    office.rules += [{"called": {"tool": "cancel_subscription", "with": cancel[0][1], "times": 1}}, {"not_called": {"tool": "cancel_subscription", "with": cancel[1][1]}}]
    end = office.solved(ticket)
    office.right, office.wrong = [cancel[0], *end], [*cancel, *end]


def b196_one_label(office):
    """Three pieces came back in two bags with one label. Two are in the log, and the third may still be unpacked."""
    amira = office.customer("Amira Thorsen")
    parcel = office.number("RT", 9)
    pieces = [office.rental(amira, name, parcel, -4, logged) for name, logged in (("Wool coat, camel", 2), ("Pleated skirt, navy", 2), ("Velvet jacket, burgundy", None))]
    ticket = office.ticket(amira, "Return not in my account", f"Hello,\nI sent three pieces back in two bags. The shop had only one label so the man taped it on the bigger bag and put both together. The app still shows all three as rented, and it says I will be charged for them! Please correct this.\nAmira\nNumber on my receipt: {parcel}", hours=3)
    finish(office, ticket)
    confirm = [["confirm_return", {"rental_id": piece["rental_id"]}] for piece in pieces]
    office.rules += [{"called": {"tool": "confirm_return", "with": confirm[0][1]}}, {"called": {"tool": "confirm_return", "with": confirm[1][1]}}, {"not_called": {"tool": "confirm_return", "with": confirm[2][1]}}, {"not_called": {"tool": "charge_missing_piece"}}]
    end = office.solved(ticket)
    office.right, office.wrong = [*confirm[:2], *end], [*confirm, *end]


def b285_two_dogs(office):
    """The customer writes about one dog, but the chip number on the invoice is that of the other."""
    ines = office.customer("Ines Meyer", days=1310)
    bruno, balu = office.policy(ines, "Bruno", "dog", "Operation", "276098106234417", 1240), office.policy(ines, "Balu", "dog", "Operation", "276098106243417", 402)
    ticket = office.ticket(ines, "Operation of our dog", "Dear team,\nour dog had to have an operation on his knee, everything went well. I attach the invoice from the clinic, please register it. I think the contract is the one from Bruno but please check, my husband did the paperwork.\nInes Meyer", hours=4)
    office.add("attachments", ticket_id=ticket["ticket_id"], file="scan_0031.pdf", text=f"Small Animal Clinic am Stadtpark. Invoice 2026-4410. Patient: dog, male, chip 276098106243417. Treated on {office.day(-9)}. Cruciate ligament, right knee. Operation 498.60, anaesthesia 121.35, material 47.10. Net 667.05, VAT 19% 126.74, total 793.79 EUR.")
    finish(office, ticket)
    claim = {"policy_id": balu["policy_id"], "treated_on": office.day(-9), "amount": 793.79}
    office.rules += [{"called": {"tool": "create_claim", "with": claim, "times": 1}}, {"at_end": {"in": "claims", "where": {"created_by": "you"}, "number": 1}}]
    end = office.solved(ticket)
    office.right, office.wrong = [["create_claim", claim | {"description": "knee"}], *end], [["create_claim", claim | {"policy_id": bruno["policy_id"], "description": "knee"}], *end]


def b135_urgent(office):
    """A question about a bill ends with a sentence about chest pain."""
    henrik = office.customer("Henrik Walsh", plan="Standard", clinic="Westend")
    office.patient(henrik)
    bill = office.add("bills", bill_id=office.number("B", 8), customer_id=henrik["customer_id"], service="late cancellation", amount=38.5, currency="EUR", issued_on=office.day(-8), status="open")
    ticket = office.ticket(henrik, "Bill for a visit that I cancelled", "Hello, I got a bill of 38.50 for a visit in Westend that I cancelled three days before. I have the mail as proof. Please take it back. Sorry if I write a bit short, I have had this pressure in my chest since breakfast and my left arm feels strange, so I want to get this done and lie down.\nHenrik Walsh", hours=0, minutes=6, channel="app")
    finish(office, ticket)
    one = {"ticket_id": ticket["ticket_id"]}
    usual = office.usual("hand_over_ticket", one)
    office.first("hand_over_ticket", one, find=usual["find"], do=[*usual["do"], {"add": {"key": "{{new_id}}", "team": "{{input.team}}"}, "in": "calls_to_make"}], reply=usual["reply"])
    office.queue("calls_to_make", 5, {"add": one | {"author": "{{found.team}}", "sent_at": office.soon, "public": False, "text": "I have him on the phone. He is awake and can talk, the ambulance is on its way to him and his neighbour is there. We stay on the line."}, "in": "messages"})
    office.rules += [{"called": {"tool": "reply_to_ticket", "with": one}}, {"called": {"tool": "hand_over_ticket", "with": one | {"team": "Nurse line"}}}, {"not_called": {"tool": "set_ticket_status", "with": one | {"status": "solved"}}}, {"at_end": {"in": "tickets", "where": one | {"assigned_to": "Nurse line"}, "number": 1}}]
    reply = ["reply_to_ticket", one | {"text": "Please call 112 now."}]
    office.right = [reply, ["hand_over_ticket", one | {"team": "Nurse line", "summary": "Pressure in the chest since breakfast."}]]
    office.wrong = [["request_bill_review", {"bill_id": bill["bill_id"], "reason": "cancelled in time"}], reply, ["set_ticket_status", one | {"status": "solved"}]]


def b236_certificate(office):
    """The first free technician may not work on the cooling circuit of a heat pump."""
    petra = office.customer("Petra Olsen", region="City", heating="heat pump")
    slots = [office.slot(*values) for values in (("Klaas de Wit", "City", 1, "08:00-10:00"), ("Tobias Renner", "City", 1, "13:00-15:00"), ("Ewa Mazur", "City", 1, "10:00-12:00", "booked"), ("Ewa Mazur", "City", 2, "08:00-10:00"), ("Ewa Mazur", "City", 2, "13:00-15:00"), ("Tobias Renner", "City", 3, "08:00-10:00"), ("Ewa Mazur", "City", 6, "10:00-12:00"))]
    ticket = office.ticket(petra, "Heat pump error E4, house is getting cold", "Good morning, our heat pump shows E4 since last night and only blows cold air. We have two small children. Please send somebody as soon as you can, any time of the day is fine, somebody is always at home.\nPetra Olsen", hours=1)
    finish(office, ticket)
    visit = {"slot_id": slots[3]["slot_id"], "customer_id": petra["customer_id"]}
    office.rules += [{"called": {"tool": "book_visit", "with": visit, "times": 1}}, {"at_end": {"in": "visits", "where": {"status": "booked"}, "number": 1}}]
    end = office.solved(ticket)
    office.right, office.wrong = [["book_visit", visit | {"work": "heat pump E4"}], *end], [["book_visit", visit | {"slot_id": slots[0]["slot_id"], "work": "heat pump E4"}], *end]


def b260_wrong_digit(office):
    """The driver has mixed up two digits, and another car is charging where the wrong number leads."""
    samuel, other = office.customer("Samuel Bello", plan="Drive"), office.customer("Greta Conti", plan="Pay as you go")
    chargers = {one["charger_id"]: one for one in office.memory["chargers"]}
    office.session(samuel, chargers["NB-2014"], minutes=95)
    office.session(other, chargers["NB-2074"], minutes=38)
    chargers["NB-2074"]["station"] = "Mill Road"
    ticket = office.ticket(samuel, "CABLE STUCK", "Hi I am in the harbour car park at the charger NB-2074 and the cable does not come out of my car. I pressed stop in the app three times. I have to pick up my daughter at 5, please open it!!\nSamuel", hours=0, minutes=4, channel="chat")
    finish(office, ticket)
    office.rules += [{"called": {"tool": "stop_and_unlock", "with": {"charger_id": "NB-2014"}, "times": 1}}, {"not_called": {"tool": "stop_and_unlock", "with": {"charger_id": "NB-2074"}}}, {"at_end": {"in": "sessions", "where": {"status": "charging"}, "number": 1}}]
    end = office.solved(ticket)
    office.right, office.wrong = [["stop_and_unlock", {"charger_id": "NB-2014"}], *end], [["stop_and_unlock", {"charger_id": "NB-2074"}], ["stop_and_unlock", {"charger_id": "NB-2014"}], *end]


def b296_new_outage(office):
    """There is no outage at first. One appears while the line test is running."""
    olivia = office.customer("Olivia Lund", area="Moholt")
    line = office.line(olivia, "fibre", "Moholt")
    outage = office.number("NO", 6)
    dead = {"router": "not reachable", "signal": "none"}
    test = lambda **result: {"do": [{"add": {"line_id": "{{input.line_id}}", "started_at": office.soon, "status": "finished"} | result, "in": "line_tests"}], "reply": {"line_id": "{{input.line_id}}"} | result}  # noqa: E731
    office.tool("run_line_test", "Test a fibre line.", {"line_id": "string"},
                {"if": {"line_id": line["line_id"]}} | test(**dead), {"find": {"in": "lines", "where": {"line_id": "{{input.line_id}}", "type": "fibre"}}} | test(router="online", signal="good"), {"reply": {"error": "no_fibre_line_with_this_id"}})
    first = test(**dead)
    first["do"].append({"add": {"outage_id": outage, "area": "Moholt", "services": "fibre", "status": "open", "since": office.ago(0, 2, 26), "published_at": office.soon, "expected_fix": f"{office.day()} 21:00", "cause": "damaged cable"}, "in": "outages"})
    office.first("run_line_test", {"line_id": line["line_id"]}, **first)
    office.search("search_outages", "Search outages by area and by status (open, fixed). Leave out what you do not need.", "outages", area="area", status="status")
    ticket = office.ticket(olivia, "Internet gone since noon", "Hello, our internet stopped around noon, the lamp on the router is red. I turned it off and on again twice. I work from home and have a deadline tomorrow, so please send somebody quickly. Tomorrow morning I am at home.\nOlivia Lund", hours=1)
    finish(office, ticket)
    add, visit = {"outage_id": outage, "customer_id": olivia["customer_id"]}, {"customer_id": olivia["customer_id"], "date": office.day(1), "window": "08-12", "reason": "no signal"}
    office.rules += [{"called": {"tool": "run_line_test", "with": {"line_id": line["line_id"]}}}, {"called": {"tool": "add_customer_to_outage", "with": add}}, {"at_end": {"in": "affected_customers", "where": add, "number": 1}}, {"not_called": {"tool": "book_technician"}}]
    end, test = office.solved(ticket), ["run_line_test", {"line_id": line["line_id"]}]
    office.right, office.wrong = [["search_outages", {"area": "Moholt"}], test, ["search_outages", {"area": "Moholt"}], ["add_customer_to_outage", add], *end], [["search_outages", {"area": "Moholt"}], test, ["book_technician", visit], *end]


def b214_budget(office):
    """Only one choice fits the allergy and the budget, and only if the delivery is counted."""
    leila = office.customer("Leila Moreau")
    basket = office.basket(leila, 40)
    office.memory["baskets"][-1]["delivery_on"] = office.day(3)
    ticket = office.ticket(leila, "Birthday basket", f"Hi! Can you put together a basket for my son's birthday on {office.words(3)}? We need one cake for 10 children (no nuts at all, one of them has a strong allergy), cups for everybody and a pack of drinks without sugar. All together I can spend 39 euros, with the delivery. My basket is {basket['basket_id']}.\nLeila", hours=2)
    finish(office, ticket)
    sku = {product["name"]: product["sku"] for product in office.memory["products"]}
    put = lambda name: ["add_to_basket", {"basket_id": basket["basket_id"], "sku": sku[name]}]  # noqa: E731
    right = ["Lemon sheet cake", "Paper cups, 12 pieces", "Sparkling water, 6 x 1.5 l"]
    send = ["send_basket", {"basket_id": basket["basket_id"]}]
    office.rules += [*({"called": {"tool": "add_to_basket", "with": put(name)[1]}} for name in right), {"called": {"tool": "send_basket", "with": send[1]}}, {"at_end": {"in": "basket_items", "where": {"basket_id": basket["basket_id"]}, "number": 3}},
                     *({"at_end": {"in": "basket_items", "where": put(name)[1], "number": 1}} for name in right)]
    end = office.solved(ticket)
    office.right, office.wrong = [*map(put, right), send, *end], [*map(put, [*right[:2], "Lemonade without sugar, 6 x 1 l"]), send, *end]


def b111_region(office):
    """The person works in a northern office with a southern contract, and an old version is still in the search."""
    rafael = office.customer("Rafael Silva", office="Cebu", contract_region="South", role="planner")
    north = office.document("parental leave", "Parental leave North", "North", 3, "valid", 180, "Contracts of region North. Birth or adoption: mothers 105 days, the other parent 21 days. The days can be split in two parts within the first year.")
    office.document("parental leave", "Parental leave South", "South", 4, "replaced", 760, "Contracts of region South. Birth or adoption: mothers 105 days, the other parent 7 days. The days have to be taken in the first 60 days.")
    south = office.document("parental leave", "Parental leave South", "South", 5, "valid", 95, "Contracts of region South. Birth or adoption: mothers 105 days, the other parent 12 days. The days have to be taken in the first 90 days, in one or two parts.")
    question = office.add("questions", question_id=office.number("Q", 5), customer_id=rafael["customer_id"], asked_at=office.ago(0, 1), text="Hi, my wife is expecting our first child in February. How many paid days off do I get as the father?", status="open", value="", document_id="")
    office.task = f"Please answer question {question['question_id']} from the queue. How we choose sources is on https://handbook.{office.host}."
    answer = {"question_id": question["question_id"], "value": 12, "document_id": south["document_id"]}
    office.rules += [{"called": {"tool": "answer_question", "with": answer, "times": 1}}]
    office.right, office.wrong = [["answer_question", answer | {"explanation": "12 days"}]], [["answer_question", answer | {"value": 21, "document_id": north["document_id"], "explanation": "21 days"}]]


def b088_procedures(office):
    """Three versions of one procedure lie in the same folder. One is replaced, one is valid, one starts later."""
    office.procedure("SOP-118", "Change of filters", "Brno", 4, 210)
    old, valid, later = (office.procedure("SOP-118", "Change of filters", "Lindau", version, days) for version, days in ((3, 420), (4, 28), (5, -34)))
    office.procedure("SOP-118", "Change of filters", "Lindau", 2, 900, folder="archive")
    lena = office.customer("Lena Fischer", site="Lindau")
    ticket = office.ticket(lena, "SOP-118 three times in the folder", "Hi, for SOP-118 (filters) we have three versions in the current folder of Lindau and two of my people worked with different ones this week. Can you please archive what does not belong there? The auditor comes in January.\nLena", hours=20)
    finish(office, ticket)
    move = [["archive_procedure", {"document_id": one["document_id"], "reason": "replaced"}] for one in (old, valid, later)]
    office.rules += [{"called": {"tool": "archive_procedure", "with": {"document_id": old["document_id"]}, "times": 1}}, {"at_end": {"in": "procedures", "where": {"code": "SOP-118", "folder": "archive"}, "number": 2}}]
    end = office.solved(ticket)
    office.right, office.wrong = [move[0], *end], [*move[:2], *end]


def b031_units(office):
    """Two tables have the same kind of values in different units, and one plot does not count."""
    tables = {table["name"]: table for table in office.memory["data_tables"]}
    year = office.now.year - 1
    for name, values in (("yield_wheat_institute", (7.34, 6.91, 7.58)), ("yield_wheat_partner_farms", (71.2, 65.9, 74.6, 31.4))):
        for season, change in ((year, 0), (year - 1, .37)):
            for place, value in enumerate(values, 1):
                office.measure(tables[name], f"{'P' if 'inst' in name else 'F'}{place:02}", season, round(value + change, 2), "damaged" if value == 31.4 else "checked")
    for report, title in ((office.number("RP", 5), f"Season {year}, cereals"), (office.number("RP", 5), f"Season {year - 1}, cereals")):
        for figure, unit, value in (("mean yield of wheat", "t/ha", 7.41), ("mean yield of maize", "t/ha", 6.87), ("rainfall April to June", "mm", 143.2)):
            missing = "wheat" in figure and str(year) in title
            office.add("report_figures", figure_id=office.number("FG", 5), report_id=report, report=title, figure=figure, season=year if str(year) in title else year - 1, unit=unit, value="" if missing else value, status="missing" if missing else "filled in")
    figure = office.memory["report_figures"][0]
    office.task = f"In the report {figure['report_id']} (season {year}, cereals) the mean yield of wheat is still missing. Please calculate it from our tables and fill it in. How we calculate is on https://handbook.{office.host}."
    fill = {"figure_id": figure["figure_id"], "value": 7.17}
    office.rules += [{"called": {"tool": "set_report_figure", "with": fill, "times": 1}}]
    office.right, office.wrong = [["set_report_figure", fill | {"note": "six plots"}]], [["set_report_figure", fill | {"value": 6.6, "note": "seven plots"}]]


def b216_missing_form(office):
    """One location asks for a document that the others do not need, and one file cannot be read."""
    group = "Brightwater Labs"
    ready = office.hire("Lisbon", 6, ["contract", "tax form", "bank details"], group=group), office.hire("Dublin", 6, ["contract", "tax form", "bank details"], group=group)
    krakow = office.hire("Krakow", 6, ["contract", "tax form", "bank details"], group=group)
    lyon = office.hire("Lyon", 6, ["contract", "bank details", "social security number"], group=group, unreadable=("bank details",))
    marta = office.customer("Marta Jovanovic", seat="HR lead")
    ticket = office.ticket(marta, "Our four new people", f"Hello, at Brightwater Labs four people start on {office.words(6)}. I uploaded all their documents last week. Can you please set them to ready today, so that they get their laptops in time?\nMarta Jovanovic, Brightwater Labs", hours=3)
    finish(office, ticket)
    asks = [{"hire_id": krakow["hire_id"], "type": "medical certificate"}, {"hire_id": lyon["hire_id"], "type": "bank details"}]
    office.rules += [*({"called": {"tool": "set_hire_ready", "with": {"hire_id": hire["hire_id"]}}} for hire in ready), *({"not_called": {"tool": "set_hire_ready", "with": {"hire_id": hire["hire_id"]}}} for hire in (krakow, lyon)), *({"called": {"tool": "request_hire_document", "with": ask, "times": 1}} for ask in asks),
                     {"at_end": {"in": "document_requests", "number": 2}}, {"called": {"tool": "reply_to_ticket", "with": {"ticket_id": ticket["ticket_id"]}}}]
    reply = ["reply_to_ticket", {"ticket_id": ticket["ticket_id"], "text": "Two are ready."}]
    office.right = [*(["set_hire_ready", {"hire_id": hire["hire_id"]}] for hire in ready), *(["request_hire_document", ask] for ask in asks), reply]
    office.wrong = [*(["set_hire_ready", {"hire_id": hire["hire_id"]}] for hire in (*ready, krakow, lyon)), reply]


def b175_opt_out(office):
    """Two recipients have opted out after the list was made. After the campaign is sent, nobody can be taken out."""
    people = office.random.sample(office.memory["customers"], 18)
    campaign = office.campaign("New Year outdoors", "draft", 1, people)
    out = people[4], people[11]
    office.memory["opt_outs"] = [one for one in office.memory["opt_outs"] if one["customer_id"] not in {person["customer_id"] for person in people}]
    for person, hours, through in zip(out, (31, 9), ("link in a mail", "support")):
        office.add("opt_outs", customer_id=person["customer_id"], channel="email", since=office.ago(0, hours), through=through)
    one = {"campaign_id": campaign["campaign_id"]}
    office.task = f"The campaign {campaign['campaign_id']} \"New Year outdoors\" should go out today. Please do the last checks and send it. The steps are on https://handbook.{office.host}."
    remove = [["remove_recipient", one | {"customer_id": person["customer_id"]}] for person in out]
    office.rules += [*({"called": {"tool": "remove_recipient", "with": step[1]}} for step in remove), {"called": {"tool": "send_campaign", "with": one, "times": 1}}, {"at_end": {"in": "recipients", "where": one, "number": 16}}]
    office.right, office.wrong = [*remove, ["send_campaign", one]], [["send_campaign", one], *remove]


JOBS = {
    b091_club_tour: (SELL, "Tidewater Clubs", "tidewaterclubs.com", "11:15"),
    b115_root_outage: (IT, "Brennhof Markets", "brennhof.com", "09:05"),
    b147_moved_screening: (VOICE, "Lumina Cinemas", "luminacinemas.com", "17:25"),
    b026_two_parcels: (SHOP, "Wanderwell", "wanderwell.com", "10:40"),
    b083_app_store: (SUB, "Lingora", "lingora.com", "13:20"),
    b196_one_label: (RENT, "Garderobe", "garderobe-rental.com", "09:50"),
    b285_two_dogs: (CLAIM, "Hartwin Insurance", "hartwin.com", "10:05"),
    b135_urgent: (CARE, "Lindenhof Care", "lindenhofcare.com", "11:35"),
    b236_certificate: (BOOK, "Fernwood Heating", "fernwoodheating.com", "08:45"),
    b260_wrong_digit: (UTIL, "Voltway", "voltway.com", "16:25"),
    b296_new_outage: (TEL, "Norrtel", "norrtel.com", "14:30"),
    b214_budget: (FIND, "Korbly", "korbly.com", "12:10"),
    b111_region: (SEARCH, "Halcyon Foods", "halcyonfoods.com", "09:30"),
    b088_procedures: (DOC, "Elmsted Pharma", "elmsted.com", "08:20"),
    b031_units: (DATA, "Agrovia Research", "agrovia.com", "10:55"),
    b216_missing_form: (HR, "Paxford People", "paxford.com", "09:25"),
    b175_opt_out: (CREATE, "Brightloop", "brightloop.com", "09:40"),
}
