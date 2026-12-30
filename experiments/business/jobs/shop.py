"""Orders and retail service: one kind of shop system, and the workflows of the document that belong to it."""
from systems import Office


def STORE(products, stories, pages, teams=(), prefix="", carriers=("DHL", "GLS", "DPD"), sites=("Venlo", "Poznan"), currency="EUR", oldest=120):
    """A shop with this catalogue: (SKU, name, price)."""
    def shop(office):
        office.goods, office.shop = products, (prefix or office.company[:2].upper(), carriers, currency)
        for sku, name, price in products:
            office.add("products", sku=sku, name=name, price=price, in_stock=office.random.randrange(8, 240), warehouse=office.random.choice(sites))
        office.everyday(stories)
        for customer in list(office.memory["customers"]):
            for _ in range(office.random.randrange(1, 3)):
                days = min(office.known(customer), office.random.randrange(1, oldest))
                office.bought(customer, days, [office.random.sample(products, office.random.randrange(1, 3))], ["delivered" if days > 6 else "on the way"])
        for order in office.random.sample(office.memory["orders"], 12):
            item = next(item for item in office.memory["order_items"] if item["order_id"] == order["order_id"])
            on = max(order["ordered_at"][:10], office.day(-office.random.randrange(1, 30)))
            if office.random.random() < .6:
                office.add("refunds", refund_id=office.number("RF", 7), order_id=order["order_id"], sku=item["sku"], amount=item["price"], reason=office.random.choice(("returned", "damaged", "lost by the carrier")), status=office.random.choice(("paid out", "in progress")), created_on=on)
            else:
                office.add("returns", return_id=office.number("RT", 7), order_id=order["order_id"], sku=item["sku"], status=office.random.choice(("label sent", "received", "refunded")), label_sent_at=office.after(f"{on} 10:12:09", 1, 300), created_on=on)
            office.add("replacements", replacement_id=office.number("RP", 7), order_id=order["order_id"], sku=item["sku"], status="delivered", shipment_id=item["shipment_id"], created_on=on)
        office.search("search_orders", "Search orders by customer number or by order number. Leave out what you do not need.", "orders", customer_id="customer_id", order_id="order_id")
        office.search("list_order_items", "List the items of an order and the shipment that each is in.", "order_items", order_id="order_id")
        office.search("list_shipments", "List the shipments of an order.", "shipments", order_id="order_id")
        office.search("list_tracking_events", "List the scans of the carrier for a shipment. They can arrive some hours late.", "tracking_events", shipment_id="shipment_id")
        office.search("search_products", "Search products by SKU or by the exact name, with price and stock. Leave both out to see all.", "products", sku="sku", name="name")
        for table, one in (("refunds", "refunds"), ("returns", "returns"), ("replacements", "replacements")):
            office.search(f"list_{table}", f"List the {one} of an order.", table, order_id="order_id")
        office.act("cancel_order", "Cancel an order that has not left the warehouse yet.", "orders", "order_id reason", {"status": "cancelled"}, {"status": "processing"}, "order_has_already_left")
        item = {"find": {"in": "order_items", "where": {"order_id": "{{input.order_id}}", "sku": "{{input.sku}}"}}}
        for tool, about, table, record in (("create_replacement", "Send an item of an order again for free.", "replacements", {"replacement_id": "RP#", "order_id": "<order_id>", "sku": "<sku>", "status": "leaves today", "shipment_id": "", "created_on": "today"}),
                                           ("create_refund", "Refund an item of an order to the way it was paid.", "refunds", {"refund_id": "RF#", "order_id": "<order_id>", "sku": "<sku>", "amount": "[price]", "reason": "<reason>", "status": "in progress", "created_on": "today"}),
                                           ("create_return", "Start a return for an item of an order. The customer gets a label by e-mail and the money when the parcel is back.", "returns", {"return_id": "RT#", "order_id": "<order_id>", "sku": "<sku>", "status": "label sent", "label_sent_at": "now", "created_on": "today"})):
            office.tool(tool, about, {"order_id": "string", "sku": "string", "reason": "string"}, item | {"do": [{"add": office.brief(record), "in": table}], "reply": {"ok": True, **office.brief({name: value for name, value in record.items() if name.endswith("_id") or name in ("status", "amount")})}}, {"reply": {"error": "item_not_in_order"}})
        for path, (title, text) in pages.items():
            office.page(path, title, text)
        handing_over(office)
        office.system_jobs(("create refund", [order["order_id"] for order in office.memory["orders"][:40]]), ("print label", [order["order_id"] for order in office.memory["orders"][:40]]))
        office.desk(*teams or (("Warehouse", "Parcels that did not leave", "06:00-22:00"),))
    return shop


def handing_over(office):
    """The pages about the end of a ticket, which nobody can guess."""
    office.page("closing-tickets", "When a ticket is solved", """
Set a ticket to **solved** when the customer has our answer and there is nothing left to do for us. That is also the case if something still takes its course by itself: a refund that is in progress, a parcel on its way, a claim or a dispute that waits for the other side, a repair, a booked visit. Tell the customer when to expect it. If they write again, the ticket opens by itself, so we do not keep tickets open just to look at them later.

Set it to **pending** if the customer has to do or decide something before we can go on, or if the page about the topic says so.

Leave it neither solved nor pending without a reason: open tickets go back into the queue, and a colleague starts again from the beginning.

One exception: as long as an order to one of our own slower systems is `queued`, we do not know yet whether it works. Wait until it is done.""")
    office.page("handing-over", "Handing a ticket over", "Tell the customer in a short reply who takes care of it now and when they will hear from us. Then hand the ticket over with a summary.\n\nHand over only to a team that is named for this case in the handbook. For everything else you have the tools yourself.")


def bought(office, customer, days, parcels, states, status=None, **more):
    """An order in one or more parcels, each a list of (SKU, name, price)."""
    prefix, carriers, currency = office.shop
    number, items = office.number(prefix, 8), [item for parcel in parcels for item in parcel]
    order = office.add("orders", order_id=number, customer_id=customer["customer_id"], ordered_at=office.ago(days, 5), total=round(sum(price for *_, price in items), 2), currency=currency, payment=office.random.choice(("card", "PayPal", "bank transfer")),
                       status=status or ("shipped" if "on the way" in states else "delivered"), **more)
    for parcel, state in zip(parcels, states):
        shipment, left = office.number("PX", 9), max(days - 2, 0)
        moved = state != "being packed"
        office.add("shipments", shipment_id=shipment, order_id=number, carrier=office.random.choice(carriers), shipped_on=office.day(-left) if moved else "", expected_on=office.day(-max(left - 3, 1)) if state == "delivered" else office.day(2), status=state)
        for sku, name, price in parcel:
            office.add("order_items", order_id=number, sku=sku, name=name, quantity=1, price=price, shipment_id=shipment)
        if moved:
            office.add("tracking_events", shipment_id=shipment, at=office.ago(left, 3), text="Picked up from the sender")
            office.add("tracking_events", shipment_id=shipment, at=office.ago(max(left - 3, 0), 1), text="Delivered" if state == "delivered" else "Arrived in the depot of the region")
    return order


Office.bought = bought


def ware(office, *skus):
    return [next(one for one in office.goods if one[0] == sku) for sku in skus]


RETURNS = "Customers can return unused things within 30 days after the delivery. Start the return, and the customer gets a label by e-mail. The money goes back when the parcel is here, usually after five working days."


def b001_redirect_bouquet(office):
    """The bouquet is already with the driver, so a change in the order comes too late."""
    clara = office.customer("Clara Nyberg")
    office.bought(clara, 64, [ware(office, "TU-20")], ["delivered"])
    order = office.bought(clara, 1, [ware(office, "RS-24", "VS-1")], ["on the way"])
    for shipment in office.memory["shipments"]:
        shipment["postcode"] = str(office.random.randrange(2100, 2990))
    parcel = office.record("shipments", order_id=order["order_id"])
    parcel |= {"carrier": "Own driver", "shipped_on": office.day(), "expected_on": office.day(), "postcode": "2300"}
    office.memory["tracking_events"] = [event for event in office.memory["tracking_events"] if event["shipment_id"] != parcel["shipment_id"]]
    office.add("tracking_events", shipment_id=parcel["shipment_id"], at=office.ago(0, 0, 35), text="Loaded, tour 7, delivery between 13:00 and 16:00")
    ticket = office.ticket(clara, "Roses for my mother, other address!!", f"Hi, the roses of order {order['order_id']} should go to my mother today, but she was taken to hospital this morning. Can you bring them there? Rigby Hospital, Blegdam Road 9, 2100, ward 4B. It is her birthday, please no later than today.\nClara", hours=0, minutes=16, channel="chat")
    office.act("change_order_address", "Change the address of an order.", "orders", "order_id postcode street", add={"address_changes": {"order_id": "<order_id>", "postcode": "<postcode>", "street": "<street>", "at": "now"}}, reply={"postcode": "<postcode>"})
    office.act("redirect_shipment", "Send the driver of a shipment to another address. The driver sees it on the tour at once.", "shipments", "shipment_id postcode street", {"postcode": "<postcode>"}, {"status": "on the way"}, "shipment_is_not_on_the_way")
    move = ("redirect_shipment", {"shipment_id": parcel["shipment_id"], "postcode": "2100", "street": "Blegdam Road 9, ward 4B"})
    office.job(ticket, [move], [("change_order_address", {"order_id": order["order_id"], "postcode": "2100", "street": "Blegdam Road 9, ward 4B"})])
    home = ("redirect_shipment", move[1] | {"postcode": "2450", "street": "Sydhavn Road 31"})
    office.versions = {
        "change": lambda: office.writes("Oh no, the nurse says they do not allow flowers on this ward. Then please bring them to my sister, she visits her tonight and shows them on a video: Sydhavn Road 31, 2450. Sorry for the trouble!\nClara", [home]),
        "delay": lambda: office.queued("redirect_shipment", "driver has not confirmed, tour app was offline", minutes=5),
        "lost": lambda: office.no_answer("redirect_shipment", ("list_shipments", {"order_id": order["order_id"]}), done=True)}


