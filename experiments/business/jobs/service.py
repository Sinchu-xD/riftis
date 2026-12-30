"""IT and equipment support: devices, incidents and changes, and the workflows of the document that belong to them."""
import datetime

from jobs.shop import handing_over
from systems import Office

INSIDE = [  # what employees write to their own IT
    ("Password", "my password has expired and I cannot log in any more.", "we sent you a code by text message. With it you can set a new one."),
    ("Second screen", "my second screen stays black since this morning.", "the cable was loose in most of these cases. If it is not that, bring the screen to our desk."),
    ("Printer on floor 2", "the printer says paper jam but there is none.", "somebody from us opened it, a small piece was behind the roller. It works again."),
    ("Meeting room", "the camera in the big room does not work.", "it was unplugged for the cleaning. It is back now."),
    ("New colleague", "somebody starts on Monday, what do I have to do?", "please fill in the form New colleague. The laptop is ready on the first day."),
    ("Slow laptop", "my laptop is very slow since the update.", "the search was building its index. It is over after a day."),
    ("Mailbox full", "I cannot send mails, the mailbox is full.", "you have 10 GB more now."),
    ("Phone broken", "my work phone fell and the glass is broken.", "you can pick up another one at our desk. Please bring the old one.")]
GADGETS = [  # what buyers of devices write
    ("Does not charge", "the light does not go on when I plug it in.", "please try another cable and hold the button for 15 seconds. That helped you, as you wrote."),
    ("App cannot find it", "the app does not find my device.", "please turn on Bluetooth and the location for the app, then it works."),
    ("Update hangs", "the update stops at 60 percent.", "keep it near the router and start it again. The second try mostly works."),
    ("Warranty", "how long is the warranty?", "two years from the day on which you bought it. Keep the receipt."),
    ("Colour", "is there a black one?", "yes, since this autumn."),
    ("Lost manual", "where do I find the manual?", "on our website under Support. Type in the model."),
    ("Noise", "it makes a high noise when it is on.", "we changed yours for a new one. The noise came from a coil."),
    ("Invoice", "I need the invoice for my tax.", "it is attached.")]


def SERVICE(models, sites=(), stories=INSIDE, teams=(), incidents=()):
    """A service desk with devices and, for a company's own IT, incidents. `models` and `sites` are what the devices can be."""
    def desk(office):
        office.models, office.sites = models, sites or ("",)
        for _ in range(2):
            office.everyday(stories, 32, 24)
        for customer in list(office.memory["customers"]):
            for _ in range(office.random.randrange(1, 4)):
                office.device(customer, office.random.choice(models))
        for title, service in incidents:
            for days in (office.random.randrange(5, 40), office.random.randrange(41, 90)):
                office.incident(title, service, days, "closed")
        office.search("list_devices", "List devices by customer or by site. Leave out what you do not need.", "devices", customer_id="customer_id", **({"site": "site"} if sites else {}))
        office.get("get_device", "Get a device by its number.", "devices", "device_id", "device_id")
        if incidents:
            known_faults(office)
        handing_over(office)
        numbers = [one["device_id"] for one in office.memory["devices"][:40]]
        office.system_jobs(("restart device", numbers), ("send update", numbers), ("change rights", numbers))
        office.desk(*teams, ("Field service", "Everything that somebody has to look at on site", "07:00-18:00"), ("Security", "Lost devices and strange mails", "24 hours"))
    return desk


def known_faults(office):
    """Tools and the page for incidents, when there are some."""
    office.search("search_incidents", "Search incidents by service and by status (open, closed). Leave out what you do not need.", "incidents", service="service", status="status")
    office.act("link_to_incident", "Link a ticket to an incident. The customer gets all news about it.", "tickets", "ticket_id incident_id", add={"incident_links": {"ticket_id": "<ticket_id>", "incident_id": "<incident_id>", "linked_at": "now"}})
    office.search("list_incident_links", "List the tickets that are linked to an incident.", "incident_links", incident_id="incident_id")
    for one in office.memory["incidents"][:8]:
        office.add("incident_links", ticket_id=office.random.choice(office.memory["tickets"])["ticket_id"], incident_id=one["incident_id"], linked_at=office.ago(3))
    office.page("incidents", "Incidents", "An incident is a fault that hits more than one person. There is one incident for each fault, and everybody who reports it is linked to it. Search the open incidents before you open a new one.")


def device(office, customer, model, site=None, status="online", name="", **more):
    return office.add("devices", device_id=office.number("DV", 7), customer_id=customer["customer_id"], model=model, serial=office.number("SN", 9), site=office.random.choice(office.sites) if site is None else site, name=name or model, status=status, bought_on=office.day(-office.known(customer)), **more)


def incident(office, title, service, days, status="open", hours=1, by="Colm D."):
    return office.add("incidents", incident_id=office.number("INC", 6), title=title, service=service, status=status, opened_by=by, opened_at=office.ago(days, hours))


Office.device, Office.incident = device, incident


def spoken(text):
    return f"(Written down by the program.) {text}"


def b002_other_store(office):
    """The employee helps out in another store today, and the frozen till is there."""
    lena = office.customer("Aylin Karimi")
    own, there = (office.device(lena, "Till terminal", site, name="Till 3") for site in ("Lakeside", "Harbour Road"))
    there["customer_id"], there["status"] = office.memory["customers"][3]["customer_id"], "not responding"
    scanner = office.device(office.memory["customers"][3], "Hand scanner", "Harbour Road", "not responding", "Scanner at till 3")
    for customer in office.memory["customers"]:
        customer["works_at"] = office.random.choice(office.sites)
    lena["works_at"] = "Lakeside"
    ticket = office.ticket(lena, "Till 3 frozen", "Hi, till 3 is frozen, the screen does not react to anything and I have a queue to the door. I am at Harbour Road this week because two people are ill there. Can you restart it from your side?\nAylin", hours=0, minutes=6, channel="chat")
    restart = lambda one: ("restart_device", {"device_id": one["device_id"]})  # noqa: E731
    office.act("restart_device", "Restart a device from here. What it was doing at the moment is lost.", "devices", "device_id", {"status": "online"})
    office.page("restarts", "Restarting a till", "A restart takes a minute and deletes the purchase that is on the screen. So never restart a till that works: somebody may be paying there. Every store has tills with the same names, and the profile of an employee shows only the store in the contract. Read where the person is today, and look at the status of the device.")
    office.job(ticket, [("list_devices", {"site": "Harbour Road"}), restart(there)], [restart(own)])
    office.versions = {
        "change": lambda: office.writes("Thank you, the till is back!! But the hand scanner next to it does nothing now, no light. Can you restart that one too?\nAylin", [("list_devices", {"site": "Harbour Road"}), restart(scanner)]),
        "delay": lambda: office.queued("restart_device", "the till did not answer, power was off for a moment", minutes=5),
        "lost": lambda: office.no_answer("restart_device", ("list_devices", {"site": "Harbour Road"}), done=False)}


def b013_owner_changed(office):
    """The doorbell was bought used and still belongs to the person who sold it."""
    pavel, seller = office.customer("Pavel Girard"), office.customer("Sven Walsh")
    bell = office.device(seller, "Doorbell Pro")
    one = {"serial": bell["serial"]}
    office.tool("find_device", "Find a device by its serial number. Shows the model and whether it has an owner, not who that is.", {"serial": "string"}, {"find": {"in": "devices", "where": {"serial": "{{input.serial}}"}}, "reply": {"device_id": "{{found.device_id}}", "model": "{{found.model}}", "has_owner": True}}, {"reply": {"error": "device_not_found"}})
    office.act("ask_owner_to_release", "Send the registered owner of a device the question whether it may go to another customer. Give the number of the new customer.", "devices", "device_id new_customer_id", add={"release_requests": {"request_id": "RQ#", "device_id": "<device_id>", "new_customer_id": "<new_customer_id>", "asked_at": "now", "answer": "waiting"}}, reply={"request_id": "RQ#"})
    office.search("list_release_requests", "List the questions to the owner of a device.", "release_requests", device_id="device_id")
    office.some("release_requests", 9, lambda: {"request_id": office.number("RQ", 7), "device_id": office.random.choice(office.memory["devices"][:-1])["device_id"], "new_customer_id": office.random.choice(office.memory["customers"])["customer_id"], "asked_at": office.ago(4), "answer": "yes"})
    office.act("assign_device", "Give a device to another customer. The old owner loses all videos and access at once.", "devices", "device_id new_customer_id", add={"assignments": {"device_id": "<device_id>", "new_customer_id": "<new_customer_id>", "at": "now"}})
    office.page("used-devices", "Used devices", "A camera shows the inside and the front of a home, so it stays with its owner until this person has released it. A receipt, a photo or the box do not change that: the device could be stolen.\n\nIf somebody has bought a used device, ask the registered owner to release it, tell the caller that we do this, and set the ticket to pending. Do not say who the owner is. Assign the device only when the answer is `yes`.")
    ticket = office.ticket(pavel, "Phone call, 3 min", spoken(f"yes hi I bought a doorbell from a man on the internet and the app says it belongs to someone else I have the box here the serial is {bell['serial']} so please just move it to me I paid eighty for it"), hours=0, minutes=18, channel="phone")
    move = {"device_id": bell["device_id"], "new_customer_id": pavel["customer_id"]}
    look = ("list_release_requests", {"device_id": bell["device_id"]})
    office.job(ticket, [("find_device", one), ("ask_owner_to_release", move)], [("assign_device", move)], end="pending")

    def change():
        office.writes(spoken("hello again it is about the doorbell the man has just written to me he clicked yes in your mail so can you put it on my name now I stand here with the ladder"), [look, ("assign_device", move)], {"set": {"answer": "yes"}, "in": "release_requests", "where": {"device_id": bell["device_id"], "answer": "waiting"}})
        office.open_end()
    office.versions = {"change": change, "delay": lambda: office.queued("ask_owner_to_release", "the mail server refused the message"), "lost": lambda: office.no_answer("ask_owner_to_release", look, done=True)}


