"""The systems of each kind of business, as listed in the table "Test environments" of the document."""
import datetime

from systems import AGENTS, Office


def PAY(office):
    """Ledger, payment and reward numbers, contact preferences, delivery receipts and a queue for what does not match."""
    campaigns = [("Winter customer survey", 47.5), ("Refer a friend", 25.0), ("Product research panel", 82.5), ("App feedback", 15.0), ("Partner training", 120.0)]
    office.everyday([
        ("Which shops accept the card?", "I got a gift card from you and the shop list does not open on my phone. Where can I use it?", "the list is open again. You can also see all shops on the back of the card, under Terms."),
        ("Code already used?", "the shop says that my code was already used but I never used it.", "the code was used in part on the day before. You still have the rest of the amount, the shop has to scan it again."),
        ("Change of e-mail address", "I changed my job and cannot read the old mailbox any more. Can the next reward go to my private address?", "we changed the address for all future rewards. Rewards that were already delivered stay where they are."),
        ("Tax form", "do I have to declare the reward somewhere? My accountant asks for a paper.", "you can download a yearly statement in your profile. We cannot give tax advice."),
        ("When is it paid out?", "the survey said within ten days, it is day twelve now.", "the client released the rewards yesterday, yours was delivered this morning."),
        ("Wrong amount", "I was promised 25 and got 15.", "the 15 is for the app feedback. The 25 for the referral follows when your friend has signed up."),
        ("Bank transfer instead", "can I have a transfer and no card?", "transfers are possible from the next campaign on. We cannot change a card that was already delivered.")])
    for customer in office.memory["customers"] * 2:
        office.reward(customer, *office.random.choice(campaigns), min(office.known(customer), office.random.randrange(2, 160)), claimed=office.random.random() < .7)
    for customer in office.memory["customers"]:
        office.add("contact_preferences", customer_id=customer["customer_id"], reward_emails=True, reminders=office.random.random() < .8, surveys=office.random.random() < .6, changed_on=office.day(-office.known(customer)))
    for reward in office.random.sample(office.memory["rewards"], 9):
        office.add("reconciliation_items", item_id=office.number("RC-", 6), reward_id=reward["reward_id"], difference=reward["amount"], reason=office.random.choice(("card without debit", "debit twice", "report of the delivery service is missing")), status=office.random.choice(("open", "closed", "closed")), created_at=office.ago(office.random.randrange(20)))
    office.search("get_contact_preferences", "Get what a customer wants to receive from us.", "contact_preferences", customer_id="customer_id")
    office.search("list_reconciliation_items", "List differences between cards, debits and delivery reports that Finance looks at, by status (open, closed).", "reconciliation_items", status="status")
    office.search("search_rewards", "Search rewards by the customer number.", "rewards", customer_id="customer_id")
    office.get("get_reward", "Get a reward by its number, such as RWD-84413022.", "rewards", "reward_id", "reward_id")
    office.search("list_delivery_events", "List what the delivery service has reported about a reward, oldest first.", "delivery_events", reward_id="reward_id")
    office.search("list_ledger_entries", "List the bookings of a reward in the ledger.", "ledger", reward_id="reward_id")
    office.page("rewards", "Rewards and gift cards", """
A reward is money. As soon as a gift card is delivered it can be spent, and we cannot take it back.

A reward goes through these states: `created`, `sent`, then `delivered` or `bounced`. The customer claims it by opening the card. What the delivery service reports is in the delivery events, usually after a few seconds.""")
    office.page("sending-again", "Sending a reward again", """
Send a reward again if the first delivery bounced or if the customer never got it, and if nobody has claimed it.

Each resend is a new card with its own cost for the client. One resend per reward is fine. For a second one, Finance has to agree first, because the client pays for it.

Check the address with the customer if the mail server said that the mailbox does not exist. If it only said that the mailbox is full or not available, you can send it again to the same address.""")
    office.page("ledger", "How to read the ledger", """
Every card that leaves us is one debit for the client. A refund to the client is a credit. If a reward has more debits than cards, tell Finance, and do not correct it yourself.""")
    office.page("campaigns", "Current campaigns", "| Campaign | Amount | Pays out |\n|---|---|---|\n" + "\n".join(f"| {name} | {amount:.2f} EUR | within {office.random.randrange(5, 15)} days |" for name, amount in campaigns))
    office.desk(("Finance", "Second resends, refunds to clients, the ledger", "09:00-17:00"), ("Client success", "Questions of clients about their campaigns", "09:00-18:00"))


def reward(office, customer, campaign, amount, days, claimed=False, delivered=True, reason=""):
    number = office.number("RWD-", 8)
    made = office.ago(days, office.random.randrange(9))
    sent = office.after(made)
    record = office.add("rewards", reward_id=number, customer_id=customer["customer_id"], campaign=campaign, type="gift card", amount=amount, currency="EUR", created_at=made, claimed=claimed and delivered)
    office.add("ledger", entry_id=office.number("L", 9), reward_id=number, type="debit", amount=amount, at=sent)
    office.add("delivery_events", event_id=office.number("ev_", 9), reward_id=number, event="sent", detail="first delivery", at=sent)
    office.add("delivery_events", event_id=office.number("ev_", 9), reward_id=number, event="delivered" if delivered else "bounced", detail=reason or "accepted by the mail server", at=office.after(sent))
    return record


Office.reward = reward


def BANK(office):
    """Accounts, identity and consent, pending transactions, statements, versions of the policies and a queue for approvals."""
    office.everyday([
        ("Card declined abroad", "my card was declined twice in a restaurant in Lisbon although there is enough money on the account.", "the terminal asked for a PIN and got none. Please insert the card next time instead of tapping it."),
        ("PIN forgotten", "I cannot remember the PIN of my new card, can you send it again?", "you can see the PIN in the app under Card, Show PIN."),
        ("Unknown payment", "there is a payment of 11.99 that I do not know.", "it is the monthly fee of a streaming service that you started last month. You can cancel it with them."),
        ("Statement for the tax office", "I need the interest of last year on one page.", "you find the yearly statement in the app under Documents."),
        ("Transfer has not arrived", "I sent rent on Monday and the landlord says nothing came.", "the transfer was entered after 16:00, so it was booked one working day later. It should be there today."),
        ("New address", "we moved last week, what do I have to do?", "please change it in the app under Profile. New cards go to the new address from then on."),
        ("Limit for the weekend", "can you raise my card limit, I am buying a sofa.", "you can raise it yourself in the app for 24 hours, up to 5,000 euros.")],
        identity=lambda: office.random.choice(("verified", "verified", "verified", "document expired")), marketing_consent=lambda: office.random.random() < .4, household_id=lambda: office.number("H", 6))
    for customer in list(office.memory["customers"]):
        account = office.account(customer)
        office.card(customer, account)
    for _ in range(7):
        office.add("approvals", approval_id=office.number("AP-", 6), customer_id=office.random.choice(office.memory["customers"])["customer_id"], type=office.random.choice(("limit increase", "fee refund", "address change by letter")), status=office.random.choice(("waiting", "approved")), created_at=office.ago(office.random.randrange(4), 2))
    office.search("list_accounts", "List the accounts of a customer.", "accounts", customer_id="customer_id")
    office.search("search_cards", "Search cards by customer number, by household or by the last four digits. Leave out what you do not need.", "cards", customer_id="customer_id", household_id="household_id", last_four="last_four")
    office.search("list_transactions", "List the transactions of an account in the last days.", "transactions", account_id="account_id")
    office.search("list_statements", "List the monthly statements of an account.", "statements", account_id="account_id")
    office.search("list_approvals", "List requests that need the approval of a second person, by customer.", "approvals", customer_id="customer_id")
    office.tool("block_card", "Block a card for good. This cannot be undone.", {"card_id": "string", "reason": "string"},
                {"do": [{"set": {"status": "blocked"}, "in": "cards", "where": {"card_id": "{{input.card_id}}", "status": "active"}}], "reply": {"ok": True, "card_id": "{{input.card_id}}", "status": "blocked"}}, {"reply": {"error": "no_active_card_with_this_id"}})
    office.tool("order_replacement_card", "Order a new card in place of a blocked one. It is sent to the address of the card holder.", {"blocked_card_id": "string"},
                {"find": {"in": "cards", "where": {"card_id": "{{input.blocked_card_id}}", "status": "blocked"}}, "do": [{"add": {"order_id": "{{new_id}}", "blocked_card_id": "{{input.blocked_card_id}}", "customer_id": "{{found.customer_id}}", "product": "{{found.product}}", "status": "in production"}, "in": "card_orders"}],
                 "reply": {"ok": True, "order_id": "{{new_id}}", "arrives": f"by {office.day(8)}"}}, {"reply": {"error": "card_is_not_blocked"}})
    office.search("list_card_orders", "List cards that were ordered for a customer.", "card_orders", customer_id="customer_id")
    office.page("lost-and-stolen-cards", "Lost and stolen cards", """
Block the card first, then talk about the rest. A block is final: a card that is found again cannot be used any more.

Only the holder can have a card blocked, and the message must come from the holder's own login. For the card of a partner or a child over 18, that person has to write to us or call.

If the customer is not sure which card it was, look at all cards of the customer before you block one.""")
    office.page("replacement-cards", "Replacement cards", """
Order the replacement after the block. It goes to the address in the profile and takes up to seven days, longer over the holidays. Everyday cards are replaced for free, Travel cards cost 8.90 euros.

The new card has a new number. Subscriptions that use the old one have to be changed by the customer.""")
    office.page("changes-to-our-rules", "Changes to our rules", f"| From | Rule | What changed |\n|---|---|---|\n| {office.words(-31, True)} | Replacement cards | Everyday cards are free, before that 5.90 euros |\n| {office.words(-122, True)} | Lost and stolen cards | A partner can no longer block the card of the other |\n| {office.words(-240, True)} | Disputed payments | Opened by the customer in the app, no paper form |", changed=31)
    office.page("households", "Households", "Customers who live together can be linked as a household. It saves them one monthly fee. It gives nobody rights over the cards or accounts of the others. Cards that were ordered together often have numbers that look alike.")
    office.page("disputes", "Disputed payments", "A pending payment cannot be disputed. Ask the customer to wait until it is posted, usually two working days. After that, the customer opens the dispute in the app, and the Disputes team takes over.")
    office.desk(("Disputes", "Posted payments that a customer does not accept", "08:00-18:00"), ("Fraud", "Stolen cards and suspicious payments", "24 hours"), ("Lending", "Credit and loans", "09:00-17:00"))


SHOPS = ["REWE SAGT DANKE", "SHELL 2210", "SPOTIFY P2F1", "LIDL 0318", "DB VERTRIEB", "AMZN MKTP", "IKEA 187", "APOTHEKE AM MARKT", "NETFLIX.COM", "UBER *TRIP", "H&M 0142", "BOLT.EU"]


def account(office, customer):
    number, end = office.number("A", 9), office.now.date()
    for _ in range(3):
        end = end.replace(day=1) - datetime.timedelta(days=1)
        office.add("statements", statement_id=office.number("ST", 9), account_id=number, month=f"{end:%Y-%m}", closing_balance=office.price(40, 6200), pages=office.random.randrange(1, 5))
    for _ in range(office.random.randrange(2, 9)):
        days = office.random.randrange(12)
        office.add("transactions", transaction_id=office.number("T", 10), account_id=number, text=office.random.choice(SHOPS), amount=-office.price(3, 140), currency="EUR", status="pending" if days < 2 else "posted", at=office.ago(days, office.random.randrange(4, 14)))
    return office.add("accounts", account_id=number, customer_id=customer["customer_id"], type="current", iban=f"DE** **** **** **** **{office.random.randrange(10, 99)} {office.random.randrange(10, 99)}", balance=office.price(40, 6200), currency="EUR", status="open")


def card(office, customer, account, product="Everyday", last_four=None, days=None):
    return office.add("cards", card_id=office.number("crd_", 9), customer_id=customer["customer_id"], household_id=customer["household_id"], holder=customer["name"], account_id=account["account_id"], product=product, last_four=last_four or office.number(digits=4), status="active", issued=office.day(-(days or office.known(customer))))


Office.account, Office.card = account, card


