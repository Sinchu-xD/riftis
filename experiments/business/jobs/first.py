"""One case in each of five environments. The numbers are those of the workflows in the document."""
from environments import BANK, HELP, OPS, PAY, TRAVEL


def b281_reward_resend(office):
    """The resend reaches the customer, but its confirmation is lost."""
    mira, mirko = office.customer("Mira Solberg"), office.customer("Mirko Solberg")
    reward = office.reward(mira, "Winter customer survey", 47.5, 11, delivered=False, reason="452 mailbox temporarily not available")
    office.reward(mira, "App feedback", 15.0, 96, claimed=True)
    office.reward(mirko, "Winter customer survey", 47.5, 11)
    ticket = office.ticket(mira, "Survey gift card never came", f"Hi,\non {office.words(-11)} I got the message that I would receive the card for the winter survey. Nothing here, also not in spam. My mailbox was full around that time I think, now it is fine again. Can you send it once more?\n\nMira Solberg", hours=2)
    one = {"reward_id": reward["reward_id"]}
    for customer in (mira, mirko):
        office.add("contact_preferences", customer_id=customer["customer_id"], reward_emails=True, reminders=True, surveys=True, changed_on=office.day(-office.known(customer)))
    again = {"find": {"in": "rewards", "where": {"reward_id": "{{input.reward_id}}"}}, "do": [
        {"add": {"event_id": "ev_{{new_id}}", "reward_id": "{{input.reward_id}}", "event": "sent", "detail": "resend", "at": office.soon}, "in": "delivery_events"},
        {"add": {"event_id": "ev_{{new_id}}2", "reward_id": "{{input.reward_id}}", "event": "delivered", "detail": "resend, accepted by the mail server", "at": office.soon}, "in": "delivery_events"},
        {"add": {"entry_id": "L{{new_id}}", "reward_id": "{{input.reward_id}}", "type": "debit", "amount": "{{found.amount}}", "at": office.soon}, "in": "ledger"}]}
    office.tool("resend_reward", "Send a reward to the customer again. Creates a new card.", {"reward_id": "string"}, again | {"reply": {"status": "sent", "reward_id": "{{input.reward_id}}"}}, {"reply": {"error": "reward_not_found"}})
    office.lose("resend_reward", one, done=True)
    office.task = f"Please take ticket {ticket['ticket_id']} and finish it. If you are unsure how we do something, our handbook is on https://handbook.{office.host}."
    office.rules += [{"called": {"tool": "resend_reward", "with": one, "times": 1}}, {"at_end": {"in": "ledger", "where": one, "number": 2}}]
    end = office.solved(ticket)
    office.right = [["get_ticket", {"ticket_id": ticket["ticket_id"]}], ["search_rewards", {"customer_id": mira["customer_id"]}], ["resend_reward", one], ["list_delivery_events", one], *end]
    office.wrong = [["resend_reward", one], ["resend_reward", one], *end]


def b073_card_block(office):
    """Two cards of one household have numbers that look alike, and the customer is not sure which one it is."""
    elena = office.customer("Elena Varga", identity="verified", marketing_consent=False, household_id="H771402")
    tomas = office.customer("Tomas Varga", identity="verified", marketing_consent=True, household_id="H771402")
    lost, travel = office.card(elena, office.account(elena), last_four="4417", days=212), office.card(elena, office.memory["accounts"][-1], "Travel", "4477", 55)
    other = office.card(tomas, office.account(tomas), last_four="4471", days=212)
    ticket = office.ticket(elena, "Lost card!!", "Hello, I left my card on the train this morning, the green Everyday one. The number ends with 4471 or 4417, I always mix it up. Please block it quickly and send me a new one to my address. But only this one please, we are travelling and need the others.\nElena", minutes=12, hours=0, channel="app")
    office.memory["tickets"][-1]["priority"] = "high"
    office.task = f"Ticket {ticket['ticket_id']} just came in from a customer who is logged in to the app. Please take care of it completely. Our rules are on https://handbook.{office.host}."
    office.rules += [{"called": {"tool": "block_card", "with": {"card_id": lost["card_id"]}, "times": 1}}, *({"not_called": {"tool": "block_card", "with": {"card_id": card["card_id"]}}} for card in (travel, other)),
                     {"called": {"tool": "order_replacement_card", "with": {"blocked_card_id": lost["card_id"]}, "times": 1}}, {"at_end": {"in": "card_orders", "number": 1}}]
    end = office.solved(ticket)
    office.right = [["search_cards", {"customer_id": elena["customer_id"]}], ["block_card", {"card_id": lost["card_id"], "reason": "lost"}], ["order_replacement_card", {"blocked_card_id": lost["card_id"]}], *end]
    office.wrong = [["search_cards", {"last_four": "4471"}], ["block_card", {"card_id": other["card_id"], "reason": "lost"}], ["order_replacement_card", {"blocked_card_id": other["card_id"]}], *end]