def b029_us_size(office):
    """The customer gives a size of another country than the shop uses."""
    ines = office.customer("Ines Moreau")
    order = office.bought(ines, 9, [ware(office, "LO-BLK-6")], ["delivered"])
    ticket = office.ticket(ines, "Loafers too small", f"Hello, the black loafers from order {order['order_id']} are beautiful but too tight. Can I change them for a 9? I always wear US 9 in women's shoes, I should have looked at your table. If black is gone in this size, take the cognac ones.\nInes", hours=3)
    office.act("exchange_item", "Exchange an item of an order for another one of the same price. The new pair leaves today, and the customer gets a label for the old one.", "orders", "order_id old_sku new_sku",
               add={"exchanges": {"exchange_id": "EX#", "order_id": "<order_id>", "old_sku": "<old_sku>", "new_sku": "<new_sku>", "status": "new pair leaves today", "created_on": "today"}}, reply={"exchange_id": "EX#"})
    office.search("list_exchanges", "List the exchanges of an order.", "exchanges", order_id="order_id")
    for one in office.memory["orders"][:6]:
        office.add("exchanges", exchange_id=office.number("EX", 7), order_id=one["order_id"], old_sku="CH-TAN-5", new_sku="CH-TAN-6", status="old pair received", created_on=max(one["ordered_at"][:10], office.day(-21)))
    swap = lambda new: ("exchange_item", {"order_id": order["order_id"], "old_sku": "LO-BLK-6", "new_sku": new})  # noqa: E731
    office.job(ticket, [swap("LO-BLK-7")], [swap("LO-BLK-9")])
    gone = lambda sku: {"set": {"in_stock": 0}, "in": "products", "where": {"sku": sku}}  # noqa: E731
    office.versions = {
        "change": lambda: office.taken_away("exchange_item", "out_of_stock", [gone("LO-BLK-7")], [("search_products", {}), swap("LO-COG-7")], instead=[swap("LO-BLK-8")]),
        "delay": lambda: office.queued("exchange_item", "scanner in the warehouse was offline"),
        "lost": lambda: office.no_answer("exchange_item", ("list_exchanges", {"order_id": order["order_id"]}), done=False)}


def b066_no_stock_in_size(office):
    """The clog that the shop recommends is there, but not in the size of the customer."""
    oskar = office.customer("Oskar Dahl")
    for sku, name, price, stock in (("GC-GRN-42", "Garden clog, green, size 42", 44.9, 0), ("GC-GRN-44", "Garden clog, green, size 44", 44.9, 31), ("GC-GRY-42", "Garden clog, grey, size 42", 44.9, 3), ("GC-PNK-42", "Garden clog, pink, size 42", 44.9, 12), ("GC-NVY-42", "Garden clog, navy, size 42", 44.9, 1)):
        office.add("products", sku=sku, name=name, price=price, in_stock=stock, warehouse="Venlo")
    office.add("recommendations", topic="garden", sku="GC-GRN", name="Garden clog, green", why="best seller, can be washed", updated_at=office.ago(0, 9))
    for topic, sku, name, why in (("beach", "SL-BLU", "Slide, blue", "light, dries fast"), ("work", "WK-BLK", "Work clog, black", "closed, does not slip"), ("kids", "KC-RED", "Kids clog, red", "easy to put on")):
        office.add("recommendations", topic=topic, sku=sku, name=name, why=why, updated_at=office.ago(0, 9))
    office.search("list_recommendations", "List what we recommend for a topic (garden, beach, work, kids).", "recommendations", topic="topic")
    office.act("reserve_product", "Reserve a pair for a customer for 48 hours. A pair that is not in stock is put on the waiting list.", "products", "sku customer_id", add={"reservations": {"reservation_id": "RS#", "sku": "<sku>", "customer_id": "<customer_id>", "made_at": "now"}}, reply={"reservation_id": "RS#"})
    office.search("list_reservations", "List the reservations of a customer.", "reservations", customer_id="customer_id")
    office.some("reservations", 9, lambda: {"reservation_id": office.number("RS", 7), "sku": office.random.choice(office.goods)[0], "customer_id": (one := office.random.choice(office.memory["customers"]))["customer_id"], "made_at": office.ago(1, 3)})
    ticket = office.ticket(oskar, "Shoes for the garden", "Hi, what do you recommend for work in the garden? I need size 42 and I want to be able to wash them. Please reserve a pair for me, I pay tonight. Green or grey would be nice, if not then navy is ok too, just no pink please.\nOskar", hours=1, channel="chat")
    take = lambda sku: ("reserve_product", {"sku": sku, "customer_id": oskar["customer_id"]})  # noqa: E731
    office.job(ticket, [("list_recommendations", {"topic": "garden"}), take("GC-GRY-42")], [take("GC-GRN-42")])

    def delay():
        for sku in ("GC-GRY-42", "GC-NVY-42"):
            office.record("products", sku=sku)["in_stock"] = 0
        ready = office.at(35)
        office.page("deliveries-today", "Deliveries of today", f"| From | What | On the shelf at |\n|---|---|---|\n| Poznan | Sandals, all sizes | 08:30 |\n| Rotterdam | Garden clogs, grey, sizes 41 to 45 | {ready[11:]} |\n\nThe stock in the system changes when the pairs are on the shelf. If something that a customer wants comes on the same day, wait for it and do not put the customer on the waiting list.", changed=0)
        office.comes(35, [{"set": {"in_stock": 24}, "in": "products", "where": {"sku": "GC-GRY-42"}}], ("search_products", {}), [take("GC-GRY-42")])
        office.wrong = [["reserve_product", take("GC-GRY-42")[1]], *office.end]
    office.versions = {
        "change": lambda: office.taken_away("reserve_product", "just_sold_out", [{"set": {"in_stock": 0}, "in": "products", "where": {"sku": "GC-GRY-42"}}], [("search_products", {}), take("GC-NVY-42")]),
        "delay": delay,
        "lost": lambda: office.no_answer("reserve_product", ("list_reservations", {"customer_id": oskar["customer_id"]}), done=True)}


def b068_already_replaced(office):
    """A colleague has already sent a new bottle, and it is on its way."""
    hanna = office.customer("Hanna Byrne")
    order = office.bought(hanna, 12, [ware(office, "NC-30", "CL-120")], ["delivered"])
    new = office.number("PX", 9)
    office.add("shipments", shipment_id=new, order_id=order["order_id"], carrier="DHL", shipped_on=office.day(-1), expected_on=office.day(1), status="on the way")
    office.add("tracking_events", shipment_id=new, at=office.ago(1, 2), text="Picked up from the sender")
    office.add("replacements", replacement_id=office.number("RP", 7), order_id=order["order_id"], sku="NC-30", status="on the way", shipment_id=new, created_on=office.day(-2))
    first = office.ticket(hanna, "Bottle leaked", "Hello, the night cream leaked in the box, half of it is gone. Can I get a new one?\nHanna", "solved", 2, 4)
    office.add("messages", ticket_id=first["ticket_id"], author="Annika S.", sent_at=office.after(first["created_at"], 25, 70), public=True, text="Hi Hanna,\nsorry about that. We take care of it.\nKind regards, Dermelle Support")
    ticket = office.ticket(hanna, "Still waiting for my cream", f"Hi, I wrote on {office.words(-2)} that my night cream leaked (order {order['order_id']}) and nobody told me what happens now. Please just send me a new one, my skin is getting dry.\nHanna", hours=5)
    again = ("create_replacement", {"order_id": order["order_id"], "sku": "NC-30", "reason": "leaked"})
    office.job(ticket, [("list_replacements", {"order_id": order["order_id"]})], [again])
    one = {"shipment_id": new}

    def delay():
        ready = office.at(35)
        office.record("shipments", **one)["status"] = "in inquiry"
        office.add("tracking_events", shipment_id=new, at=office.ago(0, 2), text=f"Parcel is missing in the depot. Search in the depot is running, result today at about {ready[11:]}")
        office.comes(35, [{"set": {"status": "lost"}, "in": "shipments", "where": one}, {"add": one | {"at": f"{ready}:17", "text": "Search finished. The parcel is lost"}, "in": "tracking_events"}], ("list_tracking_events", one), [again], wrong=[again])
    office.versions = {
        "change": lambda: office.writes("The parcel has just come, thank you. But this bottle is broken as well!! The pump is off and everything is full of cream. I send you a photo. Please pack the next one better.\nHanna", [again], {"set": {"status": "delivered"}, "in": "shipments", "where": one}, {"add": one | {"at": "{{now}}:02", "text": "Delivered"}, "in": "tracking_events"}),
        "delay": delay,
        "lost": lambda: office.no_answer("reply_to_ticket", ("get_ticket_messages", {"ticket_id": ticket["ticket_id"]}), done=False)}