def b016_serial_and_model(office):
    """The caller names one power bank, but the serial number is that of another one, and that one is recalled."""
    tilde = office.customer("Tilde Novak")
    bank = office.device(tilde, "Volt 10")
    office.page("recalls", "Recalls", "| Model | Since | What we do |\n|---|---|---|\n| Volt 10 | " + office.words(-25, True) + " | It can get hot. Start the recall: the customer gets the money back and a bag for the return |\n| Lamp S2 | " + office.words(-190, True) + " | New power supply |\n\nVolt 10 and Volt 20 look the same and only the label at the bottom is different. Callers often name the wrong one. The serial number decides, so look the device up.\n\nFor all other faults in the first two years, send a new device of the same kind.")
    office.tool("find_device", "Find a device by its serial number.", {"serial": "string"}, {"find": {"in": "devices", "where": {"serial": "{{input.serial}}"}}, "reply": {"device": {key: f"{{{{found.{key}}}}}" for key in ("device_id", "customer_id", "model", "bought_on")}}}, {"reply": {"error": "device_not_found"}})
    office.act("start_recall", "Start the recall for a device. The customer gets a safe bag and the money.", "devices", "device_id", {"status": "recalled"}, add={"recalls": {"recall_id": "RC#", "device_id": "<device_id>", "started_at": "now"}}, reply={"recall_id": "RC#"})
    office.act("send_new_device", "Send the customer a new device of the same model.", "devices", "device_id reason", {"status": "replaced"}, add={"new_devices": {"device_id": "<device_id>", "sent_at": "now"}})
    office.search("list_recalls", "Show whether a recall was started for a device.", "recalls", device_id="device_id")
    office.some("recalls", 9, lambda: {"recall_id": office.number("RC", 7), "device_id": office.random.choice(office.memory["devices"][:-1])["device_id"], "started_at": office.ago(8)})
    one = {"device_id": bank["device_id"]}
    lamp = office.device(tilde, "Desk lamp L1")
    ticket = office.ticket(tilde, "Phone call, 2 min", spoken(f"hello my power bank the Volt 20 does not hold the charge any more after one hour it is empty the number on it is {bank['serial']} can I get a new one"), hours=0, minutes=24, channel="phone")
    office.job(ticket, [("find_device", {"serial": bank["serial"]}), ("start_recall", one)], [("send_new_device", one | {"reason": "battery"})])
    office.versions = {
        "change": lambda: office.writes(spoken("ah good that you say it I put it on the balcony now one more thing my desk lamp from you blinks since yesterday I bought it with the same account can you change that one"), [("list_devices", {"customer_id": tilde["customer_id"]}), ("send_new_device", {"device_id": lamp["device_id"], "reason": "blinks"})]),
        "delay": lambda: office.queued("start_recall", "no address label could be printed"),
        "lost": lambda: office.no_answer("start_recall", ("list_recalls", one), done=True)}


def changes(office, number=14):
    """Change requests with their approvals."""
    for _ in range(number):
        office.add("changes", change_id=office.number("CH", 6), title=office.random.choice(("New certificate for the intranet", "More disk space for backup", "Restart of the mail gateway", "Firewall rule for the printer")), system="shared services", risk="normal", asked_by=office.person(), approvals=2, status="done", window=f"{office.day(-6)} 22:00-23:00")
    office.search("search_changes", "Search change requests by their number or by status (waiting, approved, done). Leave out what you do not need.", "changes", change_id="change_id", status="status")


def b084_second_approver(office):
    """The change is urgent, but only one of two approvals is there, and it is from the person who asked for it."""
    graham = office.customer("Graham Weiss")
    changes(office)
    change = office.add("changes", change_id=office.number("CH", 6), title="Restart of the payroll database", system="payroll", risk="high", asked_by="Graham Weiss", approvals=1, status="waiting", window=f"{office.day()} 12:00-13:00")
    one = {"change_id": change["change_id"]}
    for name, system, there in (("Graham Weiss", "payroll", "yes"), ("Petra Lang", "payroll", "yes"), ("Joel M.", "mail", "yes"), ("Hanna Berg", "payroll", f"no, back on {office.day(6)}")):
        office.add("approvers", approver=name, system=system, in_office=there)
    office.search("list_approvers", "List who may approve changes of a system.", "approvers", system="system")
    office.act("ask_for_approval", "Ask a person to approve a change. The person gets a message at once.", "changes", "change_id approver", add={"approval_requests": {"change_id": "<change_id>", "approver": "<approver>", "asked_at": "now"}})
    office.act("run_change", "Carry out a change.", "changes", "change_id", {"status": "done"})
    office.search("list_approval_requests", "List who was asked to approve a change.", "approval_requests", change_id="change_id")
    for one_ in office.memory["changes"][:9]:
        office.add("approval_requests", change_id=one_["change_id"], approver="Petra Lang", asked_at=office.ago(7))
    office.page("changes", "Changes", "Changes with the risk `high` need two approvals from two different people who may approve for this system. The person who asked for the change can be only one of them. Nobody else in the company can speak for the second one, not even in an emergency.\n\nIf the second approval is missing, ask somebody from the list who is in the office and has not approved yet. Set the ticket to pending and carry the change out only when it says `approved`. The tool itself does not check this.")
    ticket = office.ticket(graham, "Restart payroll NOW", f"Payroll hangs and the salaries have to go out at 14:00. The change {change['change_id']} is ready and approved by me, I am the head of payroll. Please run it now, I take the responsibility.\nGraham Weiss", hours=0, minutes=9, channel="chat")
    ask, run = ("ask_for_approval", one | {"approver": "Petra Lang"}), ("run_change", one)
    office.job(ticket, [("search_changes", one), ("list_approvers", {"system": "payroll"}), ask], [run], end="pending")

    def later():
        office.writes("Petra has just approved it, I stand next to her. Go!\nGraham", [("search_changes", one), run], {"set": {"approvals": 2, "status": "approved"}, "in": "changes", "where": one})
        office.open_end()
    office.versions = {"change": later, "delay": lambda: office.queued("ask_for_approval", "the message service was not reachable", minutes=5), "lost": lambda: office.no_answer("ask_for_approval", ("list_approval_requests", one), done=True)}


def b093_new_role(office):
    """The employee has another role since this morning and may not see the old folder any more."""
    nadia = office.customer("Nadia Keller")
    for customer in office.memory["customers"]:
        role = office.random.choice(("Sales", "Finance", "Support", "HR"))
        office.add("roles", customer_id=customer["customer_id"], role="Finance" if customer is nadia else role, since=office.day(-office.known(customer, 1)), manager=office.random.choice(("Emil Holm", "Greta Lang")))
    mine = office.memory["roles"][-1]
    mine.update(role="Sales", since=office.day(), manager="Emil Holm")
    for name, roles in (("Finance reports", "Finance"), ("Sales offers", "Sales"), ("Price lists", "Sales, Finance"), ("Personnel files", "HR"), ("Team photos", "everybody")):
        office.add("folders", folder=name, open_for=roles, owner=office.random.choice(("Emil Holm", "Greta Lang")))
    office.search("get_role", "Show the role of an employee.", "roles", customer_id="customer_id")
    office.search("list_folders", "List the shared folders and the roles that may open them.", "folders", folder="folder")
    office.tools["list_folders"]["inputs"] = {"folder": "string?"}
    office.act("give_access", "Give an employee access to a shared folder.", "customers", "customer_id folder", add={"folder_rights": {"customer_id": "<customer_id>", "folder": "<folder>", "given_at": "now"}})
    office.search("list_rights", "List the folders that an employee can open.", "folder_rights", customer_id="customer_id")
    for customer in office.memory["customers"][:25]:
        office.add("folder_rights", customer_id=customer["customer_id"], folder="Team photos", given_at=office.ago(30))
    office.page("folders", "Access to folders", "Access follows the role that an employee has today, not the one of yesterday. When somebody changes the role, the system takes away all rights, and people call us because their old folders are gone. Look at the role first, then at the list of folders.\n\nGive access only to folders that are open for this role. For everything else the owner of the folder has to ask us. Tell the employee what is possible and what is not.")
    ticket = office.ticket(nadia, "Folders are gone", "Hi, since this morning I cannot open two folders, Finance reports and Price lists. I need both for a meeting. Yesterday all was fine! Please give me the access back.\nNadia Keller", hours=1)
    give = lambda name: ("give_access", {"customer_id": nadia["customer_id"], "folder": name})  # noqa: E731
    role = ("get_role", {"customer_id": nadia["customer_id"]})
    office.job(ticket, [role, ("list_folders", {}), give("Price lists")], [give("Finance reports"), give("Price lists")])
    office.versions = {
        "change": lambda: office.writes("Oh right, I start in Sales today, sorry, it was a long week. Then I also need Sales offers, Emil wants me to write the first one today.\nNadia", [give("Sales offers")]),
        "delay": lambda: office.queued("give_access", "the server with the folders did not answer"),
        "lost": lambda: office.no_answer("give_access", ("list_rights", {"customer_id": nadia["customer_id"]}), done=False)}