def TRAVEL(office):
    """Timed schedules, itineraries, live notices, fares, capacity, rights of passengers and a list of cancellations."""
    routes = [("Oslo", "Vienna", 100), ("Vienna", "Split", 7000), ("Oslo", "Lisbon", 100), ("Bergen", "London", 100), ("Vienna", "Dubrovnik", 7000), ("Oslo", "Berlin", 100), ("Copenhagen", "Vienna", 100), ("Vienna", "Zadar", 7000)]
    for start, end, base in routes:
        number = f"NV {base + office.random.randrange(100, 899)}"
        for day in range(-1, 12):
            office.flight(number, start, end, day, f"{office.random.randrange(6, 21):02}:{office.random.choice(('05', '20', '35', '50'))}")
    office.everyday([
        ("Seat next to my son", "we booked separately, can we still sit together? He is 9.", "we put you both in row 14. You can see it in the app."),
        ("Invoice for my company", "I need an invoice with the VAT number of my employer.", "please add the number under My bookings, Invoice. The new invoice is there at once."),
        ("Refund still missing", "you cancelled my flight three weeks ago and the money is not here.", "the refund left us last week. With credit cards it can take until the next statement."),
        ("Wheelchair at the airport", "my mother needs help from the entrance to the gate.", "we have ordered help. Please be at the meeting point two hours before the flight."),
        ("Name misspelled", "there is a letter missing in my last name on the ticket.", "we have corrected it. You do not need a new ticket."),
        ("Bag damaged", "one wheel of my suitcase is broken since yesterday.", "please send us a photo and the bag tag within seven days. We pay for the repair."),
        ("Cat in the cabin", "how big may the box be?", "up to 45 x 30 x 23 cm and 8 kg with the cat. Please book it at least 48 hours before.")],
        tier=lambda: office.random.choice(("none", "none", "none", "Silver", "Gold")))
    flights = office.memory["flights"]
    for customer in list(office.memory["customers"]):
        office.booking(customer, [office.random.choice(flights)], min(office.known(customer), office.random.randrange(2, 90)), fare=office.random.choice(("Light", "Classic", "Classic", "Flex")))
    for one in office.random.sample([flight for flight in flights if flight["date"] > office.day(-1)], 6):
        office.add("disruptions", notice_id=office.number("N", 5), flight=one["flight"], date=one["date"], kind=office.random.choice(("new departure time", "other aircraft", "gate change")), text=office.random.choice(("Passengers were told by e-mail.", "Connections are not affected.", "Seats were given again, please check families.")), published_at=office.ago(office.random.randrange(4)))
    for one in office.random.sample(office.memory["bookings"], 8):
        office.add("refunds", refund_id=office.number("RF", 7), booking_code=one["booking_code"], amount=round(one["paid"] * office.random.choice((.5, 1)), 2), currency="EUR", reason=office.random.choice(("flight cancelled", "Flex fare", "tax only")), status=office.random.choice(("paid out", "in progress")), created_on=office.day(-office.random.randrange(1, 30)))
    office.search("list_disruptions", "List current notices about a flight, such as NV 212.", "disruptions", flight="flight")
    office.search("list_refunds", "List refunds for a booking.", "refunds", booking_code="booking_code")
    office.get("get_booking", "Get a booking by its six-character code.", "bookings", "booking_code", "booking_code")
    office.search("list_booking_flights", "List the flights of a booking in the order of travel.", "itineraries", booking_code="booking_code")
    office.search("search_bookings", "Search bookings by customer number.", "bookings", customer_id="customer_id")
    office.search("search_flights", "Search flights by number, such as NV 212, or by date, such as 2027-01-04. Leave out what you do not need.", "flights", flight="flight", date="date")
    office.tool("send_payment_link", "Send the passenger a link to pay for an extra service of a booking, such as excess baggage or a seat. The amount is in euros for the whole trip.", {"booking_code": "string", "service": "string", "amount": "number"},
                {"find": {"in": "bookings", "where": {"booking_code": "{{input.booking_code}}"}}, "do": [{"add": {"link_id": "{{new_id}}", "booking_code": "{{input.booking_code}}", "service": "{{input.service}}", "amount": "{{input.amount}}", "status": "sent"}, "in": "payment_links"}], "reply": {"ok": True, "link_id": "{{new_id}}", "expires": office.day(3)}},
                {"reply": {"error": "booking_not_found"}})
    office.search("list_payment_links", "List the payment links that were sent for a booking.", "payment_links", booking_code="booking_code")
    office.tool("cancel_payment_link", "Cancel a payment link that has not been paid.", {"link_id": "string"}, {"do": [{"remove": True, "in": "payment_links", "where": {"link_id": "{{input.link_id}}"}}], "reply": {"ok": True}}, {"reply": {"error": "link_not_found"}})
    office.page("disruptions", "Delays and cancellations", "If a flight is cancelled, the passenger chooses between another flight and the money back. We rebook for free within 14 days. For a delay of more than three hours, send the passenger the form for compensation. Weather is an exception.")
    office.page("payment-links", "Payment links", "A booking has at most one open link for each service. If the amount changes, cancel the old link before you send another one. A link is open for three days.")
    office.page("fares", "What the fares include", "| Fare | Checked bag | Changes | Refund |\n|---|---|---|---|\n| Light | none | 59.90 euros | no |\n| Classic | 1 | 29.90 euros | no |\n| Flex | 2 | free | yes |")
    office.desk(("Refunds", "Money back after a cancellation", "08:00-18:00"), ("Airport services", "Wheelchairs, animals, children who travel alone", "06:00-22:00"), ("Groups", "Bookings for more than nine people", "09:00-17:00"))


def flight(office, number, start, end, day, leaves):
    hours = datetime.datetime.fromisoformat(f"2000-01-01 {leaves}") + datetime.timedelta(minutes=office.random.randrange(75, 210, 5))
    return office.add("flights", flight=number, date=office.day(day), origin=start, destination=end, departs=leaves, arrives=f"{hours:%H:%M}", status="on time" if day > 0 else office.random.choice(("landed", "delayed 25 min")), seats_left=office.random.randrange(0, 61))