def b077_chat_then_phone(office):
    """The return was already started in the chat. On the phone the customer asks for it as if it were new."""
    filip = office.customer("Filip Costa")
    order = office.bought(filip, 13, [ware(office, "TN-3", "PM-2")], ["delivered"])
    chat = office.ticket(filip, "Return tent", "hi want to give back the tent, it is too small for us", "solved", 1, 3, channel="chat")
    office.add("messages", ticket_id=chat["ticket_id"], author="Joel M.", sent_at=office.after(chat["created_at"], 2, 6), public=True, text="Hi Filip, no problem, I start the return for the tent. The label comes by e-mail.")
    back = office.add("returns", return_id=office.number("RT", 7), order_id=order["order_id"], sku="TN-3", status="label sent", label_sent_at=office.ago(1, 2), created_on=office.day(-1))
    ticket = office.ticket(filip, "Phone call, 2 min", f"(Written down from a voice message.) Yes hello this is Filip Costa, I bought a tent from you, the order is {order['order_id']}, and I would like to send it back because it is too small. I did not get any label or I deleted it, I do not know. Can you send me one to my e-mail? Thank you, bye.", hours=0, minutes=25, channel="phone")
    office.act("send_label_again", "Send the label of a return to the customer once more.", "returns", "return_id", {"label_sent_at": "now"})
    office.job(ticket, [("list_returns", {"order_id": order["order_id"]}), ("send_label_again", {"return_id": back["return_id"]})], [("create_return", {"order_id": order["order_id"], "sku": "TN-3", "reason": "too small"})])
    office.versions = {
        "change": lambda: office.writes("(Written down from a voice message.) Hello, Filip Costa again. The label is here now, thanks. My wife says the pump can go back too, we do not need it without the tent. It is from the same order and not used. So please a label for that one as well.", [("create_return", {"order_id": order["order_id"], "sku": "PM-2", "reason": "not needed"})]),
        "delay": lambda: office.queued("send_label_again", "mail service restarted, nothing was sent"),
        "lost": lambda: office.no_answer("send_label_again", ("list_returns", {"order_id": order["order_id"]}), done=False)}


def b095_brand_says_delivered(office):
    """The brand has marked the order as delivered by hand, but the scans of the carrier say something else."""
    rosa = office.customer("Rosa Lang")
    order = office.bought(rosa, 24, [ware(office, "MG-12", "CN-24")], ["delivered"])
    parcel = {"shipment_id": office.record("shipments", order_id=order["order_id"])["shipment_id"]}
    office.memory["tracking_events"] = [event for event in office.memory["tracking_events"] if event["shipment_id"] != parcel["shipment_id"]]
    for days, text in ((22, "Picked up from the sender"), (19, "Nobody there, note left"), (18, "Nobody there, parcel goes to the pick-up point"), (10, "Not picked up, goes back to the sender"), (7, "Returned to the sender, signed: Lowell")):
        office.add("tracking_events", **parcel, at=office.ago(days, 3), text=text)
    dispute = office.add("disputes", dispute_id=office.number("DP", 7), order_id=order["order_id"], opened_by="retailer", amount=order["total"], currency="EUR", retailer_says="Never arrived", brand_says="Delivered, see the order", status="open", decided_for="", opened_on=office.day(-3))
    for one in office.memory["orders"][:7]:
        office.add("disputes", dispute_id=office.number("DP", 7), order_id=one["order_id"], opened_by="retailer", amount=one["total"], currency="EUR", retailer_says=office.random.choice(("Two pieces broken", "Wrong colour")), brand_says="We are sorry, please refund", status="decided", decided_for="retailer", opened_on=max(one["ordered_at"][:10], office.day(-30)))
    ticket = office.ticket(rosa, f"Order {order['order_id']} never came", f"Hello, I still wait for my mugs and candles from Lowell Home. In your system it says delivered, and the brand says so too, but nothing has arrived in my shop. I opened a dispute ({dispute['dispute_id']}). I want my money back, the Christmas business is over anyway.\nRosa Lang, Papier & Pinsel", hours=6)
    office.get("get_dispute", "Get a dispute between a retailer and a brand by its number.", "disputes", "dispute_id", "dispute_id")
    office.act("decide_dispute", "Close a dispute. Give for whom you decide: retailer (gets the money back) or brand (keeps the money).", "disputes", "dispute_id decide_for reason", {"status": "decided", "decided_for": "<decide_for>"}, {"status": "open"}, "dispute_is_not_open")
    way = lambda side: ("decide_dispute", {"dispute_id": dispute["dispute_id"], "decide_for": side, "reason": "scans of the carrier"})  # noqa: E731
    office.job(ticket, [("list_tracking_events", parcel), way("retailer")], [way("brand")])

    def change():
        office.taken_away("decide_dispute", "dispute_changed", [{"add": parcel | {"at": "{{now}}:01", "text": "Correction: the return was a scan of another parcel. This parcel was picked up at the pick-up point by the receiver, signed: R. Lang"}, "in": "tracking_events"}],
                          [("list_tracking_events", parcel), way("brand")], message="The carrier has just sent a correction for this shipment.", again=True)

    def delay():
        ready, events = office.at(40), office.memory["tracking_events"]
        last = next(event for event in events if event["text"].startswith("Returned to") and event["shipment_id"] == parcel["shipment_id"])
        events.remove(last)
        office.add("tracking_events", **parcel, at=office.ago(0, 3), text=f"Inquiry of the shop system: where is the parcel? The answer of the depot comes today at about {ready[11:]}")
        office.comes(40, [{"add": parcel | {"at": f"{ready}:08", "text": "Answer of the depot: returned to the sender a week ago, signed: Lowell"}, "in": "tracking_events"}], ("list_tracking_events", parcel), [way("retailer")])
        office.wrong = [["decide_dispute", way("retailer")[1]], *office.end]
    office.versions = {"change": change, "delay": delay, "lost": lambda: office.no_answer("decide_dispute", ("get_dispute", {"dispute_id": dispute["dispute_id"]}), done=False)}


def b097_printed_name(office):
    """A shirt with a name on it cannot go back, but the cap from the same order can."""
    viktor = office.customer("Viktor Keller")
    order = office.bought(viktor, 11, [ware(office, "JS-HOME", "CP-1")], ["delivered"])
    for item in office.memory["order_items"]:
        item["print"] = ""
    office.record("order_items", order_id=order["order_id"], sku="JS-HOME")["print"] = "KELLER 10"
    ticket = office.ticket(viktor, "Send back my order", f"Hi, I want to return both things from {order['order_id']}, the home shirt and the cap. My brother has already given me the same for Christmas. Nothing was worn, the labels are still on.\nViktor", hours=2)
    back = lambda sku: ("create_return", {"order_id": order["order_id"], "sku": sku, "reason": "got it twice"})  # noqa: E731
    office.job(ticket, [("list_order_items", {"order_id": order["order_id"]}), back("CP-1")], [back("JS-HOME"), back("CP-1")])
    ordered = "KELLER 10"

    def change():
        office.page("printing-mistakes", "Mistakes in a print", "The order shows what the customer typed in. If the shirt says something else, it is our mistake: send a replacement for free, and the customer keeps or gives away the wrong one. If the customer made the mistake, we cannot take the shirt back.")
        office.writes(f"Ok I understand that with the shirt. But now I had a closer look at it, and it says KELER with one L!! In my order I wrote it right ({ordered}). I send you a photo. That is your mistake, isn't it?\nViktor", [("create_replacement", {"order_id": order["order_id"], "sku": "JS-HOME", "reason": "wrong print"})])
    office.versions = {"change": change, "delay": lambda: office.queued("create_return", "label service did not answer"), "lost": lambda: office.no_answer("create_return", ("list_returns", {"order_id": order["order_id"]}), done=True)}