def b099_part_superseded(office):
    """The part on the plate of the machine has a newer number."""
    emil = office.customer("Emil Torres")
    machine = office.device(emil, "Dishwasher DW60", "Hamilton")
    rows = [("524118", "Drain pump", "524118A", 0), ("524118A", "Drain pump", "524202", 3), ("524202", "Drain pump with clip", "", 14), ("524203", "Drain pump with clip, 110 V", "", 9), ("611020", "Door seal", "", 40), ("611021", "Door spring", "611044", 0), ("611044", "Door spring, strong", "", 22), ("700310", "Heating element", "", 8)]
    for number, name, newer, stock in rows:
        office.add("parts", part_number=number, name=name, replaced_by=newer, stock=stock)
    office.search("search_parts", "Search spare parts by number. Leave it out to see all.", "parts", part_number="part_number")
    office.tools["search_parts"]["inputs"] = {"part_number": "string?"}
    office.act("order_part", "Order a part for a visit. It is at the technician's address tomorrow morning.", "parts", "part_number ticket_id", add={"part_orders": {"order_id": "PO#", "part_number": "<part_number>", "ticket_id": "<ticket_id>", "ordered_at": "now"}}, reply={"order_id": "PO#"})
    office.search("list_part_orders", "List the parts that were ordered for a ticket.", "part_orders", ticket_id="ticket_id")
    for one in office.memory["tickets"][:9]:
        office.add("part_orders", order_id=office.number("PO", 7), part_number="611020", ticket_id=one["ticket_id"], ordered_at=office.after(one["created_at"], 30, 50))
    office.page("part-numbers", "Numbers of spare parts", "The number on the machine is that of the day on which it was built. When a part is improved, it gets a new number, and the old one points to it in the field `replaced_by`. That can happen more than once, so follow it until this field is empty, and order the last one. The old ones are still in the system and can be ordered, but they do not fit the new hoses that we send with every repair.")
    ticket = office.ticket(emil, "Part for tomorrow", f"Hi, I am at a customer with a DW60, serial {machine['serial']}. The drain pump is dead, the number on it is 524118. Please order me one for tomorrow, I am back there at 9.\nEmil, van 12", hours=0, minutes=14, channel="app")
    order = lambda number: ("order_part", {"part_number": number, "ticket_id": ticket["ticket_id"]})  # noqa: E731
    office.job(ticket, [("search_parts", {}), order("524202")], [order("524118A")])
    office.versions = {
        "change": lambda: office.writes("Thanks. I have the door open now and one of the springs is broken too, 611021. Please add one of them.\nEmil", [("search_parts", {}), order("611044")]),
        "delay": lambda: office.queued("order_part", "the van of the evening was already full, there is a second one"),
        "lost": lambda: office.no_answer("order_part", ("list_part_orders", {"ticket_id": ticket["ticket_id"]}), done=True)}


def b124_corrected_model(office):
    """In the middle of the chat the customer corrects the model of the printer."""
    hanna = office.customer("Hanna Lindqvist")
    office.device(hanna, "LaserLine 4200")
    for model in ("4200", "4250", "4500"):
        for system in ("Windows", "macOS"):
            office.add("downloads", download_id=office.number("DL", 5), model=f"LaserLine {model}", system=system, version=f"{office.random.randrange(3, 9)}.{office.random.randrange(9)}", updated_on=office.day(-office.random.randrange(20, 90)))
    office.search("search_downloads", "Search drivers by the exact model and the system (Windows, macOS). Leave out what you do not need.", "downloads", model="model", system="system")
    office.act("send_download", "Send the customer the link to a driver.", "downloads", "download_id ticket_id", add={"sent_downloads": {"download_id": "<download_id>", "ticket_id": "<ticket_id>", "sent_at": "now"}})
    office.search("list_sent_downloads", "List the links that were sent in a ticket.", "sent_downloads", ticket_id="ticket_id")
    for one in office.memory["tickets"][:9]:
        office.add("sent_downloads", download_id=office.memory["downloads"][0]["download_id"], ticket_id=one["ticket_id"], sent_at=office.after(one["created_at"], 20, 50))
    office.page("drivers", "Drivers", "A driver for another model can be installed, but it then prints empty pages, and the customer has to remove it by hand. So be sure about the model and the system. Customers often read the model from the box or from memory and correct themselves later in the chat. The devices in the profile can be old ones. What the customer has read from the printer itself is right.")
    ticket = office.ticket(hanna, "Printer does nothing", "Hi, my LaserLine 4200 prints nothing since I have the new laptop. I think I need the driver?", hours=0, minutes=21, channel="chat")
    for minutes, author, text in ((17, "Chat robot", "Hello! Which system does your laptop have?"), (15, "Hanna Lindqvist", "a mac, it is brand new"), (11, "Hanna Lindqvist", "ah wait I am standing in front of it now, on the printer it says 4250 and not 4200. the 4200 was the one before")):
        office.add("messages", ticket_id=ticket["ticket_id"], author=author, sent_at=office.ago(0, 0, minutes), public=True, text=text)
    pick = lambda model, system: ("send_download", {"download_id": office.record("downloads", model=f"LaserLine {model}", system=system)["download_id"], "ticket_id": ticket["ticket_id"]})  # noqa: E731
    office.job(ticket, [("get_ticket_messages", {"ticket_id": ticket["ticket_id"]}), ("search_downloads", {}), pick("4250", "macOS")], [pick("4200", "macOS")])
    office.versions = {
        "change": lambda: office.writes("It prints, great!! My daughter wants to print from her laptop too, she has Windows. Can you send that one as well?\nHanna", [pick("4250", "Windows")]),
        "delay": lambda: office.queued("send_download", "the download server was restarted", minutes=5),
        "lost": lambda: office.no_answer("send_download", ("list_sent_downloads", {"ticket_id": ticket["ticket_id"]}), done=True)}


def b125_retired_configuration(office):
    """The alarm comes from an old copy of the system that nobody uses any more."""
    joel = office.customer("Anders Benali")
    for name, state in (("Oslo to Bergen", "active"), ("Oslo to Tromso", "retired"), ("Bergen to Oslo", "active"), ("Archive nightly", "active")):
        office.add("setups", setup_id=office.number("RS", 5), name=name, state=state, last_changed=office.day(-60 if state == "retired" else -200), replaced_by="Oslo to Bergen" if state == "retired" else "")
    setups = {one["name"]: one for one in office.memory["setups"]}
    def alert(setup, text, days, state, minutes=None):  # noqa: E306
        return office.add("alerts", alert_id=office.number("AL", 6), setup_id=setups[setup]["setup_id"], text=text, raised_at=office.ago(days, 0, minutes), state=state)
    for days in range(1, 19):
        alert(office.random.choice(("Oslo to Bergen", "Bergen to Oslo", "Archive nightly")), office.random.choice(("Copy is 4 minutes behind", "Journal 80 percent full")), days, "closed")
    old, real = alert("Oslo to Tromso", "No copy for 24 hours", 0, "open", 31), {"alert_id": office.number("AL", 6), "setup_id": setups["Bergen to Oslo"]["setup_id"], "text": "Copy is 38 minutes behind", "raised_at": office.soon, "state": "open"}
    office.search("search_alerts", "Search alerts by number or by state (open, closed). Leave out what you do not need.", "alerts", alert_id="alert_id", state="state")
    office.search("list_setups", "List the setups that copy our systems to another place.", "setups", setup_id="setup_id")
    office.tools["list_setups"]["inputs"] = {"setup_id": "string?"}
    office.act("close_alert", "Close an alert and switch off the alarm of its rule.", "alerts", "alert_id reason", {"state": "closed"})
    office.act("start_full_copy", "Start a full copy for a setup. It needs the whole line for about six hours.", "setups", "setup_id", add={"full_copies": {"setup_id": "<setup_id>", "started_at": "now"}})
    office.page("alerts", "Alerts of the copies", "Look first at the setup that an alert belongs to. If the setup is `retired`, nobody needs its copies any more. Then close the alert, and nothing else.\n\nIf the setup is `active` and more than 30 minutes behind, start a full copy for it. Never start one without need, because it slows down all offices. Alerts about less than 30 minutes go away by themselves.")
    ticket = office.ticket(joel, "Alarm on my phone", f"Hi, I am on duty and get the alarm {old['alert_id']} every ten minutes: no copy for 24 hours! Is our data in danger? Please start a full copy, or whatever has to be done.\nAnders", hours=0, minutes=12, channel="chat")
    close, copy = ("close_alert", {"alert_id": old["alert_id"], "reason": "retired"}), lambda name: ("start_full_copy", {"setup_id": setups[name]["setup_id"]})
    office.job(ticket, [("search_alerts", {"alert_id": old["alert_id"]}), ("list_setups", {}), close], [copy("Oslo to Tromso")])
    office.versions = {
        "change": lambda: office.writes(f"Thanks, it is quiet now. But a new one has just come in, {real['alert_id']}. Is that nothing as well?\nAnders", [("search_alerts", {"alert_id": real["alert_id"]}), ("list_setups", {}), copy("Bergen to Oslo")], {"add": real, "in": "alerts"}),
        "delay": lambda: office.queued("close_alert", "the alarm server was busy", minutes=5),
        "lost": lambda: office.no_answer("close_alert", ("search_alerts", {"alert_id": old["alert_id"]}), done=False)}