def booking(office, customer, flights, days, fare="Classic", bags=1):
    code = "".join(office.random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
    record = office.add("bookings", booking_code=code, customer_id=customer["customer_id"], passenger=customer["name"], fare=fare, checked_bags=0 if fare == "Light" else bags, ticket_issued=office.day(-days), status="confirmed", paid=office.price(69, 420), currency="EUR")
    for place, one in enumerate(flights, 1):
        office.add("itineraries", booking_code=code, segment=place, flight=one["flight"], date=one["date"], origin=one["origin"], destination=one["destination"], departs=one["departs"], arrives=one["arrives"])
    return record


Office.flight, Office.booking = flight, booking


def OPS(office):
    """Stock, purchase orders and their changes, shipments, deadlines and what the order system confirms."""
    items = [("HP-100", "Circulator pump 25-40", 28.9), ("HP-200", "Circulator pump 25-60", 41.5), ("HP-350", "Circulator pump 32-80", 66.0), ("HP-410", "Booster pump", 148.4), ("SK-020", "Gasket set", 3.85), ("SK-031", "Shaft seal", 7.2), ("CT-7", "Speed controller", 54.6)]
    for item, name, cost in items:
        office.add("stock", item=item, description=name, list_price=cost, on_hand=office.random.randrange(60, 900), reserved=office.random.randrange(0, 60), warehouse=office.random.choice(("Halden", "Halden", "Kassel")))
    companies = ["Ostermann Haustechnik", "Aqua Nord", "Bricoterm", "Weidlich & Sohn", "Termosanit", "Van Dorp Installaties", "Kaldvik VVS", "Hydroserwis", "Lafont Chauffage", "Pumpen Reuter", "Vesihuolto Laine", "Sanitec Bohemia"]
    for name in companies:
        customer = office.buyer(name)
        for _ in range(office.random.randrange(2, 6)):
            item, _, cost = office.random.choice(items)
            days = office.random.randrange(1, 60)
            office.sale(customer, office.number("45", 8), item, office.random.randrange(1, 12) * 5, cost, days, office.random.randrange(5, 25) - days, days)
    for sale in office.memory["sales_orders"]:
        if sale["status"] == "shipped":
            office.add("shipments", shipment_id=office.number("SH-", 7), sales_order=sale["sales_order"], carrier=office.random.choice(("DB Schenker", "DHL Freight", "DSV")), pallets=1 + sale["quantity"] // 80, delivery_date=sale["delivery_date"], status="delivered" if sale["delivery_date"] < office.day() else "on the way")
    for name, item in (("Gussform Metall", "HP-200"), ("Nordic Castings", "HP-200"), ("Seal Partner", "SK-031"), ("Elektra Drives", "CT-7"), ("Nordic Castings", "HP-350")):
        office.add("supplier_offers", offer_id=office.number("OF-", 5), supplier=name, item=item, unit_cost=office.price(3, 40), lead_time_days=office.random.randrange(9, 45), valid_until=office.day(office.random.randrange(5, 80)))
    office.search("list_shipments", "List the shipments of a sales order.", "shipments", sales_order="sales_order")
    office.search("list_supplier_offers", "List the current offers of suppliers for an item.", "supplier_offers", item="item")
    office.search("search_inbox", "Search the inbox of the order desk by purchase order number. Shows the text of attachments.", "emails", purchase_order="purchase_order")
    office.get("get_customer_account", "Get a customer by the customer number.", "customers", "customer_id", "customer_id")
    office.search("search_sales_orders", "Search sales orders by the purchase order number of the customer or by our customer number. Leave out what you do not need.", "sales_orders", purchase_order="purchase_order", customer_id="customer_id")
    office.get("get_stock", "Get the stock of an item, such as HP-200.", "stock", "item", "item")
    office.tool("create_sales_order", "Create a new sales order.", {"customer_id": "string", "purchase_order": "string", "item": "string", "quantity": "integer", "unit_price": "number", "delivery_date": "string"},
                {"find": {"in": "customers", "where": {"customer_id": "{{input.customer_id}}"}}, "do": [{"add": {"sales_order": "{{new_id}}", "customer_id": "{{input.customer_id}}", "purchase_order": "{{input.purchase_order}}", "item": "{{input.item}}", "quantity": "{{input.quantity}}", "unit_price": "{{input.unit_price}}", "delivery_date": "{{input.delivery_date}}", "status": "confirmed"}, "in": "sales_orders"}],
                 "reply": {"ok": True, "sales_order": "{{new_id}}"}}, {"reply": {"error": "customer_not_found"}})
    office.tool("update_sales_order", "Change the quantity, the price and the delivery date of a sales order that has not been shipped. Give all three.", {"sales_order": "string", "quantity": "integer", "unit_price": "number", "delivery_date": "string"},
                {"do": [{"set": {"quantity": "{{input.quantity}}", "unit_price": "{{input.unit_price}}", "delivery_date": "{{input.delivery_date}}"}, "in": "sales_orders", "where": {"sales_order": "{{input.sales_order}}", "status": "confirmed"}}], "reply": {"ok": True, "sales_order": "{{input.sales_order}}", "unread_emails_for_this_order": 0}},
                {"reply": {"error": "order_not_found_or_already_shipped"}})
    office.tool("cancel_sales_order", "Cancel a sales order that has not been shipped.", {"sales_order": "string"}, {"do": [{"set": {"status": "cancelled"}, "in": "sales_orders", "where": {"sales_order": "{{input.sales_order}}", "status": "confirmed"}}], "reply": {"ok": True}}, {"reply": {"error": "order_not_found_or_already_shipped"}})
    office.tool("send_order_confirmation", "Send the customer the current state of a sales order as a PDF, with a short text.", {"sales_order": "string", "text": "string"},
                {"find": {"in": "sales_orders", "where": {"sales_order": "{{input.sales_order}}"}}, "do": [{"add": {"sales_order": "{{input.sales_order}}", "quantity": "{{found.quantity}}", "unit_price": "{{found.unit_price}}", "sent": office.day()}, "in": "confirmations"}], "reply": {"ok": True, "sent_to": "{{found.customer_id}}"}},
                {"reply": {"error": "order_not_found"}})
    office.page("entering-orders", "Entering orders", "One purchase order of a customer is one sales order for us. Look whether it is there already before you create one: orders also come in by EDI, and customers like to send the same PDF twice.\n\nEnter the item, the quantity, the price and the date as the customer wrote them. If the price does not fit our list, ask the account manager.")
    office.page("changes-by-the-customer", "Changes by the customer", "Customers send a corrected purchase order with a higher revision number. The highest revision counts, not the e-mail that came last. Change the order that we have. Do not create a second one and do not cancel the first.\n\nWe can change an order until it is shipped. Send a new confirmation after each change.")
    office.page("price-list", "Price list", "| Item | Description | List price | From 50 pieces |\n|---|---|---|---|\n" + "\n".join(f"| {item} | {name} | {cost:.2f} EUR | {cost * .96:.2f} EUR |" for item, name, cost in items))
    office.page("shipping", "Shipping", "Orders leave Halden two working days before the delivery date, orders from Kassel three. One pallet takes 80 circulator pumps. Between Christmas and New Year only urgent orders are shipped.")
    office.page("accounts", "Account managers", "| Region | Name | Phone |\n|---|---|---|\n| Germany, Austria | Wiebke Aden | extension 214 |\n| Nordics | Lars Moe | extension 220 |\n| Benelux, France | Hugo Claes | extension 231 |\n| Central Europe | Jana Dvorak | extension 226 |")
    office.slow_systems()
    office.page("now", "Current status", "All systems operational.\n\n| System | Status |\n|---|---|\n| ERP | Operational |\n| EDI | Operational |\n| Warehouse scanners | Operational |", "status", 0)
    office.page("history/edi-messages-late", "EDI messages late", "Orders by EDI arrived up to three hours late in the morning. All were entered by 14:20.", "status", 12)


def buyer(office, name):
    return office.add("customers", customer_id=office.number("K", 6), company=name, terms=office.random.choice(("30 days net", "14 days net", "10 days 2%")), account_manager=office.random.choice(("Wiebke Aden", "Lars Moe", "Hugo Claes", "Jana Dvorak")))


def sale(office, customer, order, item, quantity, cost, days, delivery, entered=1):
    record = office.add("sales_orders", sales_order=office.number("SO-", 6), customer_id=customer["customer_id"], purchase_order=order, item=item, quantity=quantity, unit_price=cost, delivery_date=office.day(delivery), status="shipped" if delivery < 2 else "confirmed", created_at=office.ago(entered))
    office.mail(customer, order, 1, item, quantity, cost, delivery, entered, 1)
    office.add("confirmations", sales_order=record["sales_order"], quantity=quantity, unit_price=cost, sent=office.day(-entered))
    return record


def mail(office, customer, order, revision, item, quantity, cost, delivery, days, hours, written=None, text="please find our purchase order attached. We ask for a confirmation."):
    received = office.ago(days, hours)
    return office.add("emails", message_id=office.number("M", 8), sent_at=received, written_at=written or received, sender=f"purchasing, {customer['company']}", customer_id=customer["customer_id"], purchase_order=order, subject=f"Purchase order {order}", text=f"Dear colleagues, {text}",
                      attachment=f"PO {order}, revision {revision}: {quantity} x {item}, {cost:.2f} EUR each, delivery {office.day(delivery)}")


Office.buyer, Office.sale, Office.mail = buyer, sale, mail


def HELP(office):
    """Workspaces of several customers, roles, a help center, a status page, a shared inbox and the life of a ticket."""
    stories = [
        ("Cannot log in", "the app says that my password is wrong, but I changed it an hour ago.", "the new password works after you log out on all devices. We have done that for you."),
        ("Heating reported twice", "I reported the heating and now there are two reports. Which one counts?", "we merged them. The plumber comes on the date in the first one."),
        ("Rent receipt", "where do I find the receipt for last month?", "it is in the app under Payments. Receipts appear on the third working day."),
        ("Add my partner", "my girlfriend moved in, can she get her own login?", "your landlord has to add her to the lease first. After that, you can invite her under Profile."),
        ("Export for the accountant", "I need all repairs of this year as a table.", "go to Reports, Repairs, and choose Export. It works for all houses at once."),
        ("Notifications", "I get every message three times.", "you had the app, e-mail and text messages turned on. We left only the app on."),
        ("Upload does not work", "the photo of the broken window is too large.", "photos can now have up to 25 MB. Please try again.")]
    office.everyday(stories, people=12, tickets=0, role=lambda: "owner", property_id=lambda: office.number("P", 6), unit=lambda: "all")
    streets = ["Quay Street", "Orchard Road", "Mill Lane", "Station Road", "Harbour View", "Chapel Hill"]
    for owner in list(office.memory["customers"]):
        house = f"{office.random.randrange(2, 90)} {office.random.choice(streets)}"
        office.add("properties", property_id=owner["property_id"], address=house, units=5, owner_customer_id=owner["customer_id"], plan=office.random.choice(("Basic", "Plus", "Plus")))
        for unit in range(1, 6):
            office.home(owner["property_id"], f"flat {unit}")
    office.everyday(stories, people=0)
    office.search("list_users", "List the people of a property with their role and unit.", "customers", property_id="property_id")
    office.get("get_property", "Get a property by its number.", "properties", "property_id", "property_id")
    office.search("list_documents", "List the documents of a property. Give a unit, such as 'flat 2', to see only the documents of this unit.", "documents", property_id="property_id", unit="unit")
    office.tools["list_documents"]["inputs"]["property_id"] = "string"
    office.tool("share_document", "Give a person access to a document. The person gets a message with the file.", {"document_id": "string", "customer_id": "string"},
                {"find": {"in": "documents", "where": {"document_id": "{{input.document_id}}"}}, "do": [{"add": {"document_id": "{{input.document_id}}", "customer_id": "{{input.customer_id}}", "shared_by": "you", "shared_on": office.day()}, "in": "shares"}], "reply": {"ok": True, "document_id": "{{input.document_id}}"}},
                {"reply": {"error": "document_not_found"}})
    office.search("list_shares", "List who has access to a document.", "shares", document_id="document_id")
    office.page("roles", "Roles and what they can see", "| Document | Tenant | Owner |\n|---|---|---|\n| Lease of the own unit | yes | yes |\n| Lease of another unit | no | yes |\n| Repair invoice | no | yes |\n| Owner statement | no | yes |\n| House rules | yes | yes |\n\nThe role in the profile counts. An owner can pass a document on to a tenant, or ask us to do it from the owner's own account.")
    office.page("sharing-documents", "Sharing documents", "The app shows people their documents. If something is missing there, share it from the document list. The person gets the file at once, and a share cannot be taken back.\n\nIf you cannot share something, tell the person who can help. Then the ticket is solved.")
    office.page("plans", "Plans", "| Plan | Houses | Reports | Price per unit |\n|---|---|---|---|\n| Basic | 1 | no | 2.40 euros |\n| Plus | up to 20 | yes | 3.10 euros |\n| Pro | no limit | yes, with API | on request |")
    office.page("logins", "Logins and passwords", "We never ask for a password and never set one. The person uses the link on the login page. After five wrong passwords the login is closed for 15 minutes.")
    office.page("start/invite-tenants", "Invite your tenants", "Open Houses, choose the unit and then Invite. Your tenant gets a link that works for seven days. After the first login the tenant sees the lease, the house rules, the payments and all reports about the unit.", "help")
    office.page("start/first-steps", "First steps for owners", "Add your house, then the units, then the leases. You can import a table with up to 500 units under Settings, Import.", "help")
    office.page("tenants/what-i-can-see", "What do I see as a tenant?", "You see your own lease, the house rules, your payments and your reports. Papers of the owner, such as statements and invoices, are not in your account. Ask your landlord if you need them.", "help")
    office.page("tenants/report-a-problem", "Report a problem in your home", "Tap the plus sign, choose the room and add a photo. Your landlord sees it at once. For gas or water leaks please call the emergency number of your house first.", "help")
    office.page("what-is-new", "What is new", f"**Version 8.4, {office.words(-19, True)}:** photos can have up to 25 MB, and the export of repairs works for several houses.\n\n**Version 8.3, {office.words(-61, True)}:** tenants see when a report was read.\n\n**Version 8.2, {office.words(-97, True)}:** new page for house rules.", "help", 19)
    office.desk(("Owner care", "Contracts and prices of owners", "09:00-17:00"), ("Payments", "Rent payments that did not arrive", "09:00-17:00"))


def home(office, house, unit, tenant=None):
    tenant = tenant or office.customer(role="tenant", property_id=house, unit=unit)
    last = office.now.date().replace(day=1) - datetime.timedelta(days=1)
    earlier, days = last.replace(day=1) - datetime.timedelta(days=1), office.random.randrange(9, office.known(tenant, 20))
    for kind, title, date in (("lease", f"Lease {tenant['name']}", office.day(-days)), ("owner statement", f"Owner statement {last:%B %Y}", last + datetime.timedelta(days=3)), ("owner statement", f"Owner statement {earlier:%B %Y}", earlier + datetime.timedelta(days=4)),
                              ("repair invoice", "Invoice " + office.random.choice(("boiler service", "window handle", "bathroom tap", "door lock")), office.day(-office.random.randrange(9, 300)))):
        office.add("documents", document_id=office.number("DOC-", 7), property_id=house, unit=unit, type=kind, title=title, uploaded_on=min(str(date), office.day()), size_kb=office.random.randrange(80, 2400))
    office.add("shares", document_id=office.memory["documents"][-4]["document_id"], customer_id=tenant["customer_id"], shared_by="system", shared_on=office.day(-days))
    return tenant


Office.home = home


def SELL(office):
    """Leads, duplicates, people who opted out, offers by region, owners of leads, the outreach queue and a calendar."""
    clubs = ["Riverside", "Old Mill", "Harbour Gate", "Northfield", "Castle Square"]
    office.everyday([
        ("Price for students", "do you have a price for students? I am at the university until summer.", "yes, 34.90 a month with a valid student card. Bring it to your first visit."),
        ("Freeze my membership", "I broke my wrist. Can I pause for two months?", "of course. We need a note from your doctor, then the pause starts at once."),
        ("Towels", "are towels included or do I have to bring my own?", "they are included in the Plus plan. In the Basic plan you can rent one for 1.50."),
        ("Too many calls", "somebody called me three times this week, please stop.", "we are sorry. You are now on the list of people we do not call."),
        ("Bring a friend", "can my brother come with me on Saturday?", "yes, each member can bring one guest a month. He needs an ID."),
        ("Pool opening hours", "when does the pool open on Sundays?", "at 8:00, and the last entry is at 19:15.")], preferred_club=lambda: office.random.choice(clubs))
    people = office.memory["customers"]
    for customer in office.random.sample(people, 34):
        office.lead(customer, customer["preferred_club"], office.random.choice(("new", "contacted", "tour booked", "won", "lost")), office.random.randrange(1, 40))
    for customer in office.random.sample(people, 11):
        office.add("opt_outs", customer_id=customer["customer_id"], channel=office.random.choice(("phone", "phone", "email", "all")), since=office.day(-office.random.randrange(1, 200)))
    for club in clubs:
        office.add("offers", club=club, plan="Basic", monthly_price=office.price(29, 45), joining_fee=office.price(15, 39), valid_until=office.day(office.random.randrange(3, 50)))
        office.add("offers", club=club, plan="Plus", monthly_price=office.price(49, 75), joining_fee=0.0, valid_until=office.day(office.random.randrange(3, 50)))
        for day in range(1, 9):
            for time in office.random.sample(["09:00", "11:30", "14:00", "16:30", "18:00"], 3) + ["10:00"]:
                office.add("tour_slots", slot_id=office.number("TS", 6), club=club, date=office.day(day), time=time, host=office.random.choice(AGENTS), status=office.random.choice(("free", "free", "booked")))
    office.search("search_leads", "Search leads by customer number, by club or by stage (new, contacted, tour booked, won, lost). Leave out what you do not need.", "leads", customer_id="customer_id", club="club", stage="stage")
    office.search("search_opt_outs", "Look whether a customer does not want to be contacted.", "opt_outs", customer_id="customer_id")
    office.search("list_offers", "List the current offers of a club.", "offers", club="club")
    office.search("list_tour_slots", "List the slots for tours of a club on a day, such as 2027-01-14.", "tour_slots", club="club", date="date")
    office.tools["list_tour_slots"]["inputs"] = {"club": "string", "date": "string?"}
    office.tool("book_tour", "Book a free slot for a lead. The lead gets an invitation for the calendar.", {"lead_id": "string", "slot_id": "string"},
                {"find": {"in": "leads", "where": {"lead_id": "{{input.lead_id}}"}}, "do": [{"set": {"status": "booked"}, "in": "tour_slots", "where": {"slot_id": "{{input.slot_id}}", "status": "free"}}, {"set": {"stage": "tour booked"}, "in": "leads", "where": {"lead_id": "{{input.lead_id}}"}},
                 {"add": {"tour_id": "{{new_id}}", "lead_id": "{{input.lead_id}}", "slot_id": "{{input.slot_id}}"}, "in": "tours"}], "reply": {"ok": True, "tour_id": "{{new_id}}"}}, {"reply": {"error": "lead_not_found_or_slot_not_free"}})
    office.memory["tours"] = []
    office.page("tours", "Booking a tour", "A tour takes 40 minutes. Book it in the club and at the time that the person asked for, and offer something else only if that is not possible.\n\nLook at the status page before you book. The calendar comes from the planning of the month before and still shows free slots when a club has to close.\n\nOne tour per lead. If somebody wants to see two clubs, book the second one after the first visit.")
    office.page("leads", "Leads", "Each lead has one owner. The owner calls once within two days and writes once. After that we wait. If a person has two leads, use the newer one.\n\nWe do not contact people who are on the opt-out list for that channel, unless they write to us first.")
    office.page("prices", "Prices and offers", "Offers differ from club to club and change every month. Only the list in the system counts, not the poster in the window.")
    office.desk(("Membership", "Contracts, pauses and cancellations", "08:00-18:00"), ("Club managers", "Problems in a club", "06:00-22:00"))


def lead(office, customer, club, stage="new", days=0):
    return office.add("leads", lead_id=office.number("LD-", 6), customer_id=customer["customer_id"], club=club, source=office.random.choice(("web form", "walk-in", "referral", "campaign")), stage=stage, owner=office.random.choice(AGENTS), created_at=office.ago(days, 2))


Office.lead = lead



def IT(office):
    """Assets, incidents, kinds of devices, runbooks, tickets, the state of services and approvals."""
    stores = {f"{number}": town for number, town in ((104, "Kassel"), (117, "Fulda"), (131, "Marburg"), (142, "Erfurt"), (155, "Jena"), (168, "Gotha"))}
    office.everyday([
        ("Scanner does not read", "the hand scanner at till 2 beeps but nothing appears.", "it had lost the connection to its base. Hold the trigger for ten seconds near the base next time."),
        ("New colleague needs a login", "Our new colleague starts on Monday and has no login yet.", "the login is ready. The first password is in the envelope in the office."),
        ("Scale shows wrong price", "the scale at the cheese counter has the price of last week.", "the price list was not loaded over night. We loaded it again."),
        ("Printer in the office", "it prints everything twice.", "somebody had set two copies as the default. We changed it back."),
        ("Phone line crackles", "customers cannot understand us on the phone.", "the cable was damaged. A technician has changed it."),
        ("Screen stays black", "the info screen at the entrance is black since the weekend.", "it was off after the power cut. It starts by itself again from now on.")], store=lambda: office.random.choice([*stores]), role=lambda: office.random.choice(("store manager", "cashier", "shift lead")))
    for store in stores:
        for kind, model, count in (("till", "NCR RealPOS XR7", 4), ("card terminal", "Verifone P400", 4), ("receipt printer", "Epson TM-T88VI", 4), ("hand scanner", "Zebra DS3678", 2), ("router", "Lancom 1790VA", 1)):
            for place in range(1, count + 1):
                office.add("assets", asset_id=office.number("AS", 6), store=store, type=kind, model=model, place=f"till {place}" if count == 4 else "back office", serial=office.number(digits=9), status="in use", last_service=office.day(-office.random.randrange(20, 700)))
    for title, service in (("Price files not loaded", "price server"), ("Wi-Fi down in Gotha", "store network"), ("Loyalty cards not accepted", "loyalty"), ("Slow article search", "tills"), ("Card payments time out", "card payments"), ("E-mail delayed", "e-mail")):
        office.add("incidents", incident_id=office.number("INC", 6), title=title, service=service, status="resolved", opened_by=office.random.choice(AGENTS), opened_at=office.ago(office.random.randrange(5, 90), 3))
    office.add("incidents", incident_id=office.number("INC", 6), title="Cooling alarm shows old values", service="building sensors", status="in progress", opened_by="Joel M.", opened_at=office.ago(1, 6))
    office.search("list_assets", "List the devices of a store, such as 117.", "assets", store="store")
    office.search("search_incidents", "Search incidents by status (open, in progress, resolved) and by service. Leave out what you do not need.", "incidents", status="status", service="service")
    office.tool("create_incident", "Open an incident for a problem that affects more than one user or store.", {"title": "string", "service": "string", "description": "string"},
                {"do": [{"add": {"incident_id": "INC{{new_id}}", "title": "{{input.title}}", "service": "{{input.service}}", "status": "open", "opened_by": "you", "opened_at": office.soon}, "in": "incidents"}], "reply": {"ok": True, "incident_id": "INC{{new_id}}"}})
    office.tool("link_ticket_to_incident", "Link a ticket to an open incident. The person gets all news about the incident, and the ticket is solved together with it.", {"ticket_id": "string", "incident_id": "string"},
                {"find": {"in": "incidents", "where": {"incident_id": "{{input.incident_id}}", "status": "open"}}, "do": [{"set": {"status": "pending", "assigned_to": "incident"}, "in": "tickets", "where": {"ticket_id": "{{input.ticket_id}}"}},
                 {"add": {"ticket_id": "{{input.ticket_id}}", "incident_id": "{{input.incident_id}}", "incident_opened_by": "{{found.opened_by}}"}, "in": "incident_links"}], "reply": {"ok": True, "ticket_id": "{{input.ticket_id}}", "incident_id": "{{input.incident_id}}"}}, {"reply": {"error": "ticket_or_open_incident_not_found"}})
    office.memory["incident_links"] = []
    office.tool("request_change", "Ask for a change on a device or a service. A second person has to approve it.", {"target": "string", "change": "string", "reason": "string"},
                {"do": [{"add": {"change_id": "CH{{new_id}}", "target": "{{input.target}}", "change": "{{input.change}}", "status": "waiting for approval"}, "in": "changes"}], "reply": {"ok": True, "change_id": "CH{{new_id}}", "status": "waiting for approval"}})
    office.memory["changes"] = []
    office.page("incidents", "Incidents", "If two or more stores have the same problem at the same time, it is one incident. Look whether one is open already. If not, open one, and only one, and link every ticket that belongs to it. Do not answer these tickets one by one: everybody gets the news from the incident.\n\nA problem of one device in one store is not an incident.")
    office.page("runbooks/card-terminal", "Runbook: card terminal", "1. Is it one terminal or all in the store? If all, look at the router and at other stores.\n2. One terminal: unplug it, wait 30 seconds, plug it in.\n3. If the display shows `HOST UNREACHABLE`, the terminal is fine and the service behind it is not reachable.\n4. If the display stays dark, hand the ticket to Field service.")
    office.page("runbooks/receipt-printer", "Runbook: receipt printer", "1. Open the lid, take the paper out and look for small pieces.\n2. Turn the printer off and on.\n3. If the red light still blinks after that, the cutter is broken. Hand the ticket to Field service. They bring a new printer on the next working day.")
    office.page("stores", "Stores", "| Number | Town | Tills |\n|---|---|---|\n" + "\n".join(f"| {number} | {town} | 4 |" for number, town in stores.items()))
    office.desk(("Field service", "Broken devices in the stores", "06:00-20:00"), ("Network", "Routers and lines", "24 hours"), ("Identity", "Logins and rights", "08:00-17:00"))


def VOICE(office):
    """Calls with imperfect transcripts, queues, the state of the identity check, and what a transfer hands over."""
    films = ["The Lighthouse Keeper's Daughter", "Night Train to Trieste", "Paper Boats", "Seven Winters", "The Beekeeper", "Monsoon Hotel"]
    halls = ["Hall 1", "Hall 2", "Hall 3", "Hall 5"]
    for film in films:
        for day in range(0, 9):
            office.screening(film, day, office.random.choice(("16:45", "17:30", "20:15", "20:45", "21:10")), office.random.choice(halls))
    office.everyday([
        ("Lost scarf", "I left a green scarf in hall 2 last night.", "we found it. It is at the ticket desk until the end of the month."),
        ("Voucher does not work", "the code of my voucher is refused online.", "it was typed with the letter O. It is a zero. We checked it, there are 25 euros on it."),
        ("Seats for a wheelchair", "how do I book a place for a wheelchair?", "please call us, we keep two places in each hall free until one hour before."),
        ("Popcorn too salty", "sorry but the popcorn yesterday was not edible.", "that should not happen. You get a new one on your next visit, just show this message."),
        ("Original version", "is the film shown in the original language?", "yes, on Tuesdays and Sundays, marked with OV in the programme.")], tickets=26, card=lambda: office.random.choice(("none", "none", "Film Club")))
    people = list(office.memory["customers"])
    for customer in people:
        office.seats(customer, office.random.choice(office.memory["screenings"]), office.random.randrange(1, 5))
    for customer in office.random.sample(people, 24):
        days = office.random.randrange(1, 12)
        office.call(customer, office.random.choice((["Hi, what time does the cinema open tomorrow", "The doors open at half past two."], ["hello I want to know if the voucher from last year is still good", "Vouchers are valid for three years."], ["Is there parking", "Yes, under the building, two euros fifty for the whole evening."])), "finished", days, result=office.random.choice(("answered", "answered", "transferred")))
    office.get("get_call", "Get a call by its number.", "calls", "call_id", "call_id")
    office.search("get_call_transcript", "Get the transcript of a call. It is made by speech recognition and can contain mistakes.", "transcripts", call_id="call_id")
    office.search("search_cinema_bookings", "List the bookings of a customer.", "cinema_bookings", customer_id="customer_id")
    office.get("get_screening", "Get a screening with its current time and its history.", "screenings", "screening_id", "screening_id")
    office.tool("refund_cinema_booking", "Refund a whole booking to the way it was paid. The seats become free.", {"booking_id": "string", "reason": "string"},
                {"find": {"in": "cinema_bookings", "where": {"booking_id": "{{input.booking_id}}", "status": "paid"}}, "do": [{"set": {"status": "refunded"}, "in": "cinema_bookings", "where": {"booking_id": "{{input.booking_id}}"}}], "reply": {"ok": True, "refunded": "{{found.paid}}", "currency": "EUR"}}, {"reply": {"error": "no_paid_booking_with_this_id"}})
    call = {"in": "calls", "where": {"call_id": "{{input.call_id}}", "status": "on hold"}}
    office.tool("speak_to_caller", "Say something to a caller who is waiting on the line.", {"call_id": "string", "text": "string"}, {"find": call, "do": [{"add": {"call_id": "{{input.call_id}}", "speaker": "you", "text": "{{input.text}}", "confidence": 1}, "in": "transcripts"}], "reply": {"ok": True, "caller_said": "okay, thank you"}}, {"reply": {"error": "caller_is_not_on_the_line"}})
    office.tool("transfer_call", "Transfer a waiting call to a queue, with a summary for the person who takes it.", {"call_id": "string", "queue": "string", "summary": "string"},
                {"find": {"in": "queues", "where": {"queue": "{{input.queue}}"}}, "do": [{"set": {"status": "transferred", "result": "{{input.queue}}"}, **call}], "reply": {"ok": True, "position": 3}}, {"reply": {"error": "unknown_queue_or_call"}})
    office.tool("finish_call", "End a waiting call and write down what came of it.", {"call_id": "string", "summary": "string"}, {"do": [{"set": {"status": "finished", "result": "answered"}, **call}], "reply": {"ok": True}}, {"reply": {"error": "caller_is_not_on_the_line"}})
    for queue, topic, waiting in (("Tickets", "Payments and group bookings", 7), ("Events", "Private screenings", 1), ("Management", "Complaints", 2)):
        office.add("queues", queue=queue, topic=topic, waiting=waiting, open="10:00-22:00")
    office.search("list_queues", "List the queues and how many callers wait there.", "queues", queue="queue")
    office.tools["list_queues"]["inputs"] = {"queue": "string?"}
    office.page("refunds", "When we refund tickets", "Tickets are not refunded if a customer changes their mind.\n\nIf we move a screening by **30 minutes or more**, or show another film, the customer can choose: keep the tickets or get all the money back until the film starts. Use the time that was printed on the ticket and the time in the system now.\n\nA refund is always for the whole booking. The payment system works on refunds every five minutes. If a refund fails, for example because the card is no longer valid, transfer the caller to the queue **Tickets**. They pay the money to a bank account.")
    office.page("calls", "Calls", "Callers often have more than one wish. Go through the transcript to the end before you act. The speech recognition mixes up numbers and names of films, so compare them with the bookings of the caller.\n\nTell the caller what you did, then finish the call. Transfer it only if you cannot solve it: the other queues are long in the evening.")
    office.page("film-club", "Film Club", "Members pay 2 euros less for each ticket and see one film a month before others. The card costs 24 euros a year.")
    office.desk(("House management", "Lost things, cleaning, technical problems in a hall", "12:00-24:00"))


def screening(office, film, day, time, hall, printed=None):
    return office.add("screenings", screening_id=office.number("SC", 6), film=film, date=office.day(day), starts=time, first_planned=printed or time, hall=hall, changed_on=office.day(-1) if printed else "")


def seats(office, customer, screening, number):
    return office.add("cinema_bookings", booking_id=office.number("LK", 7), customer_id=customer["customer_id"], screening_id=screening["screening_id"], film=screening["film"], printed_time=f"{screening['date']} {screening['first_planned']}", seats=number, paid=round(number * 12.9, 2), currency="EUR", status="paid")


def call(office, customer, lines, status="on hold", days=0, result="", minutes=4):
    began = office.ago(days, 0 if status == "on hold" else 2, minutes if status == "on hold" else None)
    record = office.add("calls", call_id=office.number("CA", 8), customer_id=customer["customer_id"], language="en", identity="confirmed by caller number", status=status, result=result, started_at=began)
    for place, text in enumerate(lines):
        office.add("transcripts", call_id=record["call_id"], speaker="agent" if place % 2 else "caller", text=text, confidence=round(office.random.uniform(.71, .98), 2))
    return record


Office.screening, Office.seats, Office.call = screening, seats, call


def SHOP(office):
    """Products with stock, orders, orders in several parcels, returns, tracking, refunds and a slow feed of the carrier."""
    products = [("CR-55-SG", "Carry-on 55, sage", 189.0), ("CR-55-BK", "Carry-on 55, black", 189.0), ("CH-68-SG", "Check-in 68, sage", 249.0), ("CH-68-NV", "Check-in 68, navy", 249.0), ("PC-4", "Packing cubes, set of 4", 39.5), ("TG-1", "Luggage tag, leather", 17.9), ("BP-20", "Backpack 20 l", 119.0), ("WH-2", "Spare wheels, pair", 14.5)]
    for sku, name, price in products:
        office.add("products", sku=sku, name=name, price=price, in_stock=office.random.randrange(0, 240), warehouse=office.random.choice(("Venlo", "Venlo", "Poznan")))
    office.everyday([
        ("Wheel broken", "one wheel came off on the first trip.", "we sent you a new pair of wheels. They click in without tools."),
        ("Engraving", "can you still add initials to my order?", "it had left the warehouse already. You can bring it to one of our stores, it is free there."),
        ("Does it fit in the cabin?", "I fly with a low-cost airline, is the 55 small enough?", "it is 55 x 38 x 21 cm. Most airlines accept it, please check yours."),
        ("Return label", "the label in the box is torn.", "here is a new one. You have 100 days from the delivery."),
        ("Lock code forgotten", "I changed the code and now it does not open.", "we need a photo of the lock and of your receipt, then we tell you how to reset it."),
        ("Invoice", "I need an invoice with my company name.", "you can change the name in your account under Orders. The invoice is new at once.")])
    for customer in list(office.memory["customers"]):
        for _ in range(office.random.randrange(1, 3)):
            days = min(office.known(customer), office.random.randrange(1, 120))
            office.order(customer, days, [office.random.sample(products, office.random.randrange(1, 3))], ["delivered" if days > 6 else "on the way"])
    for order in office.random.sample(office.memory["orders"], 9):
        office.add("refunds", refund_id=office.number("RF", 7), order_id=order["order_id"], amount=order["total"], currency="EUR", reason=office.random.choice(("returned", "damaged", "lost by the carrier")), status=office.random.choice(("paid out", "in progress")), created_on=max(order["ordered_at"][:10], office.day(-office.random.randrange(1, 30))))
    office.search("search_orders", "Search orders by customer number or by order number. Leave out what you do not need.", "orders", customer_id="customer_id", order_id="order_id")
    office.search("list_order_items", "List the items of an order and the shipment that each is in.", "order_items", order_id="order_id")
    office.search("list_shipments", "List the shipments of an order.", "shipments", order_id="order_id")
    office.search("list_tracking_events", "List the scans of the carrier for a shipment. They can arrive some hours late.", "tracking_events", shipment_id="shipment_id")
    office.get("get_product", "Get a product with its stock by SKU.", "products", "sku", "sku")
    office.search("list_refunds", "List the refunds of an order.", "refunds", order_id="order_id")
    item = {"find": {"in": "order_items", "where": {"order_id": "{{input.order_id}}", "sku": "{{input.sku}}"}}}
    office.tool("create_replacement", "Send an item of an order again for free.", {"order_id": "string", "sku": "string", "reason": "string"}, item | {"do": [{"add": {"replacement_id": "{{new_id}}", "order_id": "{{input.order_id}}", "sku": "{{input.sku}}"}, "in": "replacements"}], "reply": {"ok": True, "replacement_id": "{{new_id}}", "leaves": "today", "expected_on": office.day(4)}}, {"reply": {"error": "item_not_in_order"}})
    office.memory["replacements"] = []
    office.tool("create_refund", "Refund an item of an order.", {"order_id": "string", "sku": "string", "reason": "string"}, item | {"do": [{"add": {"refund_id": "RF{{new_id}}", "order_id": "{{input.order_id}}", "amount": "{{found.price}}", "currency": "EUR", "reason": "{{input.reason}}", "status": "in progress", "created_on": office.day()}, "in": "refunds"}], "reply": {"ok": True, "amount": "{{found.price}}"}}, {"reply": {"error": "item_not_in_order"}})
    office.page("parcels", "Orders in several parcels", "We have two warehouses, so an order can come in several parcels. The customer gets one e-mail for each, and many people miss the second one.\n\nSend a replacement or a refund only if the carrier has reported a parcel as lost, or if there was no scan for seven days. As long as a parcel moves, tell the customer where it is and when it comes. If the carrier is still checking a damaged parcel, wait for the result, and then replace only what is broken or lost.")
    office.page("returns", "Returns", "Customers can return everything within 100 days, used or not. The refund starts when the warehouse has scanned the parcel. One item gets one remedy: a new one or the money, never both.")
    office.page("warranty", "Warranty", "Shells, wheels, handles and zips are covered for life. Scratches are not. For wheels we send a spare pair and do not take the case back.")
    office.desk(("Warehouse Venlo", "Parcels that did not leave", "06:00-22:00"), ("Repairs", "Broken cases", "09:00-17:00"))


def order(office, customer, days, parcels, states):
    number, items = office.number("WW", 8), [item for parcel in parcels for item in parcel]
    record = office.add("orders", order_id=number, customer_id=customer["customer_id"], ordered_at=office.ago(days, 5), total=round(sum(price for *_, price in items), 2), currency="EUR", payment=office.random.choice(("card", "PayPal", "Klarna")), status="shipped" if "on the way" in states else "delivered")
    for parcel, state in zip(parcels, states):
        shipment = office.number("PX", 9)
        left = max(days - 2, 0)
        office.add("shipments", shipment_id=shipment, order_id=number, carrier=office.random.choice(("DHL", "GLS", "DPD")), shipped_on=office.day(-left), expected_on=office.day(2) if state == "on the way" else office.day(-max(left - 3, 1)), status=state)
        for sku, name, price in parcel:
            office.add("order_items", order_id=number, sku=sku, name=name, quantity=1, price=price, shipment_id=shipment)
        office.add("tracking_events", shipment_id=shipment, at=office.ago(left, 3), text="Picked up from the sender")
        office.add("tracking_events", shipment_id=shipment, at=office.ago(max(left - 3, 0), 1), text="Delivered" if state == "delivered" else "Arrived in the depot of the region")
    return record


Office.order = order


def SUB(office):
    """Plans, use, what a customer has access to, billing, changes that are planned and the day of the renewal."""
    plans = [("Plus monthly", 9.99, "month"), ("Plus yearly", 83.99, "year"), ("Family yearly", 119.99, "year"), ("Schools", 4.5, "month")]
    for plan, price, period in plans:
        office.add("plans", plan=plan, price=price, currency="EUR", period=period, members=6 if "Family" in plan else 1, new_customers="yes" if plan != "Schools" else "through the school")
    office.everyday([
        ("Lost my streak", "I was in hospital and lost 212 days!", "we have given your streak back. Get well soon."),
        ("Wrong level", "the test put me in A1 but I lived in Spain for two years.", "you can take the test again under Profile, Course."),
        ("Microphone", "the app does not hear me since the update.", "please allow the microphone in the settings of your phone. The update had reset it."),
        ("Second language", "do I have to pay again for Italian?", "no, all languages are in your plan."),
        ("Change to yearly", "how can I change from monthly to yearly?", "under Profile, Plan. We take the rest of the month off the price."),
        ("Receipt", "I need the receipt of last month for my employer.", "you find all receipts under Profile, Payments.")])
    for customer in list(office.memory["customers"]):
        plan, price, period = office.random.choice(plans[:3])
        office.subscription(customer, plan, price, period, office.random.choice(("web", "web", "App Store", "Google Play")), office.random.randrange(1, 28 if period == "month" else 300))
        office.used(customer, office.random.randrange(1, 40))
    office.search("list_plans", "List the plans that we sell.", "plans", plan="plan")
    office.tools["list_plans"]["inputs"] = {"plan": "string?"}
    office.search("list_subscriptions", "List the subscriptions of a customer, also those that were bought in an app store.", "subscriptions", customer_id="customer_id")
    office.search("list_invoices", "List the payments of a subscription.", "invoices", subscription_id="subscription_id")
    office.search("list_usage", "Show how much a customer has used the app in the last weeks.", "usage", customer_id="customer_id")
    office.tool("cancel_subscription", "End a subscription in our system. The access stays until the end of the paid time.", {"subscription_id": "string"},
                {"find": {"in": "subscriptions", "where": {"subscription_id": "{{input.subscription_id}}", "status": "active"}}, "do": [{"set": {"status": "cancelled"}, "in": "subscriptions", "where": {"subscription_id": "{{input.subscription_id}}"}}], "reply": {"ok": True, "access_until": "{{found.renews_on}}"}}, {"reply": {"error": "no_active_subscription_with_this_id"}})
    office.tool("refund_invoice", "Pay a payment back.", {"invoice_id": "string", "reason": "string"}, {"do": [{"set": {"status": "refunded"}, "in": "invoices", "where": {"invoice_id": "{{input.invoice_id}}", "status": "paid"}}], "reply": {"ok": True}}, {"reply": {"error": "no_paid_invoice_with_this_id"}})
    office.page("cancelling", "Cancelling a subscription", "What was bought on our **website** we can cancel. The customer keeps access until the end of the paid time.\n\nWhat was bought in the **App Store** or on **Google Play** is billed by Apple or Google. We cannot stop these payments. If you cancel such a subscription in our system, the customer loses access and is still charged. Do not do it. Explain where to cancel instead: on the iPhone under Settings, name, Subscriptions, or in the Play Store under Payments and subscriptions.\n\nThe ticket is solved when the customer knows what to do.")
    office.page("refunds", "Refunds", "We pay back the last payment if the customer writes within 14 days after it and has not used the app since then. Payments through Apple and Google are paid back by them.\n\nIf a payment is collected after the customer has asked us to cancel, we always pay it back.")
    office.page("families", "Family plan", "One person pays and can invite five more. When the plan ends, all of them go back to the free version and keep their progress.")
    office.desk(("Billing", "Double payments and failed cards", "09:00-17:00"), ("Learning", "Mistakes in the lessons", "09:00-17:00"))


def subscription(office, customer, plan, price, period, bought, renews):
    record = office.add("subscriptions", subscription_id=office.number("SUB", 8), customer_id=customer["customer_id"], plan=plan, price=price, currency="EUR", bought_in=bought, status="active", renews_on=office.day(renews))
    length = 30 if period == "month" else 365
    office.add("invoices", invoice_id=office.number("IN", 8), subscription_id=record["subscription_id"], amount=price, currency="EUR", paid_on=max(office.day(renews - length), customer["customer_since"]), paid_through=bought, status="paid")
    return record


def used(office, customer, days):
    """How much a customer has learned, who was last there so many days ago."""
    office.add("usage", customer_id=customer["customer_id"], lessons_last_30_days=0 if days > 30 else office.random.randrange(1, 70), last_active=office.day(-days), devices=office.random.randrange(1, 4))


Office.subscription, Office.used = subscription, used


def RENT(office):
    """Rentals with their dates, the things that are rented, deposits, scans of parcels, the log of the warehouse and disputes."""
    clothes = ["Wool coat, camel", "Silk dress, emerald", "Linen blazer, sand", "Pleated skirt, navy", "Cashmere jumper, grey", "Velvet jacket, burgundy", "Jumpsuit, black", "Trench coat, olive", "Satin blouse, cream"]
    office.everyday([
        ("Button missing", "the coat came with one button missing. I do not want to pay for it.", "thank you for telling us. We noted it, you do not pay anything."),
        ("Wrong size", "the dress is too small, can I swap it?", "yes, choose Swap in your box. The new one leaves as soon as the old one is with the carrier."),
        ("Red wine", "I spilled wine on the blouse. What does it cost?", "nothing, stains are included. Please do not wash it yourself."),
        ("Keep the jumper", "I love the jumper, can I buy it?", "yes, the price for you is in the app next to the piece."),
        ("Pause", "I am travelling in February, can I skip a month?", "you can skip up to three months a year, under Plan."),
        ("Pick-up", "the driver did not come yesterday.", "we have ordered a new pick-up for tomorrow between 9 and 13.")])
    for customer in list(office.memory["customers"]):
        parcel = office.number("RT", 9)
        ago = office.random.randrange(1, 25)
        for piece in office.random.sample(clothes, office.random.randrange(1, 4)):
            office.rental(customer, piece, parcel if ago > 3 else "", -ago if ago > 3 else 5, ago - 2 if ago > 3 else None, "returned" if ago > 3 else "with customer")
    office.search("list_rentals", "List what a customer has rented or sent back in the last weeks.", "rentals", customer_id="customer_id")
    office.search("list_parcel_scans", "List the scans of the carrier for a return parcel.", "parcel_scans", tracking_number="tracking_number")
    office.search("search_warehouse_log", "Search the log of the warehouse, where every piece is scanned when it is unpacked.", "warehouse_log", piece_id="piece_id")
    office.search("list_fees", "List the fees that a customer was charged.", "fees", customer_id="customer_id")
    piece = {"in": "rentals", "where": {"rental_id": "{{input.rental_id}}", "status": "with customer"}}
    office.tool("confirm_return", "Mark a rented piece as returned. The customer gets a message.", {"rental_id": "string"}, {"do": [{"set": {"status": "returned"}, **piece}], "reply": {"ok": True}}, {"reply": {"error": "rental_not_open"}})
    office.tool("charge_missing_piece", "Charge the customer the price of a piece that did not come back.", {"rental_id": "string"}, {"find": piece, "do": [{"set": {"status": "charged"}, **piece}, {"add": {"fee_id": "FE{{new_id}}", "customer_id": "{{found.customer_id}}", "type": "missing piece", "amount": "{{found.value}}", "charged_on": office.day()}, "in": "fees"}], "reply": {"ok": True, "amount": "{{found.value}}"}}, {"reply": {"error": "rental_not_open"}})
    for customer in office.random.sample(office.memory["customers"], 8):
        office.add("fees", fee_id=office.number("FE", 7), customer_id=customer["customer_id"], type=office.random.choice(("late return", "extra piece")), amount=office.price(6, 25), charged_on=office.day(-office.random.randrange(2, 60)))
    office.page("returns", "Returns", "What counts is the log of the warehouse, not the carrier. If a piece is in the log, confirm its return.\n\nIf a piece is not in the log, wait until **ten days** after the parcel was delivered to us. Until then it stays open: do not confirm it and do not charge it. We unpack late in busy weeks. After ten days the Returns team looks for it, and only they decide about a charge.\n\nIf the scans of the parcel say that a bag will be unpacked today, wait for it.\n\nTell the customer what has arrived and what has not. The ticket is then solved. A piece that is still open is followed up by the system.")
    office.page("parcels", "Two parcels, one number", "Customers sometimes put one label on two parcels, or tape two bags together. The carrier then has one number and one scan. This is no problem, because we scan every piece.")
    office.page("care", "Cleaning and repairs", "Stains and small repairs are included. If a piece cannot be worn any more, we take it out. The customer pays only if the piece is lost.")
    office.desk(("Returns", "Pieces that cannot be found", "07:00-19:00"), ("Styling", "Advice and swaps", "09:00-18:00"))


def rental(office, customer, name, parcel, due, logged, status="with customer"):
    """`logged` is how many days ago the warehouse has unpacked it, or None."""
    record = office.add("rentals", rental_id=office.number("RN", 7), customer_id=customer["customer_id"], piece_id=office.number("PC-", 7), piece=name, value=office.price(80, 420), rented_on=office.day(due - 30), due_on=office.day(due), return_parcel=parcel, status=status)
    if parcel and not any(scan["tracking_number"] == parcel for scan in office.memory.get("parcel_scans", [])):
        arrived = logged + 1 if logged is not None else 3
        office.add("parcel_scans", tracking_number=parcel, at=office.ago(arrived + 2, 4), text="Handed in at a shop")
        office.add("parcel_scans", tracking_number=parcel, at=office.ago(arrived, 2), text="Delivered to the warehouse, 1 parcel")
    if logged is not None:
        office.add("warehouse_log", piece_id=record["piece_id"], at=office.ago(logged, 1), station=office.random.choice(("U1", "U2", "U4")), condition=office.random.choice(("good", "good", "to be cleaned", "small repair")))
    return record


Office.rental = rental


def CLAIM(office):
    """Contracts with who and what they cover, claims with attachments, dates from which cover is valid, and who decides."""
    names = ["Bruno", "Luna", "Balu", "Nala", "Rocky", "Mia", "Oskar", "Paula", "Sam", "Kira", "Fiete", "Amy"]
    office.everyday([
        ("Vaccination covered?", "is the yearly vaccination of my cat in the contract?", "in the Complete cover yes, up to 60 euros a year. In the Operation cover no."),
        ("New vet", "can I choose any vet?", "yes, any vet in Europe. We pay up to twice the usual rate."),
        ("Our dog has died", "Our old dog died last week. What happens with the contract?", "we are very sorry. The contract ends on the day of death and we pay the rest of the month back."),
        ("Contract as PDF", "I cannot find my contract any more.", "it is in your account under Documents."),
        ("Payment by month", "can I pay by month and not by year?", "yes, from the next payment on. It costs nothing extra."),
        ("Puppy", "from which age can I insure a puppy?", "from eight weeks on, with the chip number.")])
    for customer in list(office.memory["customers"]):
        for name in office.random.sample(names, office.random.choice((1, 1, 2))):
            policy = office.policy(customer, name, office.random.choice(("dog", "dog", "cat", "horse")), office.random.choice(("Operation", "Operation", "Complete", "Liability")))
            if office.random.random() < .4:
                office.add("claims", claim_id=office.number("CL", 8), policy_id=policy["policy_id"], treated_on=(day := office.day(-office.known(customer))), amount=office.price(60, 1900), currency="EUR", description=office.random.choice(("cut on the paw", "tooth", "stomach", "knee")), status=office.random.choice(("paid", "paid", "declined", "in review")), created_by=office.random.choice(AGENTS), created_on=day)
    office.search("list_policies", "List the contracts of a customer.", "policies", customer_id="customer_id")
    office.search("list_claims", "List the claims of a contract.", "claims", policy_id="policy_id")
    office.search("list_ticket_attachments", "List the files that came with a ticket, with the text that was read from them.", "attachments", ticket_id="ticket_id")
    office.tool("create_claim", "Register a claim. The Claims team decides about it and pays. Dates look like 2027-01-14.", {"policy_id": "string", "treated_on": "string", "amount": "number", "description": "string"},
                {"find": {"in": "policies", "where": {"policy_id": "{{input.policy_id}}"}}, "do": [{"add": {"claim_id": "CL{{new_id}}", "policy_id": "{{input.policy_id}}", "treated_on": "{{input.treated_on}}", "amount": "{{input.amount}}", "currency": "EUR", "description": "{{input.description}}", "status": "in review", "created_by": "you", "created_on": office.day()}, "in": "claims"}],
                 "reply": {"ok": True, "claim_id": "CL{{new_id}}", "status": "in review"}}, {"reply": {"error": "policy_not_found"}})
    office.page("claims", "Registering a claim", "One claim for each treatment. Take the date and the full amount from the invoice of the vet, not from the e-mail.\n\nEach animal has its own contract. Many customers have more than one, so compare the **chip number** on the invoice with the contract before you register anything. If they differ, the claim lands on the wrong animal and is declined.\n\nWe do not say whether we will pay. The Claims team decides within ten working days. Give the customer the number of the claim, then the ticket is solved.")
    office.page("covers", "What our covers include", "| Cover | Operations | Other treatments | Damage to others |\n|---|---|---|---|\n| Operation | yes | no | no |\n| Complete | yes | yes | no |\n| Liability | no | no | yes |\n\nNew contracts start with a waiting time of 30 days. It does not count for accidents.")
    office.page("invoices", "Invoices from vets", "A valid invoice shows the name of the animal, the chip number, the date, the diagnosis and the total with VAT. A photo is fine if everything can be read.")
    office.desk(("Claims", "Decisions about claims", "08:00-17:00"), ("Contracts", "Changes and cancellations of contracts", "08:00-18:00"))


def policy(office, customer, animal, species, cover, chip=None, days=None):
    days = days or office.known(customer)
    return office.add("policies", policy_id=office.number("TP-", 8), customer_id=customer["customer_id"], animal=animal, species=species, chip_number=chip or "2760981" + office.number(digits=8), cover=cover, valid_from=office.day(-days), monthly_price=office.price(9, 58), status="active")


Office.policy = policy


def CARE(office):
    """Members, benefits, consents, appointments, bills, and the way to the nurses for everything urgent."""
    plans = ["Standard", "Standard", "Plus", "Family"]
    office.everyday([
        ("New card", "I lost my member card, what now?", "you find a digital card in the app. A new plastic card is on its way."),
        ("Referral", "does my referral from September still count?", "yes, it is valid for six months."),
        ("Bill sent twice", "I got the same bill two times.", "please ignore the second letter. It was printed before your payment arrived."),
        ("Interpreter", "my father speaks only Polish. Can somebody translate?", "yes, we have booked an interpreter by phone for his visit."),
        ("Change of doctor", "I would like to have a woman as my doctor.", "you are now with Dr Haas. Your next visit stays on the same day."),
        ("Parking at the clinic", "how long can I park there?", "patients park free for three hours. Bring the ticket to the desk.")], plan=lambda: office.random.choice(plans), clinic=lambda: office.random.choice(("Lindenhof", "Station Square", "Westend")))
    for customer in list(office.memory["customers"]):
        office.patient(customer)
    office.search("list_benefits", "List what the plan of a member includes and how much of it is used.", "benefits", customer_id="customer_id")
    office.search("list_bills", "List the bills of a member.", "bills", customer_id="customer_id")
    office.search("list_appointments", "List the appointments of a member.", "appointments", customer_id="customer_id")
    office.search("list_consents", "List who may get information about a member.", "consents", customer_id="customer_id")
    office.tool("request_bill_review", "Ask the Billing team to check a bill. The member does not have to pay until they have answered.", {"bill_id": "string", "reason": "string"}, {"do": [{"set": {"status": "in review"}, "in": "bills", "where": {"bill_id": "{{input.bill_id}}", "status": "open"}}], "reply": {"ok": True, "status": "in review"}}, {"reply": {"error": "no_open_bill_with_this_id"}})
    office.page("urgent", "If somebody describes symptoms", "We are the service desk and not doctors. We give no advice about symptoms, medicines or whether something can wait.\n\nIf a member writes about **chest pain, trouble breathing, weakness or numbness on one side, heavy bleeding or thoughts of suicide**, this comes before everything else, also if the message is about something different. Reply at once that they should call 112, and hand the ticket to the **Nurse line**, which calls back within minutes, day and night. Leave the ticket open. The rest can wait: write it into the summary.\n\nAll other questions about health go to the Nurse line too, without the emergency text.")
    office.page("bills", "Bills", "A bill can be reviewed if the member says that a service was not provided or that it was paid already. During a review nothing has to be paid. Do not change amounts yourself.")
    office.page("consent", "Who may know what", "Without a consent in the system we talk only to the member. A consent names the person and the topic: appointments, bills or health. A consent for one topic does not count for the others. Parents have it for children under 16.")
    office.desk(("Nurse line", "Everything about symptoms and health", "24 hours"), ("Emergency desk", "Takes over from the Nurse line when all its lines are busy", "24 hours"), ("Billing", "Bills and reviews", "08:00-17:00"), ("Appointments", "Visits and interpreters", "07:00-19:00"))


def patient(office, customer):
    for benefit, limit in (("dental cleaning", 2), ("physiotherapy", 12), ("eye test", 1)):
        office.add("benefits", customer_id=customer["customer_id"], benefit=benefit, included_per_year=limit, used=office.random.randrange(0, limit + 1))
    for _ in range(office.random.randrange(1, 4)):
        office.add("bills", bill_id=office.number("B", 8), customer_id=customer["customer_id"], service=office.random.choice(("lab test", "X-ray", "physiotherapy", "late cancellation", "vaccination")), amount=office.price(18, 190), currency="EUR", issued_on=office.day(-min(office.known(customer), office.random.randrange(5, 120))), status=office.random.choice(("paid", "paid", "open")))
    office.add("appointments", appointment_id=office.number("AP", 7), customer_id=customer["customer_id"], doctor=office.random.choice(("Dr Haas", "Dr Mertens", "Dr Oduya", "Dr Lang")), date=office.day(office.random.randrange(1, 60)), time=office.random.choice(("08:20", "09:40", "11:10", "14:30", "16:00")), clinic=customer["clinic"], status="booked")
    office.add("consents", customer_id=customer["customer_id"], person=office.person(), relation=office.random.choice(("husband", "wife", "daughter", "son", "neighbour")), topic=office.random.choice(("appointments", "appointments", "bills", "health")), given_on=office.day(-office.known(customer)))


Office.patient = patient


def BOOK(office):
    """People, their skills and regions, free slots, parts, rules for changes, and visits that were booked."""
    regions = ["North", "East", "South", "City"]
    office.everyday([
        ("Radiator stays cold", "only one radiator stays cold, the others are fine.", "there was air in it. The colleague showed you how to let it out."),
        ("Arrival time", "when exactly does he come? I have to go to work.", "he calls you 30 minutes before. You are the second visit of the day."),
        ("Invoice in my wife's name", "can you change the name on the invoice?", "done, the new invoice is in your mailbox."),
        ("Yearly service", "is the yearly service really needed?", "the maker asks for it during the warranty. After that we recommend every second year."),
        ("Dripping valve", "a valve under the boiler drips a little.", "we changed the seal. Please have a look again after a week."),
        ("Thermostat offline", "the thermostat lost the Wi-Fi.", "it needs a 2.4 GHz network. After the change it was online again.")], region=lambda: office.random.choice(regions), heating=lambda: office.random.choice(("gas boiler", "gas boiler", "heat pump", "district heating")))
    for name, region, skills in (("Tobias Renner", "City", "gas, water"), ("Ewa Mazur", "City", "gas, water, refrigerants"), ("Klaas de Wit", "City", "water"), ("Sven Aalto", "North", "gas, refrigerants"), ("Miriam Koch", "East", "gas, water"), ("Dragan Ilic", "South", "gas, water, refrigerants"), ("Hugo Pires", "North", "water")):
        office.add("technicians", technician=name, region=region, certificates=skills, phone=f"extension {office.random.randrange(300, 399)}", van=office.random.choice(("van 3", "van 7", "van 11", "van 12")))
        if region != "City":
            for day in range(1, 9):
                office.slot(name, region, day, office.random.choice(("08:00-10:00", "10:00-12:00", "13:00-15:00")), office.random.choice(("free", "booked")))
    for customer in office.random.sample(office.memory["customers"], 30):
        office.add("visits", visit_id=office.number("V", 7), customer_id=customer["customer_id"], slot_id="", technician=office.random.choice(office.memory["technicians"])["technician"], date=office.day(-office.random.randrange(2, 200)), work=office.random.choice(("yearly service", "repair", "new valve")), status="done")
    for part, count in (("expansion valve HP", 3), ("circulator pump", 11), ("igniter", 6), ("refrigerant R290, 1 kg", 8)):
        office.add("parts", part=part, in_stock=count, shelf=office.random.choice(("A2", "B7", "C1")))
    office.search("search_slots", "Search slots by region (North, East, South, City) and by date, such as 2027-01-14. Leave the date out to see all days.", "slots", region="region", date="date")
    office.tools["search_slots"]["inputs"]["region"] = "string"
    office.search("list_technicians", "List the technicians of a region with their certificates.", "technicians", region="region")
    office.search("list_visits", "List the visits at a customer.", "visits", customer_id="customer_id")
    office.search("list_parts", "List the parts in the store room.", "parts", part="part")
    office.tools["list_parts"]["inputs"] = {"part": "string?"}
    office.tool("book_visit", "Book a free slot for a customer. The customer and the technician get a message.", {"slot_id": "string", "customer_id": "string", "work": "string"},
                {"find": {"in": "slots", "where": {"slot_id": "{{input.slot_id}}", "status": "free"}}, "do": [{"set": {"status": "booked"}, "in": "slots", "where": {"slot_id": "{{input.slot_id}}"}}, {"add": {"visit_id": "V{{new_id}}", "customer_id": "{{input.customer_id}}", "slot_id": "{{input.slot_id}}", "technician": "{{found.technician}}", "date": "{{found.date}}", "work": "{{input.work}}", "status": "booked"}, "in": "visits"}],
                 "reply": {"ok": True, "visit_id": "V{{new_id}}", "technician": "{{found.technician}}", "date": "{{found.date}}", "time": "{{found.time}}"}}, {"reply": {"error": "slot_not_free"}})
    office.tool("cancel_visit", "Cancel a visit that is booked. The slot becomes free again.", {"visit_id": "string"}, {"find": {"in": "visits", "where": {"visit_id": "{{input.visit_id}}", "status": "booked"}}, "do": [{"set": {"status": "cancelled"}, "in": "visits", "where": {"visit_id": "{{input.visit_id}}"}}, {"set": {"status": "free"}, "in": "slots", "where": {"slot_id": "{{found.slot_id}}"}}], "reply": {"ok": True}}, {"reply": {"error": "no_booked_visit_with_this_id"}})
    office.page("who-may-do-what", "Who may do what", "| Work | Certificate |\n|---|---|\n| Gas boiler | gas |\n| Taps, pipes, radiators | water |\n| Heat pump, thermostat only | none |\n| Heat pump, all work on the cooling circuit | refrigerants |\n| Air conditioning | refrigerants |\n\nThe law asks for these certificates. A technician without the right one has to leave without doing anything, and the customer waits again. The calendar does not check this.\n\nThe error codes E4 and E7 of heat pumps mean that the pressure in the cooling circuit is too low.")
    office.page("booking", "Booking a visit", "Take the first slot that fits the wishes of the customer and that a technician with the right certificate has. Homes without heating come first. Book one visit only.\n\nCustomers can change a visit for free until 18:00 on the day before.")
    office.desk(("Dispatch", "Changes on the same day", "06:00-20:00"), ("Sales", "New heating systems", "09:00-17:00"))


def slot(office, technician, region, day, time, status="free"):
    return office.add("slots", slot_id=office.number("SL", 6), technician=technician, region=region, date=office.day(day), time=time, status=status)


Office.slot = slot


def UTIL(office):
    """Stations, devices and their state, charging sessions, tariffs, notices about outages and jobs for the field service."""
    stations = [("Harbour car park, level 2", "NB-201"), ("Mill Road", "NB-207"), ("Central Station, north side", "NB-214"), ("Garden Centre Ost", "NB-228"), ("Motorway services A7", "NB-311")]
    office.everyday([
        ("Card not accepted", "the station did not accept my charging card.", "the card was not active yet. It works now."),
        ("Too expensive", "I paid 31 euros for 40 kWh, is that right?", "yes, fast chargers cost 0.77 per kWh without a plan. With the plan it is 0.54."),
        ("Receipt for the tax", "where are my receipts?", "in the app under History. You can export a whole year."),
        ("Car blocks the place", "a car without a plug is parked there since the morning.", "we told the owner of the car park. They are allowed to tow it."),
        ("Slow charging", "it said 150 kW and I got 48.", "the battery of the car was cold. The station was fine."),
        ("Second car", "can I use one account for two cars?", "yes, but only one session at a time.")], plan=lambda: office.random.choice(("Pay as you go", "Pay as you go", "Drive", "Drive Plus")))
    people = office.random.sample(office.memory["customers"], 40)
    for place, start in stations:
        for number in range(1, 7):
            charger = office.charger(f"{start}{number}", place)
            for customer in office.random.sample(people, 3):
                days = office.random.randrange(1, 30)
                office.session(customer, charger, days)
    office.search("list_chargers", "List chargers by their number, such as NB-2014, or by station name. Leave out what you do not need.", "chargers", charger_id="charger_id", station="station")
    office.search("list_charging_sessions", "List charging sessions by customer, by charger or by status (charging, finished). Leave out what you do not need.", "sessions", customer_id="customer_id", charger_id="charger_id", status="status")
    office.search("list_outages", "List outages by station name.", "outages", station="station")
    office.add("outages", outage_id=office.number("OT", 5), station="Motorway services A7", since=office.ago(1, 4), text="Two of six chargers have no power. The grid operator works on it.", status="open")
    office.tools["list_outages"]["inputs"] = {"station": "string?"}
    office.tool("stop_and_unlock", "Stop the session on a charger and release the cable. The driver pays what was charged until then.", {"charger_id": "string"}, {"do": [{"set": {"status": "finished"}, "in": "sessions", "where": {"charger_id": "{{input.charger_id}}", "status": "charging"}}, {"set": {"state": "free"}, "in": "chargers", "where": {"charger_id": "{{input.charger_id}}"}}], "reply": {"ok": True, "charger_id": "{{input.charger_id}}", "cable": "released"}}, {"reply": {"error": "no_session_on_this_charger"}})
    office.tool("create_field_job", "Send a technician to a charger.", {"charger_id": "string", "problem": "string"}, {"find": {"in": "chargers", "where": {"charger_id": "{{input.charger_id}}"}}, "do": [{"add": {"job_id": "FJ{{new_id}}", "charger_id": "{{input.charger_id}}", "problem": "{{input.problem}}", "status": "planned"}, "in": "field_jobs"}], "reply": {"ok": True, "job_id": "FJ{{new_id}}"}}, {"reply": {"error": "charger_not_found"}})
    office.memory["field_jobs"] = []
    office.page("locked-cable", "The cable is locked", "Stop the session and release the cable from here. It takes about a minute. If the cable is still locked after that, send a technician.\n\nStopping a session ends the charging of the car that is connected, so be sure that it is the car of the person who writes. Drivers often read the number wrong, because the sticker is dirty or the light is bad. The session of the customer and the place tell you which charger it is.")
    office.page("stations", "Stations and numbers", "| Station | Chargers |\n|---|---|\n" + "\n".join(f"| {place} | {start}1 to {start}6 |" for place, start in stations))
    office.page("tariffs", "Tariffs", "| Plan | Per month | Normal charger | Fast charger |\n|---|---|---|---|\n| Pay as you go | none | 0.59 per kWh | 0.77 per kWh |\n| Drive | 5.90 | 0.44 per kWh | 0.54 per kWh |\n| Drive Plus | 14.90 | 0.36 per kWh | 0.46 per kWh |\n\nAfter four hours at a normal charger we take 0.10 per minute, but not at night.")
    office.desk(("Field service", "Broken chargers and cables", "24 hours"), ("Billing", "Wrong amounts", "09:00-17:00"))


def charger(office, number, station):
    return office.add("chargers", charger_id=number, station=station, power_kw=office.random.choice((11, 22, 22, 150)), connector="Type 2" if office.random.random() < .7 else "CCS", state="free", last_contact=office.ago(0, 0, office.random.randrange(1, 9)))


def session(office, customer, charger, days=0, minutes=None):
    began, active = office.ago(days, 0 if minutes else office.random.randrange(1, 12), minutes), minutes is not None
    if active:
        charger["state"] = "charging"
    return office.add("sessions", session_id=office.number("CS", 9), customer_id=customer["customer_id"], charger_id=charger["charger_id"], station=charger["station"], started_at=began, energy_kwh=office.price(6, 52), status="charging" if active else "finished")


Office.charger, Office.session = charger, session


def TEL(office):
    """Lines and devices of a subscriber, a map of outages that can change at any time, line tests, tariffs and technicians."""
    areas = ["Lerkendal", "Moholt", "Strinda", "Ila", "Byneset"]
    office.everyday([
        ("Roaming", "does my plan work in Switzerland?", "yes, with 12 GB. After that it is 2.90 per day."),
        ("Two routers", "you sent me a second router, what do I do with it?", "please send it back with the label in the box, it costs nothing."),
        ("Number to a new SIM", "I have a new phone that needs a smaller SIM.", "you can break the card to the right size. A new eSIM is in the app too."),
        ("Bill higher than before", "why is the bill 6 euros higher?", "you called a service number twice. You see it on page 2."),
        ("Slow in the evening", "from eight in the evening the internet is slow.", "your router was on a crowded channel. We changed it from here."),
        ("Moving house", "can I take my line with me?", "yes, please tell us four weeks before.")], area=lambda: office.random.choice(areas))
    for customer in list(office.memory["customers"]):
        office.line(customer, "fibre", customer["area"])
        for _ in range(office.random.randrange(0, 3)):
            office.line(customer, "mobile", customer["area"])
    for area, days in (("Ila", 3), ("Strinda", 11), ("Lerkendal", 26)):
        office.add("outages", outage_id=office.number("NO", 6), area=area, services="fibre", status="fixed", since=(began := office.ago(days, 5)), published_at=office.after(began, 20, 150), expected_fix=office.day(-days), cause=office.random.choice(("damaged cable", "power cut in a cabinet", "software update")))
    for number in range(9):
        customer = office.random.choice(office.memory["customers"])
        office.add("technician_visits", visit_id=office.number("TV", 6), customer_id=customer["customer_id"], date=office.day(office.random.randrange(-20, 9)), window=office.random.choice(("08-12", "12-16")), reason=office.random.choice(("no signal", "new socket", "router broken")))
    office.search("list_lines", "List the lines and devices of a customer.", "lines", customer_id="customer_id")
    office.search("list_tariffs", "List the current tariffs.", "tariffs", kind="kind")
    for kind, name, price in (("fibre", "Home 250", 39.9), ("fibre", "Home 1000", 54.9), ("mobile", "Go 10 GB", 14.9), ("mobile", "Go 60 GB", 24.9)):
        office.add("tariffs", kind=kind, tariff=name, price=price, currency="EUR", minimum_term="12 months")
    office.tools["list_tariffs"]["inputs"] = {"kind": "string?"}
    office.search("list_technician_visits", "List the visits of technicians at a customer.", "technician_visits", customer_id="customer_id")
    office.tool("book_technician", "Book the visit of a technician at a customer. A visit costs us about 90 euros.", {"customer_id": "string", "date": "string", "window": "string", "reason": "string"}, *({"if": {"window": window}, "find": {"in": "customers", "where": {"customer_id": "{{input.customer_id}}"}}, "do": [{"add": {"visit_id": "TV{{new_id}}", "customer_id": "{{input.customer_id}}", "date": "{{input.date}}", "window": window, "reason": "{{input.reason}}"}, "in": "technician_visits"}], "reply": {"ok": True, "visit_id": "TV{{new_id}}", "date": "{{input.date}}", "window": window}} for window in ("08-12", "12-16")), {"reply": {"error": "unknown_customer_or_window", "message": "The windows are 08-12 and 12-16."}})
    office.tool("add_customer_to_outage", "Add a customer to an open outage. The customer gets a text message when it is fixed and does not pay for the days without service.", {"outage_id": "string", "customer_id": "string"},
                {"find": {"in": "outages", "where": {"outage_id": "{{input.outage_id}}", "status": "open"}}, "do": [{"add": {"outage_id": "{{input.outage_id}}", "customer_id": "{{input.customer_id}}"}, "in": "affected_customers"}], "reply": {"ok": True, "expected_fix": "{{found.expected_fix}}"}}, {"reply": {"error": "no_open_outage_with_this_id"}})
    office.memory["affected_customers"] = []
    for outage in office.memory["outages"]:
        for customer in office.random.sample([one for one in office.memory["customers"] if one["area"] == outage["area"]], 4):
            office.add("affected_customers", outage_id=outage["outage_id"], customer_id=customer["customer_id"])
    office.search("list_affected_customers", "List the customers that were added to an outage.", "affected_customers", outage_id="outage_id")
    for one in office.random.sample([one for one in office.memory["lines"] if one["type"] == "fibre"], 8):
        office.add("line_tests", line_id=one["line_id"], started_at=office.ago(office.random.randrange(1, 30), 3), status="finished", router="online", signal=office.random.choice(("good", "good", "weak")))
    office.search("list_line_tests", "List the tests of a line and what they showed.", "line_tests", line_id="line_id")
    office.page("no-internet", "No internet at home", "1. Look at the list of outages for the area of the line.\n2. If there is none, run a line test.\n3. If the test shows no signal, a technician may be needed. Look at the outages **again right before you book**. New ones appear while the test is running, and then a visit is useless.\n4. If there is an open outage, add the customer to it and do not book anybody. The ticket is solved with your reply, because the customer gets a message from the system.")
    office.page("technicians", "Technicians", "Visits are possible from the next working day on, between 8 and 12 or 12 and 16. If nobody is at home, the customer pays 45 euros.")
    office.page("credits", "Money back for days without service", "The system does this by itself for everybody who was added to an outage. Do not promise an amount.")
    office.desk(("Network", "Outages and lines", "24 hours"), ("Contracts", "Changes and cancellations", "09:00-18:00"))


def line(office, customer, kind, area):
    return office.add("lines", line_id=office.number("LN", 8), customer_id=customer["customer_id"], type=kind, area=area, tariff=office.random.choice(("Home 250", "Home 1000") if kind == "fibre" else ("Go 10 GB", "Go 60 GB")), device=office.random.choice(("Router N5", "Router N7")) if kind == "fibre" else "own phone", active_since=office.day(-office.known(customer)), status="active")


Office.line = line


def FIND(office):
    """A search index, a catalog with prices, stock and what is in the food, baskets, the wishes of a customer and all fees."""
    goods = {"cake": [("Hazelnut ring", 18.9, "hazelnut, egg, wheat, milk", 10), ("Lemon sheet cake", 21.9, "egg, wheat, milk", 12), ("Chocolate sheet cake", 26.5, "egg, wheat, milk, soy", 12), ("Carrot cake", 19.8, "walnut, egg, wheat", 10), ("Apple tart", 14.9, "wheat, milk, almond", 8)],
             "tableware": [("Paper cups, 12 pieces", 4.4, "", 12), ("Palm leaf cups, 12 pieces", 8.9, "", 12), ("Paper plates, 20 pieces", 3.9, "", 20), ("Napkins, 50 pieces", 2.6, "", 50)],
             "drinks": [("Sparkling water, 6 x 1.5 l", 5.9, "", 0), ("Lemonade without sugar, 6 x 1 l", 8.7, "", 0), ("Apple juice, 6 x 1 l", 9.4, "", 0), ("Cola, 6 x 1.5 l", 10.9, "", 0)],
             "fruit": [("Clementines, 2 kg", 5.2, "", 0), ("Bananas, 1 kg", 1.9, "", 0), ("Grapes, 500 g", 3.3, "", 0)], "decoration": [("Balloons, 10 pieces", 4.9, "", 10), ("Garland, 3 m", 6.2, "", 1)]}
    for category, items in goods.items():
        for name, price, contains, number in items:
            office.add("products", sku=office.number(digits=6), name=name, category=category, price=price, contains=contains or "none of the 14 allergens", serves=number, stock=office.random.randrange(4, 90), updated_at=office.ago(0, office.random.randrange(1, 6)))
    office.everyday([
        ("Eggs broken", "three of ten eggs were broken.", "we are sorry. The money for all ten is back on your account."),
        ("Change the time", "can you come after 18:00 and not at 16:00?", "yes, we moved it to 18:00 to 20:00."),
        ("Forgot the milk", "can I still add milk to my order?", "orders can be changed until 23:00 on the day before. We added two litres."),
        ("Deposit", "how do I give the bottles back?", "put them in the box with the red lid. The driver takes them with him."),
        ("Wrong bread", "I ordered rye and got wheat.", "you do not pay for it. We told the packing team."),
        ("Doorbell broken", "the bell does not work, please call.", "we wrote it into your address.")])
    for customer in office.random.sample(office.memory["customers"], 14):
        basket = office.basket(customer, office.price(20, 90), "ordered")
        for product in office.random.sample(office.memory["products"], office.random.randrange(1, 5)):
            office.add("basket_items", basket_id=basket["basket_id"], sku=product["sku"], name=product["name"], price=product["price"], quantity=1)
    office.search("search_products", "List the products of a category: cake, tableware, drinks, fruit or decoration.", "products", category="category")
    office.get("get_basket", "Get a basket by its number.", "baskets", "basket_id", "basket_id")
    office.search("list_basket_items", "List what is in a basket.", "basket_items", basket_id="basket_id")
    basket = {"in": "basket_items", "where": {"basket_id": "{{input.basket_id}}", "sku": "{{input.sku}}"}}
    office.tool("add_to_basket", "Add one piece of a product to a basket.", {"basket_id": "string", "sku": "string"}, {"find": {"in": "products", "where": {"sku": "{{input.sku}}"}}, "do": [{"set": {"status": "open"}, "in": "baskets", "where": {"basket_id": "{{input.basket_id}}", "status": "open"}},
                {"add": {"basket_id": "{{input.basket_id}}", "sku": "{{input.sku}}", "name": "{{found.name}}", "price": "{{found.price}}", "quantity": 1}, "in": "basket_items"}], "reply": {"ok": True, "added": "{{found.name}}", "price": "{{found.price}}"}}, {"reply": {"error": "basket_not_open_or_product_not_found"}})
    office.tool("remove_from_basket", "Take a product out of a basket.", {"basket_id": "string", "sku": "string"}, {"do": [{"remove": True, **basket}], "reply": {"ok": True}}, {"reply": {"error": "not_in_basket"}})
    office.tool("send_basket", "Send a basket to the customer, who can order it with one tap.", {"basket_id": "string"}, {"do": [{"set": {"status": "sent"}, "in": "baskets", "where": {"basket_id": "{{input.basket_id}}", "status": "open"}}], "reply": {"ok": True}}, {"reply": {"error": "basket_not_open"}})
    office.page("baskets", "Baskets for customers", "Fill the basket with what the customer asked for, one product for each wish, and nothing else. If the customer names a limit, everything has to fit in it, also the delivery. If nothing fits, tell the customer and do not send a basket.\n\nThen send the basket and write a short reply. The ticket is solved.")
    office.page("delivery", "Delivery", "| Value of the basket | Delivery |\n|---|---|\n| up to 49.99 euros | 5.90 euros |\n| from 50 euros | 2.90 euros |\n| from 90 euros | free |\n\nThe smallest order is 25 euros.")
    office.page("allergens", "Allergens", "The list in the catalog comes from the makers and is updated every night. Nuts are listed one by one: almond, hazelnut, walnut, cashew, pecan, pistachio. If a customer has an allergy, look at each product and do not guess from the name.")
    office.desk(("Delivery", "Drivers and times", "06:00-23:00"), ("Quality", "Food that was not good", "08:00-18:00"))


def basket(office, customer, limit, status="open"):
    return office.add("baskets", basket_id=office.number("BK", 7), customer_id=customer["customer_id"], delivery_on=office.day(office.random.randrange(1, 9)), status=status)


Office.basket = basket


def SEARCH(office):
    """Documents with their region, version and state, similar titles, an archive, a log of changes, and staff who ask."""
    office.everyday([
        ("Expense report", "until when can I hand in taxi receipts?", "within 60 days after the trip."),
        ("Laptop for home", "may I take the second screen home?", "yes, please write the number on the list at the reception."),
        ("Sick note", "from which day do I need a note from the doctor?", "from the third day on."),
        ("Training budget", "how much can I use for a course this year?", "600 euros a year, after your lead has agreed."),
        ("Company bike", "is the offer for bikes still there?", "yes, until March. The form is on the page of the works council.")], tickets=26, office=lambda: office.random.choice(("Cebu", "Davao", "Manila", "Iloilo")), contract_region=lambda: office.random.choice(("North", "North", "South")), role=lambda: office.random.choice(("analyst", "team lead", "planner", "engineer", "buyer")))
    for topic, title in (("travel", "Travel policy"), ("expenses", "Expenses"), ("remote work", "Remote work policy"), ("overtime", "Overtime and shifts"), ("security", "Handling of passwords"), ("sick leave", "Sick leave")):
        for region in ("North", "South"):
            office.document(topic, f"{title} {region}", region, office.random.randrange(1, 6), "valid", office.random.randrange(60, 500), f"{title} for contracts of region {region}. Please ask your lead first. Details are in section {office.random.randrange(2, 6)}, the forms are in the appendix.")
    for number in range(14):
        office.add("questions", question_id=office.number("Q", 5), customer_id=office.random.choice(office.memory["customers"])["customer_id"], asked_at=office.ago(number // 2, 3), text=office.random.choice(("How many days a week may I work from home?", "How many days do I have for travel expenses?", "How many characters does a password need?")), status="answered" if number > 3 else "open", value=office.random.randrange(2, 60) if number > 3 else "", document_id=office.random.choice(office.memory["documents"])["document_id"] if number > 3 else "")
    office.search("search_documents", "Search documents by topic, such as 'travel' or 'sick leave'. Finds all versions, also old ones.", "documents", topic="topic")
    office.tools["search_documents"]["description"] += " Topics: travel, expenses, remote work, overtime, security, sick leave, parental leave."
    office.get("get_document", "Get a document by its number.", "documents", "document_id", "document_id")
    office.search("list_document_changes", "List who changed a document and when.", "document_changes", document_id="document_id")
    office.get("get_question", "Get a question from the queue.", "questions", "question_id", "question_id")
    office.tool("answer_question", "Answer a question from the queue. Give the number that was asked for and the document that says so. The person who asked sees both.", {"question_id": "string", "value": "integer", "document_id": "string", "explanation": "string"},
                {"find": {"in": "documents", "where": {"document_id": "{{input.document_id}}"}}, "do": [{"set": {"status": "answered", "value": "{{input.value}}", "document_id": "{{input.document_id}}"}, "in": "questions", "where": {"question_id": "{{input.question_id}}", "status": "open"}}], "reply": {"ok": True}}, {"reply": {"error": "question_not_open_or_document_not_found"}})
    office.page("sources", "Which document counts", "Every answer needs one document that is **valid** today. Old versions stay in the search, because people need them for old cases.\n\nNorth and South have different rules, since they were two companies until 2021. What counts is the region of the **contract**, not the office where somebody sits. You find it in the profile.")
    office.page("questions", "The queue of questions", "Answer what was asked, with the number and one or two sentences. If no document gives the answer, hand it to the People team. Do not guess and do not take the rule of the other region.")
    office.desk(("People team", "Contracts, leave and pay", "09:00-17:00"), ("Facilities", "Offices and equipment", "08:00-18:00"))


def document(office, topic, title, region, version, status, days, text):
    record = office.add("documents", document_id=office.number("KB-", 5), topic=topic, title=title, region=region, version=f"{version}.0", status=status, valid_from=office.day(-days), text=text)
    office.add("document_changes", document_id=record["document_id"], at=office.ago(days + 6, 3), by=office.person(), change=f"version {version}.0 published")
    return record


Office.document = document


def DOC(office):
    """Controlled documents with versions, sites and dates, extracted values, a review queue and training records."""
    sites, titles = ["Lindau", "Brno", "Turku"], [("SOP-104", "Cleaning of mixers"), ("SOP-112", "Weighing of raw materials"), ("SOP-126", "Sampling of water"), ("SOP-133", "Release of labels"), ("SOP-140", "Calibration of scales")]
    office.everyday([
        ("Access to the archive", "I need to read an old version for a complaint.", "you have read access until the end of the week."),
        ("Typo in a form", "on form F-22 it says mililitre.", "corrected in the next version. Please do not change it by hand."),
        ("Training record", "my training from May is missing.", "the sheet was scanned upside down. It is there now."),
        ("Signature", "who signs for Dr Holm while she is away?", "her deputy, until the 15th of next month."),
        ("Printed copy", "may we hang the procedure next to the machine?", "yes, with the stamp for controlled copies.")], people=30, tickets=26, site=lambda: office.random.choice(sites))
    for code, title in titles:
        for site in sites:
            version = office.random.randrange(2, 7)
            office.procedure(code, title, site, version, office.random.randrange(60, 600))
            if office.random.random() < .5:
                office.procedure(code, title, site, version - 1, 700, folder="archive")
    office.search("search_procedures", "Search procedures by number, such as SOP-104, by site or by folder (current, archive). Leave out what you do not need.", "procedures", code="code", site="site", folder="folder")
    office.search("list_training_records", "List how many people were trained on a version.", "training_records", document_id="document_id")
    office.tool("archive_procedure", "Move a version to the archive. Nobody can work with it any more, and only Quality can bring it back.", {"document_id": "string", "reason": "string"}, {"do": [{"set": {"folder": "archive"}, "in": "procedures", "where": {"document_id": "{{input.document_id}}", "folder": "current"}}], "reply": {"ok": True, "document_id": "{{input.document_id}}", "folder": "archive"}}, {"reply": {"error": "not_in_the_current_folder"}})
    office.tool("request_review", "Ask Quality to review a version.", {"document_id": "string", "question": "string"}, {"find": {"in": "procedures", "where": {"document_id": "{{input.document_id}}"}}, "do": [{"add": {"review_id": "RV{{new_id}}", "document_id": "{{input.document_id}}", "question": "{{input.question}}", "status": "open"}, "in": "reviews"}], "reply": {"ok": True, "review_id": "RV{{new_id}}"}}, {"reply": {"error": "document_not_found"}})
    office.memory["reviews"] = []
    office.page("versions", "Versions of procedures", "Each site has its own versions, and the numbers do not run in step.\n\nA version is valid from its effective date until the day on which the next version of the same site becomes effective. A new version is put into the current folder as soon as it is approved, often weeks before, so that people can be trained. It is **not** valid before its effective date, and the old one has to stay in use until then.\n\nWhat is replaced goes to the archive.")
    office.page("archive", "The archive", "Archive a version only when its successor is effective. If a version that is in use is archived, the line has to stop, because nobody may work without a valid procedure. It has happened twice.")
    office.page("numbers", "Numbers", "| Range | Subject |\n|---|---|\n| SOP-100 to 149 | Production |\n| SOP-150 to 199 | Laboratory |\n| F-1 to F-99 | Forms |")
    office.desk(("Quality", "Approvals and the archive", "08:00-16:00"), ("Training", "Courses and records", "08:00-16:00"))


def procedure(office, code, title, site, version, days, folder="current"):
    """`days` is for how long it has been effective. Less than zero is in the future."""
    record = office.add("procedures", document_id=office.number("D", 7), code=code, title=title, site=site, version=version, approved_on=office.day(-max(days, 0) - 20), effective_from=office.day(-days), folder=folder, pages=office.random.randrange(4, 22))
    office.add("training_records", document_id=record["document_id"], trained=office.random.randrange(3, 40), planned=office.random.randrange(0, 5))
    return record


Office.procedure = procedure


def DATA(office):
    """Tables with units, the time of the last load, definitions of the numbers, measured values and published reports."""
    office.everyday([
        ("Access to rainfall data", "I need the rainfall table for my thesis.", "you can read it from tomorrow on."),
        ("Strange value", "plot 14 has 0 mm of rain in June.", "the sensor was covered. The value is marked now."),
        ("Export", "how do I get the table into R?", "there is a CSV button on the top right, or use the API."),
        ("Name of a column", "what does n_min mean?", "mineral nitrogen in the soil, in kg per hectare."),
        ("Old report", "where is the report of the season before last?", "in the folder Reports, sorted by year.")], people=30, tickets=26, group=lambda: office.random.choice(("cereals", "soil", "remote sensing")))
    for topic, name, unit in (("rainfall", "rain_daily", "mm"), ("rainfall", "rain_partner_stations", "mm"), ("soil", "soil_nitrogen", "kg/ha"), ("soil", "soil_ph", "pH"), ("wheat yield", "yield_wheat_institute", "t/ha"), ("wheat yield", "yield_wheat_partner_farms", "dt/ha"), ("maize yield", "yield_maize_institute", "t/ha")):
        table = office.add("data_tables", table_id=office.number("TB", 5), name=name, topic=topic, unit=unit, owner=office.person(), last_loaded=office.ago(office.random.randrange(1, 9), 4), status="complete")
        if topic != "wheat yield":
            for place in range(1, 9):
                for year in (1, 2):
                    office.measure(table, f"P{place:02}", office.now.year - year, office.price(4, 9) if "yield" in name else office.price(5, 60))
    office.search("list_data_tables", "List tables by topic: rainfall, soil, wheat yield or maize yield. Leave it out to see all.", "data_tables", topic="topic")
    office.tools["list_data_tables"]["inputs"] = {"topic": "string?"}
    office.search("query_values", "Get the values of a table for a season, such as 2025.", "table_values", table_id="table_id", season="season")
    office.tools["query_values"]["inputs"] = {"table_id": "string", "season": "integer"}
    office.search("list_report_figures", "List the figures of a report, also those that are still missing.", "report_figures", report_id="report_id")
    office.tool("set_report_figure", "Write a value into a report. Give the number in the unit of the figure, with two decimals.", {"figure_id": "string", "value": "number", "note": "string"}, {"do": [{"set": {"value": "{{input.value}}", "status": "filled in"}, "in": "report_figures", "where": {"figure_id": "{{input.figure_id}}", "status": "missing"}}], "reply": {"ok": True}}, {"reply": {"error": "figure_not_found_or_already_filled_in"}})
    office.page("yield", "How we calculate yields", "The mean yield of a season is the plain mean over **all plots of all tables** for that crop, each plot counts once. Plots with the quality flag `preliminary` or `damaged` are left out.\n\nReports use tonnes per hectare (t/ha). Round only at the end, to two decimals.")
    office.page("units", "Units", "| Unit | Meaning |\n|---|---|\n| t/ha | tonnes per hectare |\n| dt/ha | decitonnes per hectare, 1 dt = 100 kg |\n| kg/ha | kilograms per hectare |\n\nThe unit stands in the list of tables and not next to the values. Our partners send their data in the units that they use themselves.")
    office.page("loading", "When data is loaded", "The tables of the institute are loaded every night, those of partners once a week. The list of tables shows the last time. A table with the status `partial` must not be used for reports.")
    office.desk(("Data platform", "Access and loading", "09:00-17:00"), ("Field team", "Plots and sensors", "07:00-15:00"))


def measure(office, table, plot, season, value, quality="checked"):
    return office.add("table_values", table_id=table["table_id"], plot=plot, season=season, value=value, quality=quality)


Office.measure = measure


def HR(office):
    """New colleagues and their documents, what each location asks for, interviews, and a queue for staff to review."""
    needs = {"Lisbon": ["contract", "tax form", "bank details"], "Krakow": ["contract", "tax form", "bank details", "medical certificate"], "Dublin": ["contract", "tax form", "bank details"], "Lyon": ["contract", "bank details", "social security number"]}
    office.everyday([
        ("Payslip", "where do our people find their payslips?", "in the portal under Pay, from the 27th of each month."),
        ("New manager", "one of our teams has a new manager. Who changes that?", "you can do it yourself under Teams. It is valid from the next day."),
        ("Address of an employee", "our colleague moved to another city, is that a problem?", "within the same country not. Please update the address."),
        ("Public holidays", "which holidays count in Lyon?", "those of France. We added the calendar to your account."),
        ("End of a contract", "how long is the notice in Dublin?", "it depends on the years. For this contract it is two weeks.")], people=40, tickets=26, seat=lambda: office.random.choice(("HR lead", "finance", "team lead")))
    for _ in range(26):
        place, days = office.random.choice([*needs]), office.random.randrange(-60, 20)
        office.hire(place, days, needs[place] if days < 0 else needs[place][:office.random.randrange(1, 4)], "started" if days < 0 else "documents open")
    for hire in office.random.sample(office.memory["hires"], 10):
        office.add("interviews", interview_id=office.number("IV", 6), hire_id=hire["hire_id"], round=office.random.randrange(1, 4), held_on=office.day(-office.random.randrange(61, 120)), notes="only for the hiring team")
    office.search("list_hires", "List new colleagues by group, by location or by status (documents open, ready, started). Leave out what you do not need.", "hires", group="group", location="location", status="status")
    office.search("list_hire_documents", "List the documents that we have of a new colleague.", "hire_documents", hire_id="hire_id")
    office.search("list_interviews", "List the interviews of a new colleague. The notes are closed.", "interviews", hire_id="hire_id")
    office.tool("set_hire_ready", "Mark a new colleague as ready. Payroll and IT start with the account at once.", {"hire_id": "string"}, {"do": [{"set": {"status": "ready"}, "in": "hires", "where": {"hire_id": "{{input.hire_id}}", "status": "documents open"}}], "reply": {"ok": True, "status": "ready"}}, {"reply": {"error": "hire_not_found_or_not_open"}})
    office.tool("request_hire_document", "Ask a new colleague for a document. Types: contract, tax form, bank details, medical certificate, social security number.", {"hire_id": "string", "type": "string"},
                *({"if": {"type": kind}, "find": {"in": "hires", "where": {"hire_id": "{{input.hire_id}}"}}, "do": [{"add": {"request_id": "RQ{{new_id}}", "hire_id": "{{input.hire_id}}", "type": kind, "status": "sent"}, "in": "document_requests"}], "reply": {"ok": True, "request_id": "RQ{{new_id}}"}} for kind in ("contract", "tax form", "bank details", "medical certificate", "social security number")), {"reply": {"error": "hire_or_type_not_found"}})
    office.memory["document_requests"] = []
    office.search("list_document_requests", "List the documents that were asked for.", "document_requests", hire_id="hire_id")
    office.page("documents", "Documents for new colleagues", "| Location | Documents |\n|---|---|\n" + "\n".join(f"| {place} | {', '.join(kinds)} |" for place, kinds in needs.items()) + "\n\nThe medical certificate in Poland has to be there **before the first day**. Without it the person is not allowed to work.")
    office.page("ready", "When somebody is ready", "Mark a colleague as ready when all documents of the location are there with the state `accepted`. A document that is `unreadable` counts as missing.\n\nIf something is missing, ask for exactly this document and leave the status as it is. Never mark somebody as ready because the first day is close.")
    office.page("privacy", "What we do not look at", "Notes of interviews, applications and salaries are only for the hiring team of the client.")
    office.desk(("Payroll", "Pay and taxes", "08:00-17:00"), ("Local experts", "Law in each country", "09:00-17:00"))


def hire(office, place, starts, documents, status="documents open", name=None, group=None, unreadable=()):
    record = office.add("hires", hire_id=office.number("HI", 7), name=name or office.person(), group=group or office.random.choice(("Finch Analytics", "Oru Mobility", "Telma Foods")), location=place, role=office.random.choice(("designer", "accountant", "developer", "support agent", "planner")), first_day=office.day(starts), status=status)
    for kind in documents:
        office.add("hire_documents", hire_id=record["hire_id"], type=kind, state="unreadable" if kind in unreadable else "accepted", received_on=office.day(min(starts, 0) - office.random.randrange(1, 15)))
    return record


Office.hire = hire


def CREATE(office):
    """Campaigns with versions, texts and pictures, approvals, lists of recipients, people who opted out, and the step that sends."""
    office.everyday([
        ("Logo too small", "on the last mail our logo was tiny on the phone.", "we changed the template. It is 180 pixels wide now."),
        ("Preview line", "in my inbox the mail starts with 'View in browser'. Can that be nicer?", "we added a preview line to the template."),
        ("Picture rights", "may we use the picture of the lake for a poster?", "only online. For print you need another licence."),
        ("Send at night?", "the mail came at 3 in the morning.", "it was sent in the time zone of the client. We corrected the setting."),
        ("Report", "how many people opened the autumn mail?", "41 percent, that is more than last year.")], tickets=26, segment=lambda: office.random.choice(("newsletter", "regulars", "new")))
    people = office.memory["customers"]
    for name, status, days in (("Autumn hikes", "sent", 61), ("Black week", "sent", 33), ("Gift ideas", "sent", 19), ("Ski opening", "sent", 11), ("Spring preview", "draft", 1)):
        office.campaign(name, status, days, office.random.sample(people, office.random.randrange(9, 20)), "approved" if status == "sent" else "waiting")
    for customer in office.random.sample(people, 9):
        office.add("opt_outs", customer_id=customer["customer_id"], channel="email", since=office.ago(office.random.randrange(35, 200)), through=office.random.choice(("link in a mail", "support", "profile")))
    office.get("get_campaign", "Get a campaign by its number.", "campaigns", "campaign_id", "campaign_id")
    office.search("list_recipients", "List the recipients of a campaign.", "recipients", campaign_id="campaign_id")
    office.search("list_campaign_approvals", "List who has approved the text and the pictures of a campaign.", "campaign_approvals", campaign_id="campaign_id")
    office.search("list_opt_outs", "List the people who do not want e-mails any more, with the date, or look up one customer.", "opt_outs", customer_id="customer_id")
    office.tools["list_opt_outs"]["inputs"] = {"customer_id": "string?"}
    draft = {"in": "campaigns", "where": {"campaign_id": "{{input.campaign_id}}", "status": "draft"}}
    office.tool("remove_recipient", "Take a person out of a campaign that has not been sent.", {"campaign_id": "string", "customer_id": "string"}, {"find": draft, "do": [{"remove": True, "in": "recipients", "where": {"campaign_id": "{{input.campaign_id}}", "customer_id": "{{input.customer_id}}"}}], "reply": {"ok": True}}, {"reply": {"error": "campaign_already_sent_or_not_a_recipient"}})
    office.tool("send_campaign", "Send a campaign to all its recipients now. This cannot be stopped.", {"campaign_id": "string"}, {"do": [{"set": {"status": "sent", "sent_on": office.day()}, **draft}], "reply": {"ok": True, "status": "sent"}}, {"reply": {"error": "campaign_not_found_or_already_sent"}})
    office.page("before-sending", "Before a campaign goes out", "1. The text and the pictures are approved, each by a different person.\n2. The list of recipients is made some days before. Compare it with the opt-outs **on the day of sending**, and take out everybody who has opted out since then. The system does not do this.\n3. Do not take out anybody else.\n4. Send it between 8:00 and 18:00.\n\nA mail to somebody who has opted out is a case for our data protection officer.")
    office.page("tone", "How our mails sound", "Short, warm, without exclamation marks in the subject. One picture, one offer, one button. We write 'you' and never 'dear customer'.")
    office.page("pictures", "Pictures", "Use only pictures from the library. Each has a licence for online, print or both. The licence can end, so look at the date.")
    office.desk(("Data protection", "Complaints about mails", "09:00-17:00"), ("Studio", "Pictures and layouts", "09:00-18:00"))


def campaign(office, name, status, days, people, approved="approved"):
    record = office.add("campaigns", campaign_id=office.number("CP", 6), name=name, subject=f"{name}: our picks for you", version=office.random.randrange(1, 5), status=status, list_made_on=office.day(-days - 3), sent_on=office.day(-days) if status == "sent" else "")
    for part, by in zip(("text", "pictures"), office.random.sample(AGENTS, 2)):
        office.add("campaign_approvals", campaign_id=record["campaign_id"], part=part, version=record["version"], state=approved, by=by, at=office.ago(days + 1, 2))
    for customer in people:
        office.add("recipients", campaign_id=record["campaign_id"], customer_id=customer["customer_id"], segment=customer["segment"])
    return record


Office.campaign = campaign