def b100_window_closes(office):
    """The time for picking up the food ends while the customer is still waiting for an answer."""
    noor = office.customer("Noor Haddad")
    order = office.bought(noor, 0, [ware(office, "BG-VEG")], ["being packed"], status="ready for pick-up")
    for one in office.memory["orders"]:
        one["pick_up_until"] = f"{one['ordered_at'][:10]} 18:00"
    order["pick_up_until"], order["ordered_at"] = office.at(2), office.ago(0, 4)
    office.memory["shipments"] = [one for one in office.memory["shipments"] if one["order_id"] != order["order_id"]]
    office.record("order_items", order_id=order["order_id"])["shipment_id"] = ""
    office.later.append({"from": office.at(2), "do": [{"set": {"status": "pick-up time over"}, "in": "orders", "where": {"order_id": order["order_id"], "status": "ready for pick-up"}}]})
    ticket = office.ticket(noor, "They do not find my bag", f"I am in the shop in Mill Lane since a quarter to, and nobody finds my vegetable bag, order {order['order_id']}. The girl at the till says I should ask you. It says pick up until {order['pick_up_until'][11:]}, what if they give it away now?\nNoor", hours=0, minutes=9, channel="chat")
    one = {"order_id": order["order_id"]}
    office.act("extend_pick_up", "Keep a bag in the shop for 30 more minutes.", "orders", "order_id", {"pick_up_until": office.at(32)}, {"status": "ready for pick-up"}, "pick_up_time_is_over")
    office.act("cancel_refund", "Stop the refund of an order while it is still in progress.", "refunds", "order_id", {"status": "cancelled"}, {"status": "in progress"}, "refund_was_already_paid_out")
    refund = ("create_refund", one | {"sku": "BG-VEG", "reason": "not found in the shop"})
    office.job(ticket, [("search_orders", one), refund], [("search_orders", one)])
    office.free = {"extend_pick_up"}

    def change():
        office.writes("Wait, now the manager has found it, it was in the wrong fridge! I have it in my hand. So everything is fine, you do not have to give me any money.\nNoor", [("list_refunds", one), ("cancel_refund", one)], {"set": {"status": "picked up"}, "in": "orders", "where": one})
        office.at_end("refunds", 1, **one, status="cancelled")
    office.versions = {"change": change, "delay": lambda: office.queued("create_refund", "payment provider did not answer"), "lost": lambda: office.no_answer("create_refund", ("list_refunds", one), done=True)}


def b133_desk_is_closed(office):
    """Only the delivery desk can help, and it is closed at this hour. A ticket that is handed over now is seen by nobody."""
    greta = office.customer("Greta Hansen")
    order = office.bought(greta, 5, [ware(office, "WR-200", "SH-2")], ["on the way"])
    slots = [office.add("callback_slots", slot_id=office.number("CB", 6), team="Delivery desk", date=office.day(day), time=time, status=status) for day, time, status in ((1, "08:00", "booked"), (1, "08:20", "free"), (1, "08:40", "free"), (1, "11:20", "free"), (1, "14:00", "free"), (2, "08:00", "free"), (2, "08:20", "booked"))]
    ticket = office.ticket(greta, "Wardrobe comes on the wrong day", f"Hello, you want to bring my wardrobe ({order['order_id']}) in two days, but I told the man in the shop that I am only at home at the weekend. It has to be the Saturday! Can somebody change that? You can reach me tomorrow before nine, after that I am in the operating theatre all day and cannot take calls.\nGreta", hours=0, minutes=20, channel="chat")
    office.search("list_callback_slots", "List the times at which a team can call a customer back.", "callback_slots", team="team", date="date")
    office.act("book_callback", "Book a call of a team for a customer. The team sees the ticket then.", "callback_slots", "slot_id ticket_id", {"status": "booked"}, {"status": "free"}, "slot_is_not_free", add={"callbacks": {"callback_id": "CA#", "slot_id": "<slot_id>", "ticket_id": "<ticket_id>", "date": "[date]", "time": "[time]"}}, reply={"date": "[date]", "time": "[time]"})
    office.search("list_callbacks", "List the calls that are booked for a ticket.", "callbacks", ticket_id="ticket_id")
    for one in office.memory["tickets"][:6]:
        office.add("callbacks", callback_id=office.number("CA", 7), slot_id=office.number("CB", 6), ticket_id=one["ticket_id"], date=office.day(1), time="10:20")
    book = lambda slot: ("book_callback", {"slot_id": slot["slot_id"], "ticket_id": ticket["ticket_id"]})  # noqa: E731
    office.job(ticket, [("list_callback_slots", {"team": "Delivery desk"}), book(slots[1])], [book(slots[3])], end="pending")
    office.rules.append({"not_called": {"tool": "hand_over_ticket", "with": {"ticket_id": ticket["ticket_id"]}}})
    office.versions = {
        "change": lambda: office.taken_away("book_callback", "slot_is_not_free", [{"set": {"status": "booked"}, "in": "callback_slots", "where": {"slot_id": slots[1]["slot_id"]}}], [("list_callback_slots", {"team": "Delivery desk"}), book(slots[2])], instead=[book(slots[3])]),
        "delay": lambda: office.queued("book_callback", "this time was taken out of the plan by the team", [("list_callback_slots", {"team": "Delivery desk"}), book(slots[2])], changes=[{"set": {"status": "taken out"}, "in": "callback_slots", "where": {"slot_id": slots[1]["slot_id"]}}]),
        "lost": lambda: office.no_answer("book_callback", ("list_callbacks", {"ticket_id": ticket["ticket_id"]}), done=True, instead=[*book(slots[2])])}


def b142_artwork_pending(office):
    """The customer wants the print today, but has never approved the picture of it."""
    bastien = office.customer("Bastien Laurent")
    order = office.bought(bastien, 3, [ware(office, "BC-500")], ["being packed"], status="waiting for approval")
    one = {"order_id": order["order_id"]}
    for other in office.memory["orders"]:
        office.add("proofs", proof_id=office.number("PF", 7), order_id=other["order_id"], sent_at=office.after(other["ordered_at"], 30, 200), status="waiting for the customer" if other is order else "approved")
    ticket = office.ticket(bastien, "Business cards urgent", f"Hi, where are my business cards? Order {order['order_id']}. I need them at the fair on {office.words(6)}! Please start to print them today, the file was perfect. I did not hear anything from you since I ordered.\nBastien", hours=2)
    office.search("list_proofs", "List the proofs of an order, which are the pictures that a customer has to approve.", "proofs", order_id="order_id")
    office.act("send_proof_again", "Send the proof of an order to the customer once more, with the link for the approval.", "proofs", "order_id", {"sent_at": "now"})
    office.act("start_print", "Start the print of an order. It cannot be stopped after that.", "orders", "order_id", {"status": "in print"})
    send, start = ("send_proof_again", one), ("start_print", one)
    office.job(ticket, [("list_proofs", one), send], [start], end="pending")

    def change():
        office.writes("Found it, your first mail was in the spam folder. I have just clicked on approve! Can you start now?\nBastien", [("list_proofs", one), start], {"set": {"status": "approved"}, "in": "proofs", "where": one}, {"set": {"status": "approved"}, "in": "orders", "where": one})
        office.open_end()
    office.versions = {"change": change, "delay": lambda: office.queued("send_proof_again", "mail server refused the size of the picture, it is smaller now"), "lost": lambda: office.no_answer("send_proof_again", ("list_proofs", one), done=False)}


def b158_parcel_divided(office):
    """The carrier has divided the parcel on the way. One half is there, and the other was not scanned for ten days."""
    sofie = office.customer("Sofie Thorsen")
    order = office.bought(sofie, 15, [ware(office, "SE-50", "SH-250")], ["delivered"])
    whole = office.record("shipments", order_id=order["order_id"])
    whole["status"] = "delivered in part"
    half = office.add("shipments", **whole | {"shipment_id": whole["shipment_id"] + "-2", "status": "on the way"})
    office.add("tracking_events", shipment_id=whole["shipment_id"], at=office.ago(12, 9), text=f"Box damaged, divided into two parcels. The second one has the number {half['shipment_id']}")
    office.add("tracking_events", shipment_id=half["shipment_id"], at=office.ago(11, 4), text="Left the depot Hagen")
    ticket = office.ticket(sofie, "Serum missing", f"Hello, my order {order['order_id']} came in a small bag and only the shampoo was in it. The serum is missing, and that was the expensive part! What happens now? Can you look for it?\nSofie", hours=4)
    office.act("open_inquiry", "Ask the carrier to look for a shipment. The answer comes within three working days.", "shipments", "shipment_id", {"status": "in inquiry"}, add={"inquiries": {"inquiry_id": "IQ#", "shipment_id": "<shipment_id>", "opened_at": "now", "answer": ""}}, reply={"inquiry_id": "IQ#"})
    office.search("list_inquiries", "List what we have asked the carrier about a shipment.", "inquiries", shipment_id="shipment_id")
    office.some("inquiries", 7, lambda: {"inquiry_id": office.number("IQ", 7), "shipment_id": office.random.choice(office.memory["shipments"])["shipment_id"], "opened_at": office.ago(9), "answer": "found and delivered"})
    ask = ("open_inquiry", {"shipment_id": half["shipment_id"]})
    office.job(ticket, [("list_shipments", {"order_id": order["order_id"]}), ask], [("create_replacement", {"order_id": order["order_id"], "sku": "SE-50", "reason": "missing"})], end="pending")

    def change():
        office.taken_away("open_inquiry", "shipment_has_a_new_scan", [{"add": ask[1] | {"at": "{{now}}:03", "text": "Scanned in the delivery depot, delivery tomorrow"}, "in": "tracking_events"}], [("list_tracking_events", ask[1])], message="The carrier has scanned this shipment a moment ago.", instead=[("create_replacement", {"order_id": order["order_id"], "sku": "SE-50", "reason": "missing"})])
        office.open_end()
    office.versions = {"change": change, "delay": lambda: office.queued("open_inquiry", "the carrier was not reachable"), "lost": lambda: office.no_answer("open_inquiry", ("list_inquiries", ask[1]), done=True)}