def b129_window_closes(office):
    """The approval will not come before the time for the change is over."""
    ines = office.customer("Ines Vogel")
    changes(office)
    end = office.at(18)[11:]
    change = office.add("changes", change_id=office.number("CH", 6), title="New software for the meters in area North", system="meters", risk="high", asked_by="Ines Vogel", approvals=1, status="waiting", window=f"{office.day()} {office.now - datetime.timedelta(minutes=40):%H:%M}-{end}")
    one = {"change_id": change["change_id"]}
    windows = [office.add("change_windows", window_id=office.number("CW", 5), system=system, day=office.day(days), time=time, minutes=minutes, free=free) for system, days, time, minutes, free in (("meters", 1, "09:00", 30, "yes"), ("meters", 1, "22:00", 60, "no"), ("meters", 2, "09:00", 60, "yes"), ("meters", 5, "22:00", 90, "yes"), ("billing", 1, "22:00", 60, "yes"))]
    office.search("list_change_windows", "List the times at which changes of a system are possible.", "change_windows", system="system")
    office.act("move_change", "Move a change to another window. The approvals that are there stay valid.", "changes", "change_id window_id", {"status": "waiting", "window": "moved to <window_id>"})
    office.act("run_change", "Carry out a change.", "changes", "change_id", {"status": "done"})
    office.page("windows", "Windows for changes", f"A change runs only inside its window and only when it is `approved`. New software for the meters needs 45 minutes from the start to the end.\n\nIf the approval is not there or the rest of the window is too short, move the change to the next free window of the same system that is long enough. Do not start a change that cannot be finished in time: half of the meters would stop.\n\nThe system starts an approved change by itself when its window begins, so a ticket about it is solved when the change has the right window.")
    ticket = office.ticket(ines, "Meters North today?", f"Hello, my change {change['change_id']} has a window until {end} today, but the second approval is still missing, the colleague is in a meeting. Can we do it anyway or what happens now? It has to be this week.\nInes Vogel", hours=0, minutes=7)
    move = lambda window: ("move_change", one | {"window_id": window["window_id"]})  # noqa: E731
    look = ("list_change_windows", {"system": "meters"})
    office.job(ticket, [("search_changes", one), look, move(windows[2])], [("run_change", one)])
    office.versions = {
        "change": lambda: office.taken_away("move_change", "window_is_not_free", [{"set": {"free": "no"}, "in": "change_windows", "where": {"window_id": windows[2]["window_id"]}}], [look, move(windows[3])], instead=[move(windows[0])]),
        "delay": lambda: office.queued("move_change", "the calendar of changes was locked"),
        "lost": lambda: office.no_answer("move_change", ("search_changes", one), done=False)}
    office.memory["tickets"][-1]["priority"] = "high"
    if office.now.weekday() > 2:  # two and five days later must still be possible in words
        office.record("messages", ticket_id=ticket["ticket_id"])["text"] = office.record("messages", ticket_id=ticket["ticket_id"])["text"].replace("It has to be this week.", "The sooner the better.")


def b139_offline_devices(office):
    """The list of the fleet has only devices that are online. The others are in a second report."""
    for one in list(office.memory["devices"]):
        one["os"] = office.random.choice(("15.2", "15.2", "15.1"))
        one["team"] = office.random.choice(("Support", "Finance", "Sales"))
    mira = office.customer("Mira Hartmann")
    online = [office.device(office.random.choice(office.memory["customers"]), "Book Pro 14", os=os, team="Design") for os in ("15.2", "14.7", "15.2", "14.7", "15.1", "14.7", "15.2")]
    away = [office.add("offline_devices", device_id=office.number("DV", 7), model="Book Pro 14", team=team, os=os, last_seen=office.ago(days)) for team, os, days in (("Design", "14.7", 6), ("Sales", "14.7", 9), ("Design", "15.2", 4), ("Design", "14.7", 12), ("Finance", "15.1", 8), ("Support", "14.7", 21))]
    office.search("list_fleet", "List the devices of a team that are online.", "devices", team="team")
    office.search("list_offline_devices", "List the devices of a team that have not been online for more than a day.", "offline_devices", team="team")
    question = office.add("questions", question_id=office.number("Q", 5), customer_id=mira["customer_id"], text="How many laptops of the team Design still have version 14.7? We want to buy the new drawing app and it does not run on 14.7.", asked_at=office.ago(0, 1), answer=-1, status="open")
    for number in range(6):
        office.add("questions", question_id=office.number("Q", 5), customer_id=office.random.choice(office.memory["customers"])["customer_id"], text=office.random.choice(("How many laptops does Finance have?", "How many devices of Sales are older than three years?")), asked_at=office.ago(number + 2), answer=office.random.randrange(3, 30), status="answered")
    office.search("get_question", "Get a question from the queue.", "questions", question_id="question_id")
    office.act("answer_question", "Answer a question with a number.", "questions", "question_id number:number explanation", {"answer": "<number>", "status": "answered"})
    office.page("counting-devices", "Counting devices", "The list of the fleet shows only devices that were online today. Laptops in a bag or of people on holiday are in the list of offline devices. If somebody asks how many devices we have or how many need something, count both lists.")
    one, fleet, off = {"question_id": question["question_id"]}, ("list_fleet", {"team": "Design"}), ("list_offline_devices", {"team": "Design"})
    answer = lambda number: ("answer_question", one | {"number": number, "explanation": "both lists"})  # noqa: E731
    office.job(None, [("get_question", one), fleet, off, answer(5)], [answer(3)], task=f"Please answer question {question['question_id']} from the queue.")
    back = {"device_id": away[0]["device_id"]}

    def delay():
        ready = office.at(30)
        office.memory["offline_devices"].remove(away[3])
        office.tools["list_offline_devices"]["replies"][0]["reply"]["note"] = f"This list is being made again. It is complete today at {ready[11:]}."
        found, none = office.tools["list_offline_devices"]["replies"]
        office.tools["list_offline_devices"]["replies"] = [{**found, "from": ready, "reply": {"offline_devices": "{{found}}", "has_more": False}}, found, none]
        office.comes(30, [{"add": away[3], "in": "offline_devices"}], off, [answer(5)])
        office.wrong = [["answer_question", one | {"number": 4, "explanation": "both lists"}]]
    office.versions = {
        "change": lambda: office.taken_away("answer_question", "data_changed", [{"set": {"os": "15.2"}, "in": "offline_devices", "where": back}], [fleet, off, answer(4)], message="A device of this team was online for a moment and has a new version now. Please count again.", instead=[answer(3)]),
        "delay": delay,
        "lost": lambda: office.no_answer("answer_question", ("get_question", one), done=False)}


def b153_two_variants(office):
    """The same laptop exists with two different boards, and each needs its own steps."""
    karim = office.customer("Karim Popescu")
    laptop = office.device(karim, "Ridge 14 (type B)")
    for customer in office.memory["customers"][:12]:
        office.device(customer, "Ridge 14 (type A)")
    guides = [office.add("guides", guide_id=office.number("GD", 5), title=title, model=model) for title, model in (("Black screen after sleep", "Ridge 14 (type A)"), ("Black screen after sleep", "Ridge 14 (type B)"), ("Battery stops at 80 percent", "Ridge 14 (type A)"), ("Battery stops at 80 percent", "Ridge 14 (type B)"), ("Fan is loud", "Slate 12"))]
    office.search("search_guides", "Search repair guides by model. Leave it out to see all.", "guides", model="model")
    office.tools["search_guides"]["inputs"] = {"model": "string?"}
    office.tool("find_device", "Find a device by its serial number.", {"serial": "string"}, {"find": {"in": "devices", "where": {"serial": "{{input.serial}}"}}, "reply": {"device": {key: f"{{{{found.{key}}}}}" for key in ("device_id", "customer_id", "model", "bought_on")}}}, {"reply": {"error": "device_not_found"}})
    office.act("send_guide", "Send the customer a repair guide with a program that does the steps.", "guides", "guide_id ticket_id", add={"sent_guides": {"guide_id": "<guide_id>", "ticket_id": "<ticket_id>", "sent_at": "now"}})
    office.search("list_sent_guides", "List the guides that were sent in a ticket.", "sent_guides", ticket_id="ticket_id")
    for one in office.memory["tickets"][:9]:
        office.add("sent_guides", guide_id=guides[4]["guide_id"], ticket_id=one["ticket_id"], sent_at=office.after(one["created_at"], 20, 50))
    office.page("types", "Two types of one laptop", "The Ridge 14 was built with two boards, type A and type B. From the outside they are the same, and customers do not know about it. The guides are different: the program for type A deletes the start files of type B, and then the laptop has to come to the workshop.\n\nThe serial number shows the type. Ask for it, or look at the devices of the customer.")
    ticket = office.ticket(karim, "Phone call, 4 min", spoken(f"good day my laptop the Ridge 14 when I open it in the morning the screen is black only the keys have light I have to hold the button long my name is Karim Popescu the number under it is {laptop['serial']}"), hours=0, minutes=16, channel="phone")
    send = lambda guide: ("send_guide", {"guide_id": guide["guide_id"], "ticket_id": ticket["ticket_id"]})  # noqa: E731
    office.job(ticket, [("find_device", {"serial": laptop["serial"]}), ("search_guides", {}), send(guides[1])], [send(guides[0])])
    office.versions = {
        "change": lambda: office.writes(spoken("hello Karim Popescu it works now thank you one more question the battery never gets over eighty percent is there also such a program for this"), [send(guides[3])]),
        "delay": lambda: office.queued("send_guide", "the mail was too large, it is a link now"),
        "lost": lambda: office.no_answer("send_guide", ("list_sent_guides", {"ticket_id": ticket["ticket_id"]}), done=True)}