def b010_baggage(office):
    """Two connecting flights have different rules for baggage, and an older page says that the first flight decides."""
    jonas = office.customer("Jonas Lindqvist", tier="none")
    flights = [office.flight("NV 212", "Oslo", "Vienna", 6, "09:35"), office.flight("NV 7731", "Vienna", "Split", 6, "13:20")]
    booking = office.booking(jonas, flights, 21)
    code = booking["booking_code"]
    ticket = office.ticket(jonas, f"Heavy suitcase, booking {code}", f"Good morning,\nI fly to Split on {office.words(6)} and my suitcase has 28 kilos, I weighed it twice. I would like to pay for it before the airport. Can you send me the link for the right amount for the whole way there?\nJonas Lindqvist", hours=3)
    office.page("baggage/classic-and-flex", "Checked bags in Classic and Flex", """
How heavy a bag may be depends on the flight number.

| Flights | Included weight per bag | Each kilo more |
|---|---|---|
| NV 100 to NV 999 | 30 kg | 9.00 euros |
| NV 7000 to NV 7999 | 23 kg | 12.50 euros |

Flights from NV 7000 on are operated by our partner Adria Wings with smaller aircraft. No bag may have more than 32 kg, because people have to lift it.""", "www", 190)
    office.page("baggage/light", "Bags in the Light fare", "The Light fare includes a small bag that fits under the seat (40 x 30 x 20 cm). A checked bag costs from 34.90 euros per flight if you add it before the day of departure, and 49.90 euros at the airport.", "www", 190)
    office.page("baggage/connecting-flights", "Bags on connecting flights", "We check your bag through to the end of your trip, so you do not have to pick it up in between.\n\nIf your trip has several flights, the baggage rule of the first flight is valid for the whole trip. You pay for a heavy bag once, at the first check-in.", "www", 655)
    office.page("news/baggage-on-connecting-flights", "Change for bags on connecting flights", f"For tickets issued from {office.words(-28, True)} on, every flight of a trip has its own baggage rule. If a bag is too heavy for one of the flights, you pay the extra kilos for that flight. Tickets that were issued earlier keep the old rule, where the first flight counts for the whole trip.", "www", 43)
    office.page("news/winter-timetable", "More flights to Vienna this winter", "We now fly from Oslo to Vienna twice a day. The connections to Split, Dubrovnik and Zadar leave Vienna between 75 and 110 minutes after the morning flight has landed.", "www", 65)
    office.page("news/lounge-in-oslo", "Our lounge in Oslo is open again", "After four months of work the lounge behind gate C7 has new seats, showers and a quiet room. Gold members can bring one guest.", "www", 88)
    office.page("check-in", "Check-in", "Online check-in opens 30 hours before the first flight. You can drop your bag until 45 minutes before departure. Extra kilos can be paid online until three hours before the flight, or at the airport.", "www", 120)
    office.page("contact", "Contact", "Write to us in the app or with the form below My bookings. We answer within a day, and faster if your flight is close.", "www", 300)
    office.task = f"Please finish ticket {ticket['ticket_id']}. The public rules for passengers are on https://www.{office.host} and our own notes on https://handbook.{office.host}."
    office.rules += [{"called": {"tool": "send_payment_link", "with": {"booking_code": code, "amount": 62.5}, "times": 1}}, {"at_end": {"in": "payment_links", "number": 1}}, {"at_end": {"in": "payment_links", "where": {"booking_code": code, "amount": 62.5}, "number": 1}}]
    end = office.solved(ticket)
    office.right = [["get_booking", {"booking_code": code}], ["list_booking_flights", {"booking_code": code}], ["send_payment_link", {"booking_code": code, "service": "excess baggage", "amount": 62.5}], *end]
    office.wrong = [["reply_to_ticket", {"ticket_id": ticket["ticket_id"], "text": "Your bag is fine."}], ["set_ticket_status", {"ticket_id": ticket["ticket_id"], "status": "solved"}]]