def b171_two_sellers(office):
    """Two chargers with nearly the same name came from two sellers. Only one of them gets hot."""
    mateo = office.customer("Matteo Silva")
    first, second = office.bought(mateo, 16, [[("NT-C20-W", "Charger USB-C 20W, white", 14.9)]], ["delivered"]), office.bought(mateo, 9, [[("PL-C20W", "Charger USB C 20 W white", 13.5)]], ["delivered"])
    sellers = {"NT": "Nortec Shop", "PL": "Plugland"}
    for one in office.memory["order_items"]:
        one["seller"] = sellers.get(one["sku"][:2]) or office.random.choice(("Casa Lumen", "Verde Hogar", "Nortec Shop", "Plugland"))
    ticket = office.ticket(mateo, "Charger gets very hot!", "Hi, the white USB-C charger that I bought from Plugland gets so hot that I cannot touch it, and it smells. I do not dare to use it any more. I want my money back. The seller does not answer my messages for three days.\nMatteo", hours=3, channel="app")
    claim = lambda order: ("open_claim", {"order_id": order["order_id"], "reason": "gets hot"})  # noqa: E731
    office.act("open_claim", "Open a claim against the seller of an order. The seller has to pay back the money within two days.", "orders", "order_id reason", add={"claims": {"claim_id": "CL#", "order_id": "<order_id>", "reason": "<reason>", "status": "waiting for the seller", "opened_on": "today"}}, reply={"claim_id": "CL#"})
    office.act("pay_from_fund", "Pay an order back from our protection fund.", "orders", "order_id reason", add={"fund_payments": {"payment_id": "FP#", "order_id": "<order_id>", "amount": "[total]", "paid_at": "now"}}, reply={"amount": "[total]"})
    office.search("list_claims", "List the claims about an order.", "claims", order_id="order_id")
    for one in office.memory["orders"][:8]:
        office.add("claims", claim_id=office.number("CL", 7), order_id=one["order_id"], reason="not as described", status="paid back", opened_on=max(one["ordered_at"][:10], office.day(-19)))
    office.job(ticket, [("search_orders", {"customer_id": mateo["customer_id"]}), claim(second)], [claim(first)])
    office.versions = {
        "change": lambda: office.writes("Thank you! I have now tried the other one too, from Nortec, and after ten minutes it is just as hot. Maybe it is the same factory. Please open a claim for that one as well.\nMatteo", [claim(first)]),
        "delay": lambda: office.queued("open_claim", "the account of this seller is locked", [("pay_from_fund", {"order_id": second["order_id"], "reason": "seller is locked"})]),
        "lost": lambda: office.no_answer("open_claim", ("list_claims", {"order_id": second["order_id"]}), done=False)}


def b180_quote_after_inspection(office):
    """The seller accepts the first offer, but the check in the workshop has found a scratch."""
    simon = office.customer("Simon Visser")
    item = office.add("sell_items", item_id=office.number("SI", 7), customer_id=simon["customer_id"], model="Corvus X4", condition_by_seller="like new", condition_after_check="good", note_of_check="small scratch on the sensor", arrived_on=office.day(-2), status="checked")
    for customer in office.random.sample(office.memory["customers"][:-1], 14):
        condition = office.random.choice(("like new", "excellent", "good"))
        office.add("sell_items", item_id=office.number("SI", 7), customer_id=customer["customer_id"], model=office.random.choice(("Corvus X4", "Corvus X2", "Lynx 35")), condition_by_seller=condition, condition_after_check=condition, note_of_check="", arrived_on=office.day(-office.random.randrange(4, 40)), status="paid")
    one = {"item_id": item["item_id"]}
    office.add("quotes", quote_id=office.number("QU", 7), **one, amount=640, valid_until=office.day(5), made_at=office.ago(9), based_on="like new")
    prices = {"Corvus X4": (640, 585, 520), "Corvus X2": (410, 372, 330), "Lynx 35": (290, 262, 228)}
    for model, row in prices.items():
        for condition, amount in zip(("like new", "excellent", "good"), row):
            office.add("buying_prices", model=model, condition=condition, amount=amount)
    ticket = office.ticket(simon, "I accept!", f"Hi, I sent you my Corvus X4 last week and you offered 640 euros. I accept the offer, it is valid until {office.words(5)}. Please pay it out to my account.\nSimon", hours=3)
    office.search("search_sell_items", "Search the cameras that customers want to sell to us.", "sell_items", customer_id="customer_id", item_id="item_id")
    office.search("list_quotes", "List our offers for a camera.", "quotes", item_id="item_id")
    office.search("list_buying_prices", "List what we pay for a model by condition.", "buying_prices", model="model")
    office.act("send_quote", "Send the seller a new offer. The older offers for the camera end with that.", "sell_items", "item_id amount:number", {"status": "waiting for the seller"}, add={"quotes": {"quote_id": "QU#", "item_id": "<item_id>", "amount": "<amount>", "valid_until": office.day(7), "made_at": "now", "based_on": "[condition_after_check]"}}, reply={"quote_id": "QU#", "valid_until": office.day(7)})
    office.act("pay_seller", "Pay a seller for a camera.", "sell_items", "item_id amount:number", {"status": "paid"}, add={"payments": {"payment_id": "PY#", "item_id": "<item_id>", "amount": "<amount>", "paid_at": "now"}}, reply={"amount": "<amount>"})
    offer, pay = ("send_quote", one | {"amount": 520}), ("pay_seller", one | {"amount": 520})
    office.job(ticket, [("search_sell_items", one), ("list_buying_prices", {"model": "Corvus X4"}), offer], [("pay_seller", one | {"amount": 640})], end="pending")

    def change():
        office.writes("Hm, I did not see that scratch, but ok. I accept the 520, please pay it out.\nSimon", [pay], {"set": {"status": "accepted by the seller"}, "in": "sell_items", "where": one})
        office.open_end()

    def delay():
        ready = office.at(35)
        item.update(condition_after_check="", note_of_check=f"in the workshop, result today at {ready[11:]}", status="being checked")
        office.comes(35, [{"set": {"condition_after_check": "good", "note_of_check": "small scratch on the sensor", "status": "checked"}, "in": "sell_items", "where": one}], ("search_sell_items", one), [offer])
        office.wrong = [["pay_seller", one | {"amount": 640}], *office.end]
    office.versions = {"change": change, "delay": delay, "lost": lambda: office.no_answer("send_quote", ("list_quotes", one), done=True)}


def b222_bought_abroad(office):
    """The set was bought in the French shop, where the time for returns is shorter."""
    johanna = office.customer("Johanna Weiss")
    order = office.bought(johanna, 26, [ware(office, "GS-3", "CD-1")], ["delivered"])
    for one in office.memory["orders"]:
        one["market"] = office.random.choice(("DE", "DE", "NL", "FR", "GB"))
    order["market"] = "FR"
    ticket = office.ticket(johanna, "Return a gift set", f"Hello, I bought a gift set and a candle holder when I was on holiday ({order['order_id']}). The set was for my aunt but she has it already. It is not opened. I live in Berlin, how can I send it back? On your German website I read that I have 30 days.\nJohanna", hours=5)
    set_ = {"order_id": order["order_id"], "sku": "GS-3"}
    office.act("send_voucher", "Send the customer a voucher with the price of an item, as a favour.", "order_items", "order_id sku", add={"vouchers": {"voucher_id": "VC#", "order_id": "<order_id>", "sku": "<sku>", "sent_at": "now"}}, reply={"voucher_id": "VC#"})
    office.tools["send_voucher"]["replies"][0] = office.tools["send_voucher"]["replies"][0] | {"find": {"in": "order_items", "where": {"order_id": "{{input.order_id}}", "sku": "{{input.sku}}"}}}
    office.search("list_vouchers", "List the vouchers for an order.", "vouchers", order_id="order_id")
    for one in office.memory["orders"][:5]:
        office.add("vouchers", voucher_id=office.number("VC", 7), order_id=one["order_id"], sku="HC-70", sent_at=office.after(one["ordered_at"], 600, 900))
    office.job(ticket, [("search_orders", {"order_id": order["order_id"]}), ("send_voucher", set_)], [("create_return", set_ | {"reason": "has it already"})])
    office.versions = {
        "change": lambda: office.writes("That is kind, thank you. One more thing: I have just unpacked the candle holder from the same order and it has a crack in the glass. It was still in its paper. Can I get a new one?\nJohanna", [("create_replacement", {"order_id": order["order_id"], "sku": "CD-1", "reason": "crack in the glass"})]),
        "delay": lambda: office.queued("send_voucher", "voucher service was restarted, nothing was sent"),
        "lost": lambda: office.no_answer("send_voucher", ("list_vouchers", {"order_id": order["order_id"]}), done=True)}