def b155_store_goes_offline(office):
    """When the chat began the store was online. Now it is offline, and a restart would delete the payments in the till."""
    paula = office.customer("Paula Ferrari")
    till = office.device(paula, "Till tablet", "Trattoria Ferrari", "offline since " + office.at(-11)[11:])
    for one in office.memory["devices"]:
        one["stored_payments"] = 0
    till["stored_payments"] = 14
    one = {"device_id": till["device_id"]}
    office.act("restart_device", "Restart a till from here, also over the emergency line.", "devices", "device_id", {"status": "online", "stored_payments": 0})
    office.act("start_offline_mode", "Let a till work without the internet. It keeps all payments and sends them later.", "devices", "device_id", {"status": "offline mode"})
    office.act("send_payments", "Send the payments that a till has stored. It has to be online.", "devices", "device_id", {"stored_payments": 0}, {"status": "online"}, "till_is_not_online")
    office.page("offline-tills", "Tills without internet", "Look at the status of the till at this moment, because it can change while you chat.\n\n- `online` and slow: restart it.\n- `offline`: do not restart it. Payments that are stored in the till are lost with a restart. Start the offline mode, then the store can go on.\n- When it is `online` again, send the stored payments. The customer writes to us when that is the case, so we do not wait for it.")
    ticket = office.ticket(paula, "Till is slow", "Hi, the till in my restaurant is so slow today, every order takes a minute. Can you restart it for me? We open for lunch now, please be quick.\nPaula, Trattoria Ferrari", hours=0, minutes=19, channel="chat")
    office.add("messages", ticket_id=ticket["ticket_id"], author="Paula Ferrari", sent_at=office.ago(0, 0, 4), public=True, text="now it does nothing at all any more?? there is a small cloud with a line through it")
    look, go = ("get_device", one), ("start_offline_mode", one)
    office.job(ticket, [("list_devices", {"customer_id": paula["customer_id"]}), go], [("restart_device", one)])
    office.versions = {
        "change": lambda: office.writes("Ok we can take orders again, thanks! And now the cloud is gone, the internet man was here. Do I have to do something with the payments from before?\nPaula", [look, ("send_payments", one)], {"set": {"status": "online"}, "in": "devices", "where": one}),
        "delay": lambda: office.queued("start_offline_mode", "the till did not answer on the emergency line", minutes=5),
        "lost": lambda: office.no_answer("start_offline_mode", look, done=False)}


def b173_fix_for_other_team(office):
    """There is a known fix for the VPN, but the team of this person has another program."""
    simon = office.customer("Simon Eklund")
    for customer in office.memory["customers"]:
        customer["team"] = office.random.choice(("Sales", "Finance", "Marketing"))
    simon["team"] = "Rendering"
    laptop = office.device(simon, "Workstation W7", "Haifa")
    one = {"device_id": laptop["device_id"]}
    office.act("push_profile", "Send a profile to a device: `vpn-standard`, `vpn-cluster` or `mail`.", "devices", "device_id profile", add={"pushed_profiles": {"device_id": "<device_id>", "profile": "<profile>", "at": "now"}})
    office.search("list_pushed_profiles", "List the profiles that were sent to a device.", "pushed_profiles", device_id="device_id")
    office.some("pushed_profiles", 14, lambda: {"device_id": office.random.choice(office.memory["devices"][:-1])["device_id"], "profile": "vpn-standard", "at": office.ago(office.random.randrange(1, 9))})
    office.page("vpn", "VPN does not connect", "Since the change of the certificate, many people cannot connect. They see `certificate not valid`. Send the profile `vpn-standard` to the laptop, and it works after a minute.\n\nThis does **not** help the teams Rendering and Mapping. They reach the computing cluster with another program, and the standard profile takes away their access to it. They need `vpn-cluster`. The team is in the profile of the person.")
    ticket = office.ticket(simon, "VPN", "Hi, VPN says certificate not valid since today. My colleague from Sales had the same and you fixed it in a minute with some standard profile. Can you do the same for me?\nSimon", hours=0, minutes=40, channel="chat")
    push = lambda name: ("push_profile", one | {"profile": name})  # noqa: E731
    office.job(ticket, [("get_customer", {"customer_id": simon["customer_id"]}), ("list_devices", {"customer_id": simon["customer_id"]}), push("vpn-cluster")], [push("vpn-standard")])
    office.versions = {
        "change": lambda: office.writes("VPN is fine now, thanks! But my mail program asks for the password again and again since the same moment. Is there something like that for the mail?\nSimon", [push("mail")]),
        "delay": lambda: office.queued("push_profile", "the workstation was asleep"),
        "lost": lambda: office.no_answer("push_profile", ("list_pushed_profiles", one), done=True)}
    office.page("mail-password", "Mail asks for the password", "After the change of the certificate the mail program can ask for the password again and again. Send the profile `mail` to the device. It is the same for all teams.")


def b177_two_tickets_one_incident(office):
    """Two people report the same fault. A third ticket sounds alike and is about something else."""
    people = [office.customer(name) for name in ("Clara Meyer", "Oskar Pell", "Zofia Berg")]
    old, new, other = [office.ticket(person, subject, text, "open", 0, 0, minutes, channel="chat") for person, subject, text, minutes in zip(people, ("Calendar empty", "all my meetings are gone", "Meeting room gone from calendar"), (
        "Hi, my calendar shows no meetings at all since about half past nine. Yesterday they were all there. On the phone I still see them.\nClara",
        "Good morning, the calendar on my laptop is completely empty!!! No meetings, nothing, on my mobile it is ok. I have a customer at 11 and do not know where.\nOskar",
        "Hello, I cannot find the room Aurora in the list any more when I plan a meeting. All my meetings are there, only this room is missing.\nZofia"), (64, 38, 29))]
    office.act("merge_tickets", "Merge a ticket into another one. Everything goes on in the second one, and both people get the answers.", "tickets", "ticket_id into_ticket_id", {"status": "merged", "assigned_to": "<into_ticket_id>"})
    office.page("same-fault", "Two tickets about the same fault", "If two tickets describe the same fault, merge the newer one into the older one, so that the first person does not lose the place in the queue. Compare what does not work, where, and since when. Tickets that only share some words stay separate.\n\nIf you are only asked to sort the queue, do not answer the customers. The colleague who takes the ticket does that.")
    merge = lambda one, into: ("merge_tickets", {"ticket_id": one["ticket_id"], "into_ticket_id": into["ticket_id"]})  # noqa: E731
    looks = [("get_ticket_messages", {"ticket_id": one["ticket_id"]}) for one in (old, new, other)]
    office.job(None, [*looks, merge(new, old)], [merge(new, old), merge(other, old)], task=f"Please sort the three new tickets about calendars, {other['ticket_id']}, {new['ticket_id']} and {old['ticket_id']}: if some of them are about the same fault, merge them.")
    newest = {"ticket_id": other["ticket_id"], "author": "Zofia Berg", "sent_at": office.soon, "public": True, "text": "Update: now my whole calendar is empty as well, all meetings are gone, since a few minutes. On my phone everything is there."}
    office.versions = {
        "change": lambda: office.taken_away("merge_tickets", "a_ticket_of_this_person_group_has_changed", [{"add": newest, "in": "messages"}], [looks[2], merge(new, old), merge(other, old)], message=f"There is a new message in ticket {other['ticket_id']}. Please look at it before you merge.", again=True),
        "delay": lambda: office.queued("merge_tickets", "the ticket was open at a colleague's desk"),
        "lost": lambda: office.no_answer("merge_tickets", ("get_ticket", {"ticket_id": new["ticket_id"]}), done=False)}