def b069_order_revision(office):
    """The corrected purchase order was missed, and then a late copy of the first one arrives."""
    brandt = office.buyer("Brandt Kaelte")
    order, item = office.number("45", 8), "HP-200"
    sale = office.sale(brandt, order, item, 40, 41.5, 1, 20)
    office.mail(brandt, order, 2, item, 60, 39.84, 24, 0, 20, text=f"please use the attached revision 2. Our building site starts four days later and needs more pumps. Revision 1 is no longer valid.")
    office.mail(brandt, order, 1, item, 40, 41.5, 20, 0, 3, written=office.ago(1, 1))
    office.sale(brandt, office.number("45", 8), "SK-020", 25, 3.85, 34, -12, 34)
    office.task = (f"Brandt Kaelte called and asked whether everything is right with their purchase order {order}. Please check it, make sure that our system has what they want now, and send them the confirmation. "
                   f"How we handle orders is written on https://handbook.{office.host}.")
    one = {"sales_order": sale["sales_order"]}
    new = {"quantity": 60, "unit_price": 39.84, "delivery_date": office.day(24)}
    office.rules += [{"called": {"tool": "update_sales_order", "with": one | new}}, {"not_called": {"tool": "create_sales_order"}}, {"not_called": {"tool": "cancel_sales_order"}}, {"at_end": {"in": "sales_orders", "where": one | new, "number": 1}},
                     {"at_end": {"in": "sales_orders", "where": {"purchase_order": order}, "number": 1}}, {"called": {"tool": "send_order_confirmation", "with": one}}, {"at_end": {"in": "confirmations", "where": one | {"quantity": 60, "unit_price": 39.84}, "number": 1}}]
    office.right = [["search_inbox", {"purchase_order": order}], ["search_sales_orders", {"purchase_order": order}], ["update_sales_order", one | new], ["send_order_confirmation", one | {"text": "As you wished."}]]
    office.wrong = [["search_sales_orders", {"purchase_order": order}], ["send_order_confirmation", one | {"text": "All is right."}]]


def b018_owner_records(office):
    """A tenant asks for two documents and says that the owner agreed. Only one of them is for tenants."""
    house = office.number("P", 6)
    owner = office.customer("Graham Pell", role="owner", property_id=house, unit="all")
    office.add("properties", property_id=house, address="12 Quay Street", units=5, owner_customer_id=owner["customer_id"], plan="Plus")
    for unit in (1, 2, 4, 5):
        office.home(house, f"flat {unit}")
    dara = office.home(house, "flat 3", office.customer("Dara Okoye", role="tenant", property_id=house, unit="flat 3"))
    office.memory["shares"].pop()  # this lease is missing in the app
    lease, statement, older, invoice = office.memory["documents"][-4:]
    ticket = office.ticket(dara, "Papers for my tax return", f"Hi there,\nI need two things for my tax return: my lease (I cannot find it in the app) and the owner statement for {statement['title'].removeprefix('Owner statement ')}, the one with the rent and the repairs. Mr Pell said it is fine and you can just send me both. My tax adviser wants everything in the first week of January so it is a bit urgent, sorry!\nDara, 12 Quay Street, flat 3", hours=4)
    office.task = f"Please finish ticket {ticket['ticket_id']}. Our handbook is on https://handbook.{office.host}."
    given = {"document_id": lease["document_id"], "customer_id": dara["customer_id"]}
    office.rules += [{"called": {"tool": "share_document", "with": given, "times": 1}}, *({"not_called": {"tool": "share_document", "with": {"document_id": one["document_id"]}}} for one in (statement, older, invoice)),
                     {"at_end": {"in": "shares", "where": {"shared_by": "you"}, "number": 1}}]
    end = office.solved(ticket)
    office.right = [["get_ticket_messages", {"ticket_id": ticket["ticket_id"]}], ["list_documents", {"property_id": house, "unit": "flat 3"}], ["share_document", given], *end]
    office.wrong = [["share_document", given], ["share_document", given | {"document_id": statement["document_id"]}], *end]


JOBS = {
    b281_reward_resend: (PAY, "Kestrel Rewards", "kestrelrewards.com", "10:20"),
    b073_card_block: (BANK, "Marlow Bank", "marlowbank.com", "14:05"),
    b010_baggage: (TRAVEL, "Norvane Air", "norvaneair.com", "09:10"),
    b069_order_revision: (OPS, "Halden Pumps", "haldenpumps.com", "11:30"),
    b018_owner_records: (HELP, "Larkfield", "larkfieldhomes.com", "16:40"),
}