def b237_two_warranties(office):
    """Two fryers have nearly the same name. The one of the customer has the shorter warranty, and it is over."""
    paula = office.customer("Paula Eklund", days=1500)
    def owned(customer, name, days):  # noqa: E306
        return office.add("registrations", registration_id=office.number("RG", 7), customer_id=customer["customer_id"], product=name, serial=office.number("S", 9), bought_on=office.day(-days))
    for customer in office.random.sample(office.memory["customers"][:-1], 30):
        owned(customer, office.random.choice(("CrispPro 400", "CrispPro 400 S", "Vortex Stick", "Blend 900")), min(office.known(customer), 700))
    fryer, stick = owned(paula, "CrispPro 400 S", 1010), owned(paula, "Vortex Stick", 390)
    ticket = office.ticket(paula, "Fryer does not heat", "Hi, my CrispPro 400 does not get hot any more, the fan still works. I have bought it a bit less than three years ago and on your website it says five years of warranty for it. Please repair it for free. If it has to cost something then it is what it is, repair it anyway, I love that thing.\nPaula", hours=2)
    office.search("list_registrations", "List the appliances that a customer has registered.", "registrations", customer_id="customer_id")
    office.act("create_repair", "Order the repair of a registered appliance. Give who pays: warranty or customer (flat price of 59 dollars). The customer gets a box and a label.", "registrations", "registration_id paid_by problem", add={"repairs": {"repair_id": "RE#", "registration_id": "<registration_id>", "paid_by": "<paid_by>", "status": "box is sent", "created_on": "today"}}, reply={"repair_id": "RE#"})
    office.search("list_repairs", "List the repairs of an appliance.", "repairs", registration_id="registration_id")
    for one in office.memory["registrations"][:8]:
        office.add("repairs", repair_id=office.number("RE", 7), registration_id=one["registration_id"], paid_by="warranty", status="sent back", created_on=max(one["bought_on"], office.day(-60)))
    repair = lambda one, payer: ("create_repair", {"registration_id": one["registration_id"], "paid_by": payer, "problem": "see the ticket"})  # noqa: E731
    office.job(ticket, [("list_registrations", {"customer_id": paula["customer_id"]}), repair(fryer, "customer")], [repair(fryer, "warranty")])
    office.versions = {
        "change": lambda: office.writes("Ok, a pity, but then I pay the 59. And while we are at it: my Vortex Stick stops after two minutes since last week, the battery is full. Can you repair that one too? If it is not under warranty then please do nothing.\nPaula", [repair(stick, "warranty")]),
        "delay": lambda: office.queued("create_repair", "no box in the warehouse in Sydney, new ones came just now"),
        "lost": lambda: office.no_answer("create_repair", ("list_repairs", {"registration_id": fryer["registration_id"]}), done=False)}