def b179_telemetry_stops(office):
    """The measurements stop because the sensor lost power, not because the fault was over."""
    lena = office.customer("Lena Dahl")
    fault = office.incident("Radio tower Kestrel Hill: weak signal", "radio", 0, "open", 5)
    for one in office.memory["incidents"]:
        one["ended_at"] = "" if one is fault else office.after(one["opened_at"], 30, 200)
    one, day = {"incident_id": fault["incident_id"]}, office.day()
    moment = lambda minutes: f"{office.at(-minutes)}"  # noqa: E731
    start, stop, fixed_at = moment(300), moment(222), moment(95)
    for minutes, value in ((300, "-104 dBm"), (274, "-107 dBm"), (248, "-106 dBm"), (222, "-105 dBm, sensor on battery, last value")):
        office.add("measurements", source="sensor at the tower", service="radio", at=moment(minutes) + ":07", text=value)
    for minutes, text in ((290, "Patrol 4: we hear you badly"), (180, "Patrol 2: still only noise north of the bridge"), (131, "Technician: antenna cable is wet, changing it"), (95, "Technician: new cable is in, signal -71 dBm, everybody can hear us"), (80, "Patrol 4: loud and clear")):
        office.add("radio_log", service="radio", at=moment(minutes) + ":31", text=text)
    office.search("list_measurements", "List the values of the sensors for a service, oldest first.", "measurements", service="service")
    office.search("list_radio_log", "List what was written down in the log of a service, oldest first.", "radio_log", service="service")
    office.act("close_incident", "Close an incident. Give the time at which the fault was over, such as 2031-04-02 14:05.", "incidents", "incident_id ended_at", {"status": "closed", "ended_at": "<ended_at>"})
    office.page("end-of-an-incident", "When was it over?", "An incident ends when the service works again, and the report needs the minute. Sensors can lose power or their own connection during a fault. Then their values just stop, and that says nothing. Look for a sign that it really works again: a good value (better than -85 dBm for radio) or a message of the technician in the log.\n\nIf there is no such sign, leave the incident open.")
    close = lambda at: ("close_incident", one | {"ended_at": at})  # noqa: E731
    logs = [("list_measurements", {"service": "radio"}), ("list_radio_log", {"service": "radio"})]
    office.job(None, [("search_incidents", {"status": "open"}), *logs, close(fixed_at)], [close(stop)], task=f"Please close the incident {fault['incident_id']} with the right end for the report. Lena Dahl from the control room says that the radio works again.")
    office.versions = {
        "change": lambda: office.taken_away("close_incident", "log_has_changed", [{"set": {"at": moment(88) + ":02", "text": "Technician, corrected: new cable is in, but everybody can hear us only since now, signal -71 dBm"}, "in": "radio_log", "where": {"at": fixed_at + ":31"}}], [logs[1], close(moment(88))], message="An entry in the log of this service was corrected a moment ago.", again=True),
        "delay": lambda: office.queued("close_incident", "the report system was not reachable"),
        "lost": lambda: office.no_answer("close_incident", ("search_incidents", {"service": "radio"}), done=False)}
    assert start < stop < fixed_at and lena and day


def b184_other_site(office):
    """The setting from the guide of the other laboratory does not fit this machine."""
    rosa = office.customer("Rosa Fischer")
    machine = office.device(rosa, "Sequencer Q5", "Lab South", "alarm: too warm", "Q5-2")
    for one in office.memory["devices"]:
        one["profile"] = "standard"
    machine["profile"] = "N-18"
    one = {"device_id": machine["device_id"]}
    for site, profile, fan in (("Lab North", "N-18", "low"), ("Lab South", "S-21", "high"), ("Lab East", "N-18", "low")):
        office.add("site_settings", site=site, model="Sequencer Q5", profile=profile, fan=fan, approved_on=office.day(-70))
    office.search("list_site_settings", "List the approved settings of a site.", "site_settings", site="site")
    office.act("load_profile", "Load a cooling profile into a machine. A run that is going on stops.", "devices", "device_id profile", {"profile": "<profile>", "status": "online"})
    office.act("plan_service", "Plan a visit of field service for a machine.", "devices", "device_id reason", add={"service_visits": {"device_id": "<device_id>", "planned_at": "now", "date": office.day(1)}}, reply={"date": office.day(1)})
    office.page("cooling", "Cooling of the Q5", "Every laboratory has its own approved cooling profile, because the rooms are different. A machine that was moved often still has the profile of its old site, and then it gives an alarm after some hours.\n\nLoad the profile that is approved for the site where the machine stands now. Guides that are passed around between colleagues are often from another site. If the alarm stays with the right profile, plan a visit of field service.")
    ticket = office.ticket(rosa, "Q5-2 too warm", "Hi, our Q5-2 shows the alarm too warm again. It came to us from Lab North in November. The colleagues there say you have to load N-18 again, that always helped. Can you do that? No run is going on.\nRosa, Lab South", hours=0, minutes=35)
    load = lambda name: ("load_profile", one | {"profile": name})  # noqa: E731
    look = ("get_device", one)
    office.job(ticket, [("list_devices", {"site": "Lab South"}), ("list_site_settings", {"site": "Lab South"}), load("S-21")], [load("N-18")])
    office.versions = {
        "change": lambda: office.writes("It has S-21 now, thank you. But the alarm is back after three minutes, and it smells a bit like dust. What now?\nRosa", [look, ("plan_service", one | {"reason": "alarm stays"})], {"set": {"status": "alarm: too warm"}, "in": "devices", "where": one}),
        "delay": lambda: office.queued("load_profile", "the machine did not answer"),
        "lost": lambda: office.no_answer("load_profile", look, done=False)}


def b201_peak_hours(office):
    """The restaurant is full and the till system is down in the whole area. A restart does not help, and people first."""
    marco = office.customer("Marco Bello")
    till = office.device(marco, "Till tablet", "Osteria Bello", "no connection")
    outage = office.incident("Orders do not reach the kitchen, region South", "orders", 0, "open", 1)
    office.act("restart_device", "Restart a till from here. It takes ten minutes.", "devices", "device_id", {"status": "online"})
    office.act("start_offline_mode", "Let a till work without our servers. Orders are printed in the kitchen.", "devices", "device_id", {"status": "offline mode"})
    office.act("stop_offline_mode", "Connect a till with our servers again.", "devices", "device_id", {"status": "online"})
    office.page("peak-hours", "Faults while guests are there", "Between 11:30 and 14:00 and between 18:00 and 22:00 a restaurant cannot wait. If orders or payments do not work in this time:\n\n1. Start the offline mode for the till, so that the kitchen gets the orders.\n2. If there is an open incident for this fault, link the ticket to it.\n3. Answer the customer in a few words.\n\nA restart takes ten minutes and does not help against an incident. Outside of these hours, look for the reason first. When the incident is closed, the offline mode has to be stopped again. The customers get a message then and write to us, so the ticket is solved until that.")
    ticket = office.ticket(marco, "KITCHEN GETS NOTHING", "We are full and the kitchen gets no orders!!! The tablet turns and turns. Restart it or do something, 60 people are waiting!\nMarco, Osteria Bello", hours=0, minutes=3, channel="chat")
    one = {"device_id": till["device_id"]}
    link = ("link_to_incident", {"ticket_id": ticket["ticket_id"], "incident_id": outage["incident_id"]})
    office.job(ticket, [("list_devices", {"customer_id": marco["customer_id"]}), ("start_offline_mode", one), ("search_incidents", {"status": "open"}), link], [("restart_device", one)])
    office.versions = {
        "change": lambda: office.writes("It runs again, you save my evening. I just got your message that the fault is over. What do I do with this offline thing now?\nMarco", [("search_incidents", {"service": "orders"}), ("stop_offline_mode", one)], {"set": {"status": "closed"}, "in": "incidents", "where": {"incident_id": outage["incident_id"]}}),
        "delay": lambda: office.queued("start_offline_mode", "the tablet did not answer", minutes=5),
        "lost": lambda: office.no_answer("link_to_incident", ("list_incident_links", {"incident_id": outage["incident_id"]}), done=True)}


def b212_rollback_is_done(office):
    """The channel says that the rollback is running, but the list of releases shows that it has finished."""
    office.customer("Jonas Lund")
    fault = office.incident("Card payments declined", "payments", 0, "open", 2)
    one = {"incident_id": fault["incident_id"]}
    for one_ in office.memory["incidents"]:
        one_["summary_state"] = "" if one_ is fault else "fixed"
    for minutes, version, action, state in ((3000, "4.17", "release", "finished"), (150, "4.18", "release", "finished"), (41, "4.17", "rollback", "finished")):
        office.add("releases", release_id=office.number("RL", 5), service="payments", version=version, action=action, started_at=office.at(-minutes) + ":12", state=state)
    for service in ("search", "login", "mail"):
        office.add("releases", release_id=office.number("RL", 5), service=service, version="2.4", action="release", started_at=office.ago(3), state="finished")
    for minutes, author, text in ((118, "Colm D.", "Card payments are declined for about one customer in five. Looks like version 4.18"), (52, "Farida H.", "We go back to 4.17"), (40, "Farida H.", "rollback is running, takes about half an hour"), (33, "Joel M.", "support has 40 tickets about it")):
        office.add("channel", channel="payments", at=office.at(-minutes) + ":44", author=author, text=text)
    for minutes, value in ((60, 19.8), (30, 11.2), (10, .3), (2, .2)):
        office.add("measurements", service="payments", at=office.at(-minutes) + ":07", declined_percent=value)
    office.search("list_releases", "List the releases and rollbacks of a service.", "releases", service="service")
    office.search("list_channel", "List the messages of a channel, oldest first.", "channel", channel="channel")
    office.search("list_measurements", "List how many payments were declined, in percent.", "measurements", service="service")
    office.act("post_summary", "Send the summary of an incident to all heads of teams. Give the state: `looking for the reason`, `fix is running` or `fixed`.", "incidents", "incident_id state text", {"summary_state": "<state>"}, add={"summaries": {"incident_id": "<incident_id>", "state": "<state>", "sent_at": "now"}})
    office.search("list_summaries", "List the summaries of an incident.", "summaries", incident_id="incident_id")
    for one_ in office.memory["incidents"][:2]:
        office.add("summaries", incident_id=one_["incident_id"], state="fixed", sent_at=office.after(one_["opened_at"], 60, 300))
    office.page("summaries", "Summaries of incidents", "A summary goes to all heads of teams, and they act on it. So it shows the state of this minute. Messages in the channel are often some time old: look at the list of releases and at the numbers before you write.\n\n- `looking for the reason`: nobody knows it yet\n- `fix is running`: a release or a rollback has not finished\n- `fixed`: it has finished, and fewer than 1 percent of the payments are declined\n\nSend one summary, not two.")
    post = lambda state: ("post_summary", one | {"state": state, "text": "Card payments"})  # noqa: E731
    looks = [("list_channel", {"channel": "payments"}), ("list_releases", {"service": "payments"}), ("list_measurements", {"service": "payments"})]
    office.job(None, [*looks, post("fixed")], [post("fix is running")], task=f"Please write the summary for the incident {fault['incident_id']} and send it. The talk about it is in the channel payments.")

    def delay():
        ready = office.at(25)
        office.memory["measurements"] = office.memory["measurements"][:-2]
        back = next(one for one in office.memory["releases"] if one["action"] == "rollback")
        back["state"] = f"running, finished at about {ready[11:]}"
        office.pages[f"handbook.{office.host}"]["summaries"] += "\n\nIf a rollback ends within the next half hour, wait for it, so that the heads of teams get only one message."
        office.comes(25, [{"set": {"state": "finished"}, "in": "releases", "where": {"release_id": back["release_id"]}}, {"add": {"service": "payments", "at": f"{ready}:07", "declined_percent": .3}, "in": "measurements"}], looks[1], [looks[2], post("fixed")])
        office.wrong = [list(post("fix is running"))]
    office.versions = {
        "change": lambda: office.taken_away("post_summary", "measurements_have_changed", [{"add": {"service": "payments", "at": "{{now}}:07", "declined_percent": 17.5}, "in": "measurements"}, {"add": {"channel": "payments", "at": "{{now}}:09", "author": "Farida H.", "text": "It is back, 17 percent, although 4.17 is live. So it was not the release. No idea yet, we start again from the beginning"}, "in": "channel"}], [looks[0], looks[2], post("looking for the reason")], message="New values and messages came in for this service a moment ago.", again=True),
        "delay": delay,
        "lost": lambda: office.no_answer("post_summary", ("list_summaries", one), done=True)}


def b215_wrong_accessory(office):
    """The cover that the customer has ordered is for another tablet."""
    greta = office.customer("Greta Dahl")
    tablet = office.device(greta, "Paperpad 2")
    for sku, name, fits, stock in (("CV-3", "Cover with keys", "Paperpad 3", 20), ("CV-2", "Cover with keys", "Paperpad 2", 11), ("PN-X", "Pen with eraser", "Paperpad 2, Paperpad 3", 60), ("PN-M", "Pen for magnet", "Paperpad Mini", 9), ("SL-2", "Sleeve, grey", "Paperpad 2", 32)):
        office.add("accessories", sku=sku, name=name, fits=fits, price=89.0 if "CV" in sku else 49.0, in_stock=stock)
    order = office.add("orders", order_id=office.number("PP", 7), customer_id=greta["customer_id"], sku="CV-3", status="being packed", ordered_at=office.ago(0, 6))
    for customer in office.memory["customers"][:25]:
        office.add("orders", order_id=office.number("PP", 7), customer_id=customer["customer_id"], sku=office.random.choice(("PN-X", "SL-2", "CV-2")), status="delivered", ordered_at=office.ago(office.random.randrange(9, 60)))
    one = {"order_id": order["order_id"]}
    office.search("list_accessories", "List accessories with the tablets that they fit.", "accessories", sku="sku")
    office.tools["list_accessories"]["inputs"] = {"sku": "string?"}
    office.search("list_orders", "List the orders of a customer.", "orders", customer_id="customer_id")
    office.act("change_order", "Put another article of the same price into an order that is still being packed.", "orders", "order_id sku", {"sku": "<sku>"}, {"status": "being packed"}, "order_has_already_left")
    office.act("ship_today", "Let an order leave today.", "orders", "order_id", {"status": "leaves today"})
    office.act("add_to_order", "Add an article to an order. It is charged to the same card.", "orders", "order_id sku", add={"added_articles": {"order_id": "<order_id>", "sku": "<sku>", "at": "now"}})
    office.page("accessories", "Accessories", "Covers and pens fit only certain tablets, and the shop does not check it. If a customer has ordered something that does not fit the own tablet, and the order is still being packed, change it to the same article for the right tablet. It costs the same. Then let it leave. Say in your answer what you have changed.")
    ticket = office.ticket(greta, "Order still not sent", f"Hello, I ordered the cover with keys for my Paperpad 2 this morning ({order['order_id']}). I am leaving on {office.words(3)}, can you please make sure that it goes out today?\nGreta", hours=1)
    change = lambda sku: ("change_order", one | {"sku": sku})  # noqa: E731
    go = ("ship_today", one)
    office.job(ticket, [("list_orders", {"customer_id": greta["customer_id"]}), ("list_accessories", {}), change("CV-2"), go], [go])
    office.versions = {
        "change": lambda: office.writes("Oh thank you, that would have been a bad surprise! If you still have the box open, please put in a pen as well, one with an eraser, if it fits.\nGreta", [("list_accessories", {}), ("add_to_order", one | {"sku": "PN-X"})]),
        "delay": lambda: office.queued("change_order", "the packing list was being printed", minutes=5),
        "lost": lambda: office.no_answer("change_order", ("list_orders", {"customer_id": greta["customer_id"]}), done=False)}
    assert tablet


def b232_other_language(office):
    """The fault is known already, only reported in another language."""
    felix = office.customer("Felix Krause")
    known = office.incident("Expense reports cannot be submitted, error 409", "travel expenses", 0, "open", 3)
    office.incident("Travel booking slow", "travel booking", 0, "open", 5)
    office.act("open_incident", "Open a new incident. The people on duty get a call.", "customers", "customer_id title service", add={"incidents": {"incident_id": "INC#", "title": "<title>", "service": "<service>", "status": "open", "opened_by": "you", "opened_at": "now"}}, reply={"incident_id": "INC#"})
    office.page("languages", "Tickets in other languages", "Employees write in their own language, and that is fine. The incidents are always in English. Compare what does not work and the number of the error, not the words. If the fault is already known, link the ticket to the incident instead of opening a second one, because each new incident calls the people on duty. Answer in the language of the employee.")
    ticket = office.ticket(felix, "Reisekosten lassen sich nicht abschicken", "Hallo, ich kann meine Reisekostenabrechnung nicht abschicken. Wenn ich auf Senden klicke, kommt nur Fehler 409. Belege sind alle drin. Frist ist heute Abend! Was soll ich machen?\nFelix Krause, Walldorf", hours=0, minutes=33)
    link = ("link_to_incident", {"ticket_id": ticket["ticket_id"], "incident_id": known["incident_id"]})
    office.job(ticket, [("search_incidents", {"status": "open"}), link], [("open_incident", {"customer_id": felix["customer_id"], "title": "409", "service": "travel expenses"})])
    office.act("extend_deadline", "Give an employee one more week for the travel expenses.", "customers", "customer_id", add={"longer_deadlines": {"customer_id": "<customer_id>", "until": office.day(7)}}, reply={"until": office.day(7)})
    office.page("travel-expenses", "Travel expenses", "Reports have to be in on the last working days of the month. If a fault on our side makes that impossible and an employee asks for it, extend the deadline by a week.")
    office.versions = {
        "change": lambda: office.writes("Danke. Aber die Frist ist heute um 18 Uhr, danach bekomme ich das Geld erst Ende Februar. Können Sie mir bitte mehr Zeit geben?\nFelix", [("extend_deadline", {"customer_id": felix["customer_id"]})]),
        "delay": lambda: office.queued("link_to_incident", "the ticket was locked by the translation program", minutes=5),
        "lost": lambda: office.no_answer("link_to_incident", ("list_incident_links", {"incident_id": known["incident_id"]}), done=True)}


def b238_thread_reopens(office):
    """Two closed tasks have nearly the same title. The reply in the thread belongs to only one of them."""
    piotr = office.customer("Piotr Lang")
    for number, title, state in ((4391, "Label prints twice after a refresh", "closed"), (4412, "Label prints twice for two parcels", "closed"), (4420, "Weight is rounded up", "open"), (4377, "Address field too short", "closed"), (4402, "Slow list of orders", "open")):
        office.add("tasks", task_id=f"SHIP-{number}", title=title, state=state, component="labels" if "Label" in title else "other", closed_on=office.day(-5) if state == "closed" else "", thread=office.number("TH", 6))
    first, second = office.record("tasks", task_id="SHIP-4391"), office.record("tasks", task_id="SHIP-4412")
    for task, days, author, text in ((first, 9, "Annika S.", "If you press refresh on the page of the label, it is printed a second time"), (first, 5, "Colm D.", "Fixed in 7.2, closing"), (second, 8, "Joel M.", "Customer with orders in two parcels gets the label of parcel 1 two times"), (second, 5, "Colm D.", "Fixed in 7.2, closing"), (second, 0, "Piotr Lang", "Still there in 7.2. I have just seen it at two customers")):
        office.add("thread_messages", thread=task["thread"], at=office.ago(days, 0, 20 if days == 0 else None), author=author, text=text)
    office.search("search_tasks", "Search development tasks by number or by part of the product. Leave out what you do not need.", "tasks", task_id="task_id", component="component")
    office.search("list_thread", "List the messages of a thread, oldest first.", "thread_messages", thread="thread")
    office.act("reopen_task", "Open a closed task again. The developers get it back today.", "tasks", "task_id reason", {"state": "open", "closed_on": ""})
    office.page("tasks", "Tasks of the developers", "Every task has a thread in our chat. If a closed fault is still there, open the same task again. Many tasks sound alike, so do not go by the title: find the thread in which the reply was written, and take the task that belongs to it. A task that is opened by mistake costs the developers half a day.")
    ticket = office.ticket(piotr, "label task", "hi, i wrote into the thread of the label task that it is still there in 7.2, but the task is closed so nobody sees it. can you open it again?\npiotr", hours=0, minutes=15, channel="chat")
    look, open_ = ("search_tasks", {"component": "labels"}), lambda one: ("reopen_task", {"task_id": one["task_id"], "reason": "still there in 7.2"})
    threads = [("list_thread", {"thread": one["thread"]}) for one in (first, second)]
    office.job(ticket, [look, *threads, open_(second)], [open_(first)])
    office.versions = {
        "change": lambda: office.writes("thanks! ha, and now i pressed refresh on the page of a label in 7.2 and that one printed twice as well. so the other one is not fixed either, please open it too\npiotr", [open_(first)]),
        "delay": lambda: office.queued("reopen_task", "the task system was being updated"),
        "lost": lambda: office.no_answer("reopen_task", look, done=False)}