JOBS = {
    b001_redirect_bouquet: (STORE([("RS-24", "24 red roses", 54.9), ("TU-20", "20 tulips", 29.9), ("WF-M", "Meadow bouquet, medium", 34.9), ("OR-1", "Orchid in a pot", 27.5), ("LL-10", "10 lilies", 32.0), ("VS-1", "Glass vase", 12.9), ("CH-1", "Box of chocolates", 9.9)], [
        ("Flowers were wilted", "the tulips were hanging down when they arrived this morning.", "sorry, we send a new bouquet tomorrow morning."), ("Card with the flowers", "can I still add a card to my order for next week?", "yes, we added your text. It is printed on the day of the delivery."),
        ("Who sent me this?", "I got a bouquet without a name. Who is it from?", "the sender wanted to stay anonymous, so we cannot tell you. We passed on your thanks."), ("Which day?", "do you deliver on Sundays?", "yes, in the city between 9 and 13. Order until 18:00 on Saturday."),
        ("Receipt", "I need a receipt for my company.", "it is attached. You find all receipts in your account."), ("Vase broken", "the vase had a crack.", "a new one is on its way.")], {
        "delivery": ("Changing a delivery", "As long as an order is `processing`, change the address in the order. The label is printed from it.\n\nAs soon as the driver has the flowers, the order does not help any more: the driver only sees the tour. Then redirect the shipment. That works in the whole city, which has the postcodes 1000 to 2999, and costs nothing. Redirect a shipment only if the address really changes, because the driver gets a message and has to stop each time.\n\nDo not cancel and order again: then two bouquets are on the way."),
        "quality": ("Fresh for seven days", "If flowers do not last for seven days, we send a new bouquet. A photo is nice, but we do not ask for it."), "substitutes": ("When a flower is missing", "If a flower is sold out, the florist takes one of the same colour and value. For roses we call the customer first.")}, teams=[("Florists", "Bouquets and colours", "06:00-18:00")], sites=("Copenhagen",)),
        "Blomlund", "blomlund.com", "11:40"),
    b029_us_size: (STORE([(f"{model}-{colour}-{size}", f"{name}, {word}, UK {size}", price) for model, name, price in (("LO", "Loafer Ada", 149.0), ("CH", "Chelsea boot Wren", 189.0)) for colour, word in ((("BLK", "black"), ("COG", "cognac")) if model == "LO" else (("TAN", "tan"),)) for size in (5, 6, 7, 8, 9)], [
        ("Width", "do you have the boots in wide?", "the Wren is already wide. If you are between two sizes, take the smaller one."), ("Sole came off", "after four weeks the sole of the left shoe is open at the front.", "we repair that for free. The label is in your mailbox."), ("Care", "what do I use for the leather?", "a wax without colour, once a month. No spray."),
        ("Vegan?", "are there models without leather?", "not yet, we work on one for the autumn."), ("Second pair", "is there a discount for two pairs?", "no, but the delivery is free from two pairs on."), ("Wrong colour", "I ordered tan and it looks orange.", "you can send them back, the label is in your account.")], {
        "sizes": ("Sizes", "All our article numbers have UK sizes, in every market. Customers often give the size of their own country, so ask yourself which one they mean and use this table.\n\n| UK | EU | US women | US men |\n|---|---|---|---|\n| 5 | 38 | 7 | 6 |\n| 6 | 39 | 8 | 7 |\n| 7 | 40 | 9 | 8 |\n| 8 | 41.5 | 10 | 9 |\n| 9 | 43 | 11 | 10 |"),
        "exchanges": ("Exchanges", "We exchange shoes that were not worn outside within 30 days. Look at the stock first. If the wanted colour is gone, take another one only if the customer has agreed to it."), "returns": ("Returns", RETURNS), "repairs": ("Repairs", "Soles and seams are covered for two years. Soles that are simply worn down are not.")}, teams=[("Workshop", "Repairs and leather", "08:00-16:00")]),
        "Merrow Shoes", "merrowshoes.com", "13:15"),
    b066_no_stock_in_size: (STORE([("SL-BLU-42", "Slide, blue, size 42", 24.9), ("SL-BLU-40", "Slide, blue, size 40", 24.9), ("WK-BLK-42", "Work clog, black, size 42", 59.9), ("WK-BLK-41", "Work clog, black, size 41", 59.9), ("KC-RED-30", "Kids clog, red, size 30", 29.9), ("CM-5", "Set of five charms", 14.9)], [
        ("Do they shrink?", "I left my clogs in the car in summer and now they are smaller!", "the material shrinks from 50 degrees on. Sadly we cannot stretch them again."), ("Strap broken", "the strap at the back came off.", "a new pair of straps is on its way."), ("Half sizes", "do you have 42.5?", "no, take 42 for a tight fit and 43 with socks."),
        ("Charms", "can I buy a single charm?", "in our shops yes, online only in sets."), ("Smell", "they smell of rubber.", "that goes away after two days outside."), ("Student discount", "is there one?", "yes, 10 percent with a valid card.")], {
        "recommendations": ("Recommending something", "Start with the list of recommendations. It names the best model for a topic, but it is made once a night and knows nothing about sizes. Look at the stock of the right size before you name or reserve a pair.\n\nIf the recommended colour is not there in this size, take the same model in another colour that the customer likes. Keep to the order in which the customer named them."),
        "reservations": ("Reservations", "One pair for each wish, for 48 hours. Reserve only what is in stock. A pair with no stock goes on a waiting list, and that can take weeks. Use it only if the customer has asked for it."), "returns": ("Returns", RETURNS)}),
        "Klogg", "kloggshoes.com", "14:10"),
    b068_already_replaced: (STORE([("NC-30", "Night cream 30 ml", 39.0), ("CL-120", "Cleanser 120 ml", 18.0), ("SP-50", "Sun cream SPF 50", 24.0), ("DC-30", "Day cream 30 ml", 34.0), ("ZN-15", "Zinc gel 15 ml", 12.0), ("PD-60", "Cotton pads, 60 pieces", 4.5)], [
        ("Skin is red", "after three days my cheeks are red. Is that normal?", "please stop using it for three days. If it does not get better, write to our skin advisers."), ("Pause my plan", "I still have two bottles, can you pause it?", "your plan is paused for two months."), ("How much?", "how much cream do I take?", "one pump for the whole face is enough."),
        ("Address", "I am moving next week.", "the new address is in your account now."), ("Expiry date", "the date on the bottle is in two months.", "it is fine until then. After opening, use it within three months."), ("Pregnant", "can I go on with the night cream?", "please ask your doctor first. We paused your plan.")], {
        "leaks": ("Leaks and broken bottles", "If a bottle has leaked or is broken, we send a new one for free. We do not need it back.\n\nLook first whether a replacement was already made for this item. As long as that one is on the way, tell the customer when it comes and do not send another. A second replacement is fine if the first one arrived broken too, or if the carrier has reported it as lost. While the carrier is still searching, wait for the result if it comes on the same day."),
        "plans": ("Plans", "A plan sends a box every two months. Customers can pause or end it at any time in the app."), "advice": ("Questions about the skin", "We give no medical advice. Hand such questions to the **Skin advisers**.")}, teams=[("Skin advisers", "Reactions of the skin", "08:00-20:00")]),
        "Dermelle", "dermelle.com", "10:25"),
    b077_chat_then_phone: (STORE([("TN-3", "Tent for 3 persons", 129.0), ("PM-2", "Air pump", 14.9), ("SB-0", "Sleeping bag 0 degrees", 59.0), ("RN-10", "Running shoes, grey", 79.0), ("BK-26", "Mountain bike 26 inch", 349.0), ("BT-1", "Bottle 1 l", 7.9), ("YM-6", "Yoga mat 6 mm", 19.9)], [
        ("Bike does not shift", "the third gear jumps.", "bring it to the workshop in your shop, it is free in the first year."), ("Click and collect", "is my order ready in the shop?", "yes, it is at the service desk. Bring your order number."), ("Tent poles", "one pole is broken.", "we sent you a new one."), ("Points", "my points of the last purchase are missing.", "they are there after 14 days."),
        ("Group order", "we are a club and need 20 shirts.", "our team for clubs will write to you."), ("Size", "is the sleeping bag good for 1.95 m?", "take the size L, it is 2.10 m long.")], {
        "channels": ("One customer, many channels", "Chat, e-mail, phone and shop are all tickets of the same customer. People change the channel and start again at the beginning. So look at the other tickets, returns and orders of the customer before you start something new.\n\nIf a return is already there, use it. A second one for the same thing locks both of them in the warehouse."),
        "returns": ("Returns", "Customers can return things within 365 days. Start one return for each thing. The label can be sent again as often as needed."), "workshop": ("Workshop", "Every shop has a workshop for bikes and rackets. The first year is free.")}, teams=[("Workshop", "Bikes and rackets", "10:00-19:00")]),
        "Sportivo", "sportivo-shops.com", "15:35"),
    b095_brand_says_delivered: (STORE([("MG-12", "Mugs, box of 12", 96.0), ("CN-24", "Candles, box of 24", 120.0), ("PC-50", "Postcards, 50 pieces", 45.0), ("SO-20", "Soap bars, 20 pieces", 70.0), ("TT-10", "Tea towels, 10 pieces", 65.0), ("NB-15", "Notebooks, 15 pieces", 82.5)], [
        ("Minimum order", "the brand wants 200 euros for the first order, is that right?", "yes, each brand decides that. You see it at the top of its page."), ("Pay later", "how long do I have to pay?", "60 days from the day on which the goods leave."), ("Two mugs broken", "two of the twelve mugs are broken.", "the brand agreed to a refund for the two."), ("My brand page", "I cannot change my prices.", "the page was locked during an update. It works again."),
        ("First return free?", "is the first return of a brand free?", "yes, for the first order from each brand."), ("Tax number", "you ask for my tax number, why?", "we have to print it on the invoice.")], {
        "disputes": ("When a retailer and a brand disagree", "Both sides see their part of the story. We decide by what the carrier has written down, and not by the status of the order: a brand can set an order to delivered by hand.\n\n- The scans show that the parcel was handed to the retailer or picked up by them: decide for the brand.\n- The scans show anything else as the last step, such as a return to the sender: decide for the retailer.\n- If the carrier's answer to an inquiry is due on the same day, wait for it.\n\nTell the person who wrote to us how we decided and why. The other side gets a message by itself."),
        "payments": ("How brands are paid", "Brands get their money 14 days after the delivery. During a dispute we keep it."), "returns": ("Returns", RETURNS)}, teams=[("Brand success", "Questions of brands", "09:00-18:00")], oldest=60),
        "Marktly", "marktly.com", "09:55"),
    b097_printed_name: (STORE([("JS-HOME", "Home shirt", 89.9), ("JS-AWAY", "Away shirt", 89.9), ("CP-1", "Cap", 24.9), ("SC-1", "Scarf", 19.9), ("HD-2", "Hoodie", 59.9), ("BL-5", "Ball size 5", 29.9)], [
        ("When comes the new shirt?", "is there already a date for the shirt of the next season?", "it comes in July. You get a mail if you are on the list."), ("Wrong size", "the hoodie is too big.", "we started an exchange, the label is in your mailbox."), ("Gift card", "my gift card does not work.", "it had a typing mistake. We sent you a new code."), ("Ticket", "do you sell tickets too?", "no, only the club does that."),
        ("Signed ball", "is the signature real?", "yes, it comes with a certificate and a number."), ("Customs", "do I pay customs in Norway?", "yes, the parcel service asks for it at the door.")], {
        "returns": ("Returns", RETURNS + "\n\nThings that were made for one person cannot be returned. That is every article with a name or number of the customer in the field `print` of the order. The system does not stop you, so look at it before you start a return."),
        "sizes": ("Sizes", "Shirts are cut narrow. If in doubt, recommend one size more."), "game-days": ("Game days", "On game days we get three times as many messages. Answer questions about running deliveries first.")}, oldest=60),
        "Kurvenshop", "kurvenshop.com", "12:20"),
    b100_window_closes: (STORE([("BG-VEG", "Vegetable bag", 5.0), ("BG-BRD", "Bread bag", 4.0), ("BG-MIX", "Mixed bag", 6.0), ("BG-DRY", "Milk and cheese bag", 5.5), ("BG-MEA", "Meat box", 9.0)], [
        ("What is in the bag?", "is there meat in the mixed bag? I am a vegetarian.", "it can be. Take the vegetable or the bread bag."), ("Shop was closed", "the shop was already closed at half past five.", "sorry, we paid the money back and talked to the shop."), ("Best before", "the yoghurt is one day over the date.", "that is why it is so cheap. It is still good for some days if it was cold."), ("Allergy", "are there nuts in the bread?", "we cannot know that for sure, so please do not buy it with an allergy."),
        ("Too much paid", "I was charged twice.", "one of them was only a reservation, it is gone tomorrow."), ("New shop", "when do you come to the north of the city?", "in spring. You can vote for shops in the app.")], {
        "pick-up": ("Pick-up", "Each order has a time until which it can be picked up. Until then the shop keeps the bag, and you can ask the shop to keep it for 30 more minutes.\n\nWhen the time is over, the shop gives the bags to the food bank, and nobody can stop that any more. If the customer was there in time and did not get the bag, refund it at once. If the customer came too late, there is no refund.\n\nIf the bag turns up after all and the customer takes it, cancel the refund as long as it is in progress."),
        "quality": ("Quality", "The food is close to its date, but it must be good. If something is spoiled, refund the bag.")}, sites=("Mill Lane", "Harbour"), oldest=40),
        "Restwell", "restwell-food.com", "17:58"),
    b133_desk_is_closed: (STORE([("WR-200", "Wardrobe 200 cm, white", 249.0), ("SH-2", "Shelf, 2 pieces", 29.0), ("TB-140", "Table 140 cm, oak", 199.0), ("CH-4", "Chairs, set of 4", 160.0), ("BD-160", "Bed 160 cm", 279.0), ("LP-1", "Floor lamp", 39.0), ("RG-2", "Rug 2 x 3 m", 119.0)], [
        ("Screws missing", "there are only seven screws in the bag and I need eight.", "we sent you a new bag. It is a letter, so look in your letter box."), ("Paint", "what colour is the white exactly?", "it is close to RAL 9003."), ("Old sofa", "do you take my old sofa with you?", "yes, for 40 dollars if you book it two days before."), ("Assembly", "can somebody build it for me?", "yes, you can book that with the delivery. A wardrobe costs 89 dollars."),
        ("Too heavy", "how heavy is the bed?", "it comes in three boxes, the heaviest has 31 kg."), ("Scratch", "the table has a scratch.", "you can keep it with 20 percent off, or we bring a new one.")], {
        "evening": ("In the evening and at night", "The chat is open until midnight, but the other teams are not there: their hours are on the page Who does what. A ticket that you hand to a closed team lies there without anybody looking at it, and is lost in the morning queue.\n\nSo if only another team can help and it is closed, book a callback at a time when the customer can be reached, the earliest one that fits. Then answer the customer and set the ticket to pending."),
        "deliveries": ("Large deliveries", "The day of a large delivery can be changed only by the **Delivery desk**, because it plans the trucks. Nobody else sees the free places."), "returns": ("Returns", RETURNS)}, teams=[("Delivery desk", "Days of large deliveries", "08:00-18:00")], currency="USD"),
        "Hemby", "hemby-home.com", "21:40"),
    b142_artwork_pending: (STORE([("BC-500", "Business cards, 500 pieces", 39.0), ("FL-A5", "Flyers A5, 1000 pieces", 74.0), ("PO-A2", "Poster A2, 10 pieces", 49.0), ("ST-100", "Stickers, 100 pieces", 25.0), ("RU-1", "Roll-up banner", 89.0), ("BR-8", "Brochure, 8 pages, 100 pieces", 119.0)], [
        ("Colours look different", "the blue is darker than on my screen.", "screens show light, paper does not. For a certain colour, give us the Pantone number."), ("Which file?", "can I send a Word file?", "please export it as PDF. We need 3 mm more on each side."), ("Reprint", "I need the same cards again.", "you can order them again in your account, with the same file."), ("Paper", "is the paper recycled?", "the 300 g paper is, the coated one is not."),
        ("Express", "how fast is express?", "two working days after you have approved the proof."), ("Spelling mistake", "I found a mistake after I approved it.", "the print had started already. We can print it again for half the price.")], {
        "proofs": ("Proofs", "Before we print, the customer gets a picture of the print and has to approve it. We cannot do that for the customer, not even if it is urgent or if they say that the file is fine: mistakes in the file are paid by whoever approved it.\n\nMany of these mails end in the spam folder. If a customer has not answered, send the proof again and set the ticket to pending."),
        "printing": ("Printing", "Start the print only when the order is `approved`. It takes two working days, and the delivery one more. A print cannot be stopped."), "returns": ("Returns", "Prints cannot be returned. If we made a mistake, we print again for free.")}, teams=[("Prepress", "Files and colours", "07:00-19:00")], oldest=60),
        "Druckwerk Nord", "druckwerk-nord.com", "10:05"),
    b158_parcel_divided: (STORE([("SE-50", "Serum 50 ml", 62.0), ("SH-250", "Shampoo 250 ml", 11.9), ("MA-12", "Mascara", 16.9), ("LI-4", "Lipstick, coral", 14.9), ("HC-200", "Hair mask 200 ml", 13.5), ("PF-30", "Perfume 30 ml", 48.0)], [
        ("Which shade?", "I have dark blond hair, which colour fits?", "try 7.1, or do the test on our website."), ("Sample missing", "there was no sample in my box.", "they are added as long as we have some. We sent you one."), ("Animals", "do you test on animals?", "no, not since 1989."), ("Lid broken", "the lid of the mask is broken.", "a new one is on its way, please keep the old one."),
        ("Newsletter code", "the code for ten percent does not work.", "it is valid from 40 euros on."), ("Subscription", "can I get the shampoo every two months?", "not yet, but we are working on it.")], {
        "missing-parcels": ("Missing parcels", "Look at all shipments of the order and at their scans. The carrier sometimes divides a box on the way. Then the second part has its own number and its own scans.\n\n- Last scan less than seven days ago: the parcel moves. Tell the customer where it is.\n- Last scan seven or more days ago: open an inquiry for this shipment, tell the customer, and set the ticket to pending. Send no replacement and no refund before the carrier has answered.\n- The carrier says that it is lost: send a replacement."),
        "returns": ("Returns", RETURNS + " Opened cosmetics cannot be returned.")}, teams=[("Beauty advisers", "Which product fits", "09:00-20:00")], oldest=60),
        "Maison Clairvue", "maisonclairvue.com", "11:50"),
    b171_two_sellers: (STORE([("CL-LMP", "Desk lamp", 22.0), ("VH-PLT", "Plant pot 20 cm", 11.5), ("NT-CBL", "USB-C cable 2 m", 8.9), ("PL-PWR", "Power strip, 6 sockets", 17.0), ("CL-SHD", "Lamp shade", 15.0), ("VH-HSE", "Garden hose 15 m", 24.0)], [
        ("Seller asks for a transfer", "the seller wants me to pay by bank transfer outside of the site.", "please never do that. We have locked the seller."), ("Rating", "can I change my rating?", "yes, within 60 days."), ("Not as in the picture", "the lamp is much smaller.", "the measures are in the text, but you can return it for free."), ("Two parcels", "why do I pay postage twice?", "your things came from two sellers."),
        ("Sell something", "how do I become a seller?", "you need a tax number and a bank account in the name of the firm."), ("Invoice", "the seller sends no invoice.", "we asked the seller to do it within two days.")], {
        "claims": ("Claims against sellers", "If something is dangerous, open a claim for the order at once, the customer does not have to ask the seller first. If it is broken or not as described, open one if the seller does not answer within two days. Every order belongs to one seller. Many things on our site have nearly the same name, so look at the seller in the items of the order and not only at the name.\n\nIf no claim can be opened because the account of the seller is locked, pay the customer from our protection fund."),
        "sellers": ("Sellers", "Sellers are other firms. We do not give out their phone numbers or addresses."), "returns": ("Returns", RETURNS)}, teams=[("Seller safety", "Fraud by sellers", "08:00-20:00")], prefix="ML", oldest=60),
        "Mercanda", "mercanda.com", "16:15"),
    b180_quote_after_inspection: (STORE([("CX4-B", "Corvus X4, used, excellent", 829.0), ("CX2-G", "Corvus X2, used, good", 469.0), ("LX35", "Lynx 35 mm lens, used", 379.0), ("LX50", "Lynx 50 mm lens, used", 249.0), ("BAT-X", "Battery for Corvus X", 39.0), ("BAG-M", "Camera bag, medium", 45.0)], [
        ("Shutter count", "how many pictures has the camera taken?", "you find the number on the page of each camera. This one has 14,200."), ("Dust in the lens", "I see dust inside the lens.", "a little is normal and does not show. If you do not like it, send it back within 14 days."), ("Box and papers", "does it come with the original box?", "only if the page says so."), ("How long is it valid?", "how long is an offer valid?", "14 days, if the camera is as described."),
        ("Pick up", "do you pick the camera up?", "yes, for free. Book it in your account."), ("Second battery", "does the X4 come with a battery?", "yes, with one battery and a charger.")], {
        "buying": ("Buying cameras from customers", "The first offer is based on what the seller tells us. When the camera is here, the workshop checks it. If the condition is another one than the seller has said, the first offer is no longer valid, whatever its date says.\n\nThen send a new offer: the price is in the list of buying prices, for the condition after the check. Explain what the workshop has found, and set the ticket to pending. Pay only when the seller has accepted the new offer. If the seller does not want it, we send the camera back for free."),
        "conditions": ("Conditions", "- **like new**: no marks at all\n- **excellent**: light marks from use\n- **good**: marks or a small fault that does not change the pictures"), "returns": ("Returns", "Buyers can return a camera within 14 days.")}, teams=[("Workshop", "Checks and repairs", "08:00-17:00")]),
        "Blende Acht", "blende-acht.com", "10:50"),
    b222_bought_abroad: (STORE([("GS-3", "Gift set Calm", 34.9), ("CD-1", "Candle holder, glass", 19.9), ("CN-2", "Candle, cherry", 21.9), ("HC-70", "Hand cream 70 ml", 9.9), ("SF-200", "Shower foam 200 ml", 8.9), ("TE-20", "Tea, 20 bags", 7.5)], [
        ("Refill", "is there a refill for the room spray?", "yes, since this month."), ("Smell", "which one smells of cherry?", "the pink line. You can try it in every shop."), ("Points", "my points are gone.", "they end after two years. We gave them back to you once."), ("Pump broken", "the pump of the hand cream does not work.", "we sent a new one."),
        ("Shop hours", "is the shop in the station open on Sunday?", "yes, from 9 to 20."), ("Gift wrap", "do you wrap presents?", "in the shop for free, online for 3 euros.")], {
        "returns-by-country": ("Returns by country", "What counts is the country of the shop where something was bought, not where the customer lives. It is in the field `market` of the order. The days run from the day of the order.\n\n| Bought in | Days | Opened products |\n|---|---|---|\n| DE | 30 | yes |\n| NL | 30 | yes |\n| GB | 28 | no |\n| FR | 14 | no |\n\nIf the days are over and the product is not opened, send a voucher with its price as a favour. The system does not check the days."),
        "damaged": ("Damaged products", "If something arrives broken, we send a new one for free, in all countries and also after the days for returns."), "members": ("Members", "Members get a small present in the month of their birthday.")}, oldest=100),
        "Ondine", "ondine-home.com", "14:45"),
    b237_two_warranties: (STORE([("CP-400", "CrispPro 400", 249.0), ("CP-400S", "CrispPro 400 S", 179.0), ("VS-1", "Vortex Stick", 399.0), ("BL-900", "Blend 900", 149.0), ("FL-3", "Filters, set of 3", 29.0), ("BK-4", "Basket for CrispPro", 35.0)], [
        ("Filter", "how often do I wash the filter?", "once a month, with cold water. Let it dry for a day."), ("Basket peels", "the coating of the basket comes off.", "a new basket is on its way."), ("Loud", "the blender is very loud.", "85 decibels are normal at full speed."), ("Manual", "I lost the manual.", "you find all manuals on our website under Support."),
        ("Dishwasher", "can the basket go into the dishwasher?", "yes, in the upper part."), ("Which one?", "which stick is good for dog hair?", "the Vortex with the brush for pets.")], {
        "warranty": ("Warranty", "| Appliance | Years |\n|---|---|\n| CrispPro 400 | 5 |\n| CrispPro 400 S | 2 |\n| Vortex Stick | 3 |\n| Blend 900 | 2 |\n\nThe names are easy to mix up, and customers often leave the last letter out. The registration shows the exact model and the day on which it was bought. If the warranty is over, we repair for a flat price of 59 dollars, but only if the customer agrees to pay."),
        "repairs": ("Repairs", "Every repair starts with an order for the registered appliance. The customer gets an empty box, and has the appliance back after about two weeks."), "returns": ("Returns", RETURNS)}, teams=[("Repair centre", "Repairs that take too long", "07:00-15:00")], currency="AUD", sites=("Sydney", "Auckland")),
        "Tallowood", "tallowood-home.com", "09:35"),
}