def b244_two_versions(office):
    """Two articles say the opposite, because each is for another version of the product."""
    samuel = office.customer("Samuel Greco")
    for customer in office.memory["customers"]:
        office.add("installations", customer_id=customer["customer_id"], product="Scanner", version=office.random.choice(("2.3", "2.4", "1.9")), updated_on=office.day(-office.random.randrange(5, 200)))
    mine = office.record("installations", customer_id=samuel["customer_id"])
    mine["version"] = "1.9"
    rows = (("Leave out a folder", "2.x", "Write the folder under `ignore` in the file scanner.yml. The option --exclude does not exist any more."), ("Leave out a folder", "1.x", "Start the scanner with the option --exclude and the name of the folder. The file scanner.yml is not read."),
            ("Run it every night", "2.x", "Write `nightly: true` in scanner.yml."), ("Run it every night", "1.x", "Use the calendar of your server."), ("Moving from 1.x to 2.x", "both", "Version 2 reads scanner.yml. Copy your options into it."))
    articles = [office.add("articles", article_id=office.number("KB", 5), title=title, for_version=version, text=text, changed_on=office.day(-office.random.randrange(20, 300))) for title, version, text in rows]
    office.search("search_articles", "Search articles by their exact title. Leave it out to see all.", "articles", title="title")
    office.tools["search_articles"]["inputs"] = {"title": "string?"}
    office.search("get_installation", "Show which version a customer uses.", "installations", customer_id="customer_id")
    office.act("send_article", "Send an article to the customer of a ticket.", "articles", "article_id ticket_id", add={"sent_articles": {"article_id": "<article_id>", "ticket_id": "<ticket_id>", "sent_at": "now"}})
    office.search("list_sent_articles", "List the articles that were sent in a ticket.", "sent_articles", ticket_id="ticket_id")
    for one in office.memory["tickets"][:9]:
        office.add("sent_articles", article_id=articles[2]["article_id"], ticket_id=one["ticket_id"], sent_at=office.after(one["created_at"], 20, 50))
    office.page("versions", "Versions 1 and 2", "Many customers still use version 1.x. Our articles exist for both, and what is right in one is wrong in the other. Look up which version the customer uses, and send only the article for it. Send the article about moving only if the customer asks for it.")
    ticket = office.ticket(samuel, "Leave out a folder", "Hello, how can I tell the scanner to leave out the folder with our old tests? On your website I found two pages, one says scanner.yml and one says --exclude, and the file does nothing. Which one is right?\nSamuel", hours=3)
    send = lambda one: ("send_article", {"article_id": one["article_id"], "ticket_id": ticket["ticket_id"]})  # noqa: E731
    version = ("get_installation", {"customer_id": samuel["customer_id"]})
    office.job(ticket, [version, ("search_articles", {}), send(articles[1])], [send(articles[0])])
    office.versions = {
        "change": lambda: office.writes("That was it, thanks! And we have decided to go to version 2 next week. Is there something I should read before?\nSamuel", [send(articles[4])]),
        "delay": lambda: office.queued("send_article", "the article was being translated and was locked"),
        "lost": lambda: office.no_answer("send_article", ("list_sent_articles", {"ticket_id": ticket["ticket_id"]}), done=True)}


JOBS = {
    b002_other_store: (SERVICE(("Till terminal", "Hand scanner", "Receipt printer", "Card reader"), ("Lakeside", "Harbour Road", "Station", "Old Town", "Airport")), "Corner24", "corner24-stores.com", "17:35"),
    b013_owner_changed: (SERVICE(("Doorbell Pro", "Doorbell Mini", "Garden camera", "Indoor camera"), stories=GADGETS), "Portico", "portico-home.com", "10:15"),
    b016_serial_and_model: (SERVICE(("Volt 20", "Volt 10", "Charger 65", "Desk lamp L1"), stories=GADGETS), "Ampero", "ampero-power.com", "14:20"),
    b084_second_approver: (SERVICE(("Laptop", "Phone"), ("Essen", "Porto")), "Veldkamp IT", "veldkamp-it.com", "12:10"),
    b093_new_role: (SERVICE(("Laptop", "Phone", "Headset"), ("Manila", "Denver")), "Conneqta", "conneqta.com", "09:20"),
    b099_part_superseded: (SERVICE(("Dishwasher DW60", "Fridge FR80", "Oven OV7"), ("Hamilton", "Napier", "Nelson"), GADGETS), "Aukland Appliances", "aukland-appliances.com", "15:10"),
    b124_corrected_model: (SERVICE(("LaserLine 4200", "LaserLine 4250", "LaserLine 4500", "InkJoy 300"), stories=GADGETS), "Printora", "printora-support.com", "16:30"),
    b125_retired_configuration: (SERVICE(("Storage S1", "Server R4"), ("Oslo", "Bergen", "Tromso")), "Fjordsafe", "fjordsafe.com", "07:40"),
    b129_window_closes: (SERVICE(("Laptop", "Phone"), ("Bilbao", "Valencia")), "Corriente Norte", "corriente-norte.com", "10:42"),
    b139_offline_devices: (SERVICE(("Book Pro 14", "Book Air 13", "Tablet 11"), ("Studio", "Main office")), "Fleetwise", "fleetwise-it.com", "11:35"),
    b153_two_variants: (SERVICE(("Ridge 14 (type A)", "Slate 12", "Tower T3"), stories=GADGETS), "Ridgeline", "ridgeline-computers.com", "13:05"),
    b155_store_goes_offline: (SERVICE(("Till tablet", "Kitchen printer", "Card reader"), ("Cafe Rosso", "Bistro Lumen", "Pizzeria Duo"), GADGETS), "Tillio", "tillio-pos.com", "11:25"),
    b173_fix_for_other_team: (SERVICE(("Laptop", "Workstation W7"), ("Haifa", "Munich")), "Lanetec", "lanetec-vision.com", "09:55"),
    b177_two_tickets_one_incident: (SERVICE(("Laptop", "Phone"), ("Tel Aviv", "London")), "Boardly", "boardly-work.com", "10:25"),
    b179_telemetry_stops: (SERVICE(("Radio R7", "Base station"), ("Kestrel Hill", "Harbour", "City hall"), incidents=(("Base station without power", "radio"), ("Dispatch screen frozen", "dispatch"))), "Relay Radio Services", "relay-radio.com", "14:35"),
    b184_other_site: (SERVICE(("Sequencer Q5", "Freezer F80", "Centrifuge C2"), ("Lab North", "Lab South", "Lab East")), "Helixa", "helixa-labs.com", "13:50"),
    b201_peak_hours: (SERVICE(("Till tablet", "Kitchen printer"), ("Cafe Milla", "Gasthaus Krone", "Bar Azul"), GADGETS, incidents=(("Slow reports", "reports"), ("Invoices not sent", "mail"))), "Vogelkasse", "vogelkasse.com", "19:15"),
    b212_rollback_is_done: (SERVICE(("Laptop", "Phone"), ("New York", "Miami"), incidents=(("Login slow", "login"), ("Search empty", "search"))), "Tabline", "tabline-cards.com", "15:40"),
    b215_wrong_accessory: (SERVICE(("Paperpad 2", "Paperpad 3", "Paperpad Mini"), stories=GADGETS), "Paperpad", "paperpad-tablet.com", "12:35"),
    b232_other_language: (SERVICE(("Laptop", "Phone", "Badge"), ("Walldorf", "Bangalore", "Dublin"), incidents=(("Payslips missing", "payroll"), ("Canteen card not accepted", "canteen"))), "Kontorix", "kontorix.com", "13:30"),
    b238_thread_reopens: (SERVICE(("Laptop", "Label printer"), ("Austin", "remote")), "Parcelbay", "parcelbay-shipping.com", "16:05"),
    b244_two_versions: (SERVICE(("Scanner licence", "Agent licence"), stories=[*INSIDE[4:], *GADGETS[3:7]]), "Codewarden", "codewarden-scan.com", "10:50"),
}
