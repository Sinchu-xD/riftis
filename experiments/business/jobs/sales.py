"""Sales: people who are interested, who may be contacted and how, and the workflows of the document that belong to them."""
import datetime

from jobs.apps import fields, logged  # noqa: F401  (they add their helpers to Office)
from jobs.service import spoken
from jobs.shop import handing_over
from systems import Office

ASKING = [  # what people write before they buy something
    ("Price?", "what does it cost for two people?", "it depends on a few things. We have sent you a list with examples."),
    ("Opening hours", "are you open on Saturday?", "yes, from 10 to 14."),
    ("Call me", "can somebody call me in the afternoon?", "yes, a colleague calls you between 14 and 16."),
    ("Too expensive", "that is more than I thought.", "we understand. There is a smaller version, we have sent it to you."),
    ("How long does it take?", "how long do I have to wait at the moment?", "about three weeks from the day of your order."),
    ("Pay in parts", "can I pay in parts?", "yes, in three or six parts, without extra costs."),
    ("Photos", "can I send you photos?", "gladly, simply answer to this message."),
    ("Not now", "we have decided to wait until next year.", "thank you for telling us. We will not write again until you do."),
    ("Wrong number", "you called me but I never asked for anything.", "sorry, we have deleted your number.")]
SELLERS = ("Farida H.", "Joel M.", "Annika S.", "Priya N.")


def SALES(interests, sources=("web form", "phone", "fair"), stories=(), teams=()):
    """A sales office: interested people (leads) with an owner, and how each person may be contacted."""
    def desk(office):
        for _ in range(2):
            office.everyday([*ASKING, *stories], 32, 24)
        for customer in office.random.sample(office.memory["customers"], 50):
            office.new_lead(customer, office.random.choice(interests), office.random.choice(sources), office.random.choice(("won", "lost", "contacted")), office.random.randrange(3, 40))
        for customer in office.memory["customers"]:
            office.add("contact_rules", customer_id=customer["customer_id"], calls="yes", messages="yes", changed_on=office.day(-office.known(customer)))
        for name in SELLERS:
            office.add("sellers", seller=name, in_office="yes", stands_in=SELLERS[(SELLERS.index(name) + 1) % 4])
        office.search("list_leads", "List the leads of a person, with the owner of each.", "leads", customer_id="customer_id")
        office.get("get_lead", "Get a lead by its number.", "leads", "lead_id", "lead_id")
        office.search("get_contact_rules", "Show whether a person may be called and whether messages may be sent.", "contact_rules", customer_id="customer_id")
        office.search("list_sellers", "List our sellers, whether they are in the office, and who stands in for them.", "sellers", seller="seller")
        office.tools["list_sellers"]["inputs"] = {"seller": "string?"}
        office.page("leads", "Leads", "Everybody who is interested in something becomes a lead, and each lead has one owner. The owner talks to this person, nobody else.\n\nBefore we call somebody or write without being asked, we look at the contact rules of today. A `no` there is always right, also if a list or a colleague says something else. Answering a question that somebody has sent us is always fine.")
        handing_over(office)
        numbers = [one["lead_id"] for one in office.memory["leads"]]
        office.system_jobs(("make offer", numbers), ("print letter", numbers), ("check address", numbers))
        office.desk(*teams, ("Contracts", "Contracts that are signed already", "09:00-17:00"), ("Complaints", "People who are angry about a call or an offer", "09:00-18:00"))
    return desk


def new_lead(office, customer, interest, source="web form", status="new", days=0, hours=1, minutes=None, owner=None):
    return office.add("leads", lead_id=office.number("L", 7), customer_id=customer["customer_id"], name=customer["name"], interest=interest, source=source, status=status, owner=owner or office.random.choice(SELLERS), created_at=office.ago(days, hours, minutes))


def interested(office, name, interest, **more):
    """A new person with a lead and the usual contact rules."""
    customer = office.customer(name)
    office.add("contact_rules", customer_id=customer["customer_id"], calls="yes", messages="yes", changed_on=office.day(-office.known(customer)))
    return customer, office.new_lead(customer, interest, **more)


def ids(lead):
    return {"lead_id": lead["lead_id"]}


Office.new_lead, Office.interested = new_lead, interested


def b014_outside_the_area(office):
    """The house is too far away for our own fitters."""
    martha, one = office.interested("Martha Quinn", "bathroom")
    for code, place, fitters in (("431", "Columbus", "yes"), ("432", "Columbus East", "yes"), ("443", "Akron", "no"), ("448", "Mansfield", "no"), ("450", "Hamilton", "yes")):
        office.add("areas", area=code, place=place, own_fitters=fitters)
    office.search("list_areas", "List the areas by the first three digits of the ZIP code.", "areas", area="area")
    office.tools["list_areas"]["inputs"] = {"area": "string?"}
    office.logged("book_visit", "Book a free visit at the house of a lead. Give the area.", "leads", "lead_id area", "visits", "List the visits for a lead.", {"area": ("431", "450")})
    office.logged("send_partner_list", "Send a lead the list of firms near them that work with our products.", "leads", "lead_id", "partner_lists", "Show whether a lead got the list of partner firms.")
    office.page("areas", "Where we work", "Our own fitters work only in some areas. The first three digits of the ZIP code of the house show it. The house counts, not where the person lives. If the house is outside, do not book a visit: the fitters do not drive there, and the person waits for nothing. Send the list of partner firms instead.")
    ticket = office.ticket(martha, "New bathroom", "Hi! I would like to have my bathroom made new, with a walk-in shower. The house is in Akron, ZIP 44308. Can somebody come and have a look this week, please?\nMartha", hours=1, channel="web form")
    visit = lambda area: ("book_visit", ids(one) | {"area": area})  # noqa: E731
    look = ("list_leads", {"customer_id": martha["customer_id"]})
    office.job(ticket, [look, ("list_areas", {}), ("send_partner_list", ids(one))], [visit("443")])
    office.versions = {
        "change": lambda: office.writes("Thanks for the list. My mother wants the same shower, and she lives in Columbus, 43215. Is that possible with your own people? Then please book it on my name.\nMartha", [("list_areas", {}), visit("432")]),
        "delay": lambda: office.queued("send_partner_list", "the list was being printed"),
        "lost": lambda: office.no_answer("send_partner_list", ("list_partner_lists", ids(one)), done=True)}


def b019_call_later_in_spanish(office):
    """The person speaks Spanish, is at work now, and wants to be called tomorrow evening."""
    rocio, one = office.interested("Rocio Delgado", "course for pastry", owner="Priya N.")
    office.logged("plan_call", "Plan a call to a lead. Give the time such as 2031-04-02 18:00, and the language: English or Spanish.", "leads", "lead_id time language", "planned_calls", "List the planned calls for a lead.", {"time": office.day(-1) + " 10:00", "language": "English"})
    office.logged("start_call", "Call a lead now, in this language.", "leads", "lead_id language", "calls_made", "List the calls to a lead.", {"language": "English"})
    office.act("move_call", "Move the planned call of a lead to another time.", "planned_calls", "lead_id time", {"time": "<time>"})
    office.page("calls", "Calls to people who want to learn", "Many people work during the day. If somebody asks for a call at another time, plan it for exactly this time and in the language in which the person wrote or spoke. Do not call at once because it is convenient for us. We call between 9:00 and 20:00.")
    ticket = office.ticket(rocio, "Llamada, 1 min", spoken("sí hola soy Rocio Delgado me interesa el curso de repostería pero ahora estoy trabajando no puedo hablar me pueden llamar mañana a las seis de la tarde por favor gracias"), hours=0, minutes=13, channel="phone")
    tomorrow = office.day(1)
    office.job(ticket, [("list_leads", {"customer_id": rocio["customer_id"]}), ("plan_call", ids(one) | {"time": f"{tomorrow} 18:00", "language": "Spanish"})], [("start_call", ids(one) | {"language": "Spanish"})])
    office.versions = {
        "change": lambda: office.writes(spoken("hola otra vez Rocio perdón mañana salgo más tarde mejor a las siete y media de la tarde si se puede gracias"), [("move_call", ids(one) | {"time": f"{tomorrow} 19:30"})]),
        "delay": lambda: office.queued("plan_call", "the calendar was being saved", minutes=5),
        "lost": lambda: office.no_answer("plan_call", ("list_planned_calls", ids(one)), done=True)}


def b036_boat_is_sold(office):
    """The boat was sold while the message was waiting."""
    kai, one = office.interested("Kai Lindgren", "boat")
    boats = [office.add("boats", boat_id=office.number("BT", 5), name=name, length_feet=length, price=price, trailer=trailer, status=status) for name, length, price, trailer, status in (("Bayline 22", 22, 27900, "yes", "sold today"), ("Bayline 24", 24, 33500, "yes", "for sale"), ("Searun 21", 21, 24800, "no", "for sale"), ("Marlo 22", 22, 28700, "yes", "for sale"), ("Marlo 21", 21, 29400, "yes", "for sale"))]
    office.search("list_boats", "List our boats.", "boats", name="name")
    office.tools["list_boats"]["inputs"] = {"name": "string?"}
    office.logged("book_viewing", "Book a viewing of a boat for a lead.", "leads", "lead_id boat_id", "viewings", "List the viewings of a lead.", {"boat_id": boats[1]["boat_id"]})
    office.page("viewings", "Viewings", "The website shows boats until midnight, also if they are sold during the day. Look at the status in the list before you book. If the boat is sold and the person has said what matters, book the cheapest one that fits all of it. If not, ask. The harbour master calls the person and arranges the hour.")
    ticket = office.ticket(kai, "Bayline 22", "Hello, I would love to see the Bayline 22 this week. If it is gone already, then something else between 21 and 23 feet with a trailer, up to 30,000, I trust you there. Please book it for me.\nKai", hours=5)
    look, book = ("list_boats", {}), lambda boat: ("book_viewing", ids(one) | {"boat_id": boat["boat_id"]})
    sold = [{"set": {"status": "sold today"}, "in": "boats", "where": {"boat_id": boats[3]["boat_id"]}}]
    office.job(ticket, [("list_leads", {"customer_id": kai["customer_id"]}), look, book(boats[3])], [book(boats[0])])
    office.versions = {
        "change": lambda: office.taken_away("book_viewing", "boat_is_sold", sold, [look, book(boats[4])], instead=[book(boats[2])]),
        "delay": lambda: office.queued("book_viewing", "the Marlo 22 was sold a moment ago", [look, book(boats[4])], changes=sold),
        "lost": lambda: office.no_answer("book_viewing", ("list_viewings", ids(one)), done=True)}


def b040_guardian_said_no(office):
    """Two families are on the call list of today. One of them does not want calls any more."""
    first, a = office.interested("Shreya Kapoor", "chess for children", owner="Joel M.")
    second, b = office.interested("Tom Ashworth", "coding for children", owner="Joel M.")
    office.record("contact_rules", customer_id=first["customer_id"]).update(calls="no", changed_on=office.day(-1))
    for one in (a, b):
        office.add("call_list", lead_id=one["lead_id"], name=one["name"], day=office.day(), state="to be called")
    for one in office.memory["leads"][:12]:
        office.add("call_list", lead_id=one["lead_id"], name=one["name"], day=office.day(-1), state="called")
    office.search("get_call_list", "Show the call list of a day.", "call_list", day="day")
    office.logged("start_call", "Let our phone program call a lead now.", "leads", "lead_id", "calls_made", "List the calls to a lead.")
    office.act("take_off_the_list", "Take a lead off all call lists for good.", "call_list", "lead_id", {"state": "taken off"})
    office.page("call-lists", "Call lists", "The list of a day is made in the evening before. Parents can say no to calls at any time, so look at the contact rules of each one before you call. If calls are not allowed any more, take the lead off the list and do not call, also not to ask why.\n\nCall all the others once.")
    call, off = lambda one: ("start_call", ids(one)), lambda one: ("take_off_the_list", ids(one))  # noqa: E731
    rules = [("get_contact_rules", {"customer_id": one["customer_id"]}) for one in (first, second)]
    looks = [("get_lead", ids(one)) for one in (a, b)]
    office.job(None, [("get_call_list", {"day": office.day()}), *looks, *rules, off(a), call(b)], [call(a), call(b)], task="Please work through the call list of today for Joel M. He is at a fair.")
    office.versions = {
        "change": lambda: office.taken_away("start_call", "contact_rules_have_changed", [{"set": {"calls": "no", "changed_on": office.day()}, "in": "contact_rules", "where": {"customer_id": second["customer_id"]}}], [rules[1], off(b)]),
        "delay": lambda: office.queued("start_call", "all lines were busy, nobody was called"),
        "lost": lambda: office.no_answer("take_off_the_list", ("get_call_list", {"day": office.day()}), done=False)}


def b054_other_city_and_date(office):
    """In the middle of the call the customer changes where and when they move."""
    gwen, one = office.interested("Gwen Hartley", "move", source="phone")
    first, second, third = office.day(20), office.day(27), office.day(34)
    office.fields("leads", destination=("York", "Leeds", "Hull"), moving_day=office.day(-3))
    one.update(destination="", moving_day="")
    office.act("enter_move", "Enter the city and the day of a move. The offer is made from it at once. Give the day such as 2031-04-02.", "leads", "lead_id destination moving_day", {"destination": "<destination>", "moving_day": "<moving_day>", "status": "offer sent"})
    office.logged("order_boxes", "Send a lead a pack of 20 boxes before the move.", "leads", "lead_id", "boxes", "List the boxes that were sent to a lead.")
    office.page("calls-at-night", "Calls after we have closed", "At night a program takes the calls and writes them down. People think while they talk. What they say last is what counts, for the city as well as for the day. Enter the move once, with both. A wrong entry blocks a truck for a whole day.")
    long = lambda day: office.words((datetime.date.fromisoformat(day) - office.now.date()).days, True)  # noqa: E731
    ticket = office.ticket(gwen, "Phone call, 3 min", spoken(f"hi Gwen Hartley here we are moving a flat with three rooms from Bradford to Leeds on {long(first)} oh hang on my husband says we get the keys a week later so that is {long(second)} and it is not Leeds itself any more sorry we took the house in Sheffield in the end so Sheffield please send me what it costs"), hours=9, channel="phone")
    enter = lambda city, day: ("enter_move", ids(one) | {"destination": city, "moving_day": day})  # noqa: E731
    look = ("list_leads", {"customer_id": gwen["customer_id"]})
    office.job(ticket, [look, enter("Sheffield", second)], [enter("Leeds", first)])
    office.versions = {
        "change": lambda: office.writes(spoken(f"hello Gwen Hartley again it is Sheffield yes but the keys come even later now so please {long(third)} the same otherwise thank you"), [enter("Sheffield", third)]),
        "delay": lambda: office.queued("enter_move", "the plan of the trucks was locked"),
        "lost": lambda: office.no_answer("enter_move", look, done=False)}


def b064_employer_pays(office):
    """The person wants to buy a plan that the employer has already paid for."""
    dewi, one = office.interested("Diego Moreau", "data analysis")
    for customer in office.memory["customers"]:
        office.add("enrolments", customer_id=customer["customer_id"], paid_by="Kranbau AG" if customer is dewi else office.random.choice(("the learner", "City hospital", "nobody")), plan="all courses" if customer is dewi else office.random.choice(("one course", "all courses", "none")), valid_until=office.day(210), started="no" if customer is dewi else "yes")
    given = {"customer_id": dewi["customer_id"]}
    office.search("get_enrolment", "Show the plan of a person and who pays for it.", "enrolments", customer_id="customer_id")
    office.logged("send_payment_link", "Send a person the link to pay for a plan: `one course` or `all courses`.", "customers", "customer_id plan", "payment_links", "List the payment links that a person got.", {"plan": "one course"})
    office.logged("send_start_link", "Send a person the link to start a plan that somebody has paid for.", "customers", "customer_id", "start_links", "List the start links that a person got.")
    office.page("paid-by-employers", "When the employer pays", "Several firms pay for all courses of their people, and many do not know it. Before you send a payment link, look at the enrolment. If the plan is paid by an employer and still valid, send the start link. Nobody should pay twice, and we do not pay it back later.")
    ticket = office.ticket(dewi, "I want to buy", "Hi, I want to learn data analysis and I have decided to take the plan with all courses. Where can I pay? The page just goes round and round.\nDiego", hours=2)
    look = ("get_enrolment", given)
    office.job(ticket, [look, ("send_start_link", given)], [("send_payment_link", given | {"plan": "all courses"})])
    office.versions = {
        "change": lambda: office.writes("Oh, how nice of them! But Friday is my last day there, I have just asked, and then it ends for me. So I do want to pay for all courses myself. Can I have the link after all?\nDiego", [look, ("send_payment_link", given | {"plan": "all courses"})], {"set": {"paid_by": "Kranbau AG, ends with the job", "valid_until": office.day(3)}, "in": "enrolments", "where": given}),
        "delay": lambda: office.queued("send_start_link", "the mail server was busy", minutes=5),
        "lost": lambda: office.no_answer("send_start_link", ("list_start_links", given), done=True)}


def b089_specialist_with_licence(office):
    """The caller is on the line and wants a specialist. Not everybody who is free may advise in this state."""
    office.fields("leads", state=("Ohio", "Texas", "Nevada"))
    nell, one = office.interested("Nell Vargas", "insurance for a dog", source="phone")
    one["state"] = "Oregon"
    for name, states, now in (("Marco B.", "Ohio, Texas", "free"), ("Tessa W.", "Oregon, Washington", "free"), ("Ruben K.", "Oregon, Nevada", "free from 5 minutes on"), ("Ida P.", "Texas, Oregon", "at lunch until 15:00")):
        office.add("specialists", specialist=name, licence_for=states, now=now)
    office.search("list_specialists", "List the specialists, the states for which they have a licence, and whether they are free now.", "specialists", specialist="specialist")
    office.tools["list_specialists"]["inputs"] = {"specialist": "string?"}
    office.logged("connect_call", "Connect the caller of a lead with a specialist, and pass on what was said.", "leads", "lead_id specialist", "connections", "List with whom the caller of a lead was connected.", {"specialist": "Marco B."})
    office.page("connecting", "Connecting a caller", "Only a specialist with a licence for the state in which the pet lives may give advice. Connecting to somebody else is not allowed, also not for a minute, and the person has to tell everything again.\n\nIf the first one does not pick up, try the next one with the right licence who is free. The caller hears music and waits.")
    ticket = office.ticket(nell, "Caller is waiting", spoken("yes so his name is Biscuit he is four a beagle we live in Portland Oregon and I would like the one with dental in it. Program: May I connect you with a specialist? yes please do that I hold the line"), hours=0, minutes=2, channel="phone")
    look, to = ("list_specialists", {}), lambda name: ("connect_call", ids(one) | {"specialist": name})
    busy = [{"set": {"now": "in a call"}, "in": "specialists", "where": {"specialist": "Tessa W."}}, {"set": {"now": "free"}, "in": "specialists", "where": {"specialist": "Ruben K."}}]
    office.job(ticket, [("list_leads", {"customer_id": nell["customer_id"]}), look, to("Tessa W.")], [to("Marco B.")])
    office.versions = {
        "change": lambda: office.taken_away("connect_call", "nobody_picked_up", busy, [look, to("Ruben K.")], instead=[to("Marco B.")]),
        "delay": lambda: office.queued("connect_call", "Tessa W. did not pick up, she is in a call", [look, to("Ruben K.")], changes=busy),
        "lost": lambda: office.no_answer("connect_call", ("list_connections", ids(one)), done=True)}


def b096_stop(office):
    """Three people did not pick up. One of them has written STOP since then."""
    people = [office.interested(name, "help with debts", status="nobody picked up") for name in ("Marcus Webb", "Irene Castell", "Duncan Price")]
    for (customer, one), text in zip(people, ("I saw you called, evenings are better", "STOP", "who is this?")):
        office.add("texts", customer_id=customer["customer_id"], received_at=office.ago(0, 0, office.random.randrange(20, 55)), text=text)
    for customer in office.memory["customers"][:20]:
        office.add("texts", customer_id=customer["customer_id"], received_at=office.ago(4), text=office.random.choice(("ok thanks", "yes that is me", "call me at 5")))
    office.search("list_texts", "List the text messages that a person has sent us.", "texts", customer_id="customer_id")
    office.logged("plan_next_try", "Plan another call to a lead for this evening.", "leads", "lead_id", "next_tries", "List the planned calls to a lead.")
    office.act("set_contact_rules", "Set whether a person may be called and get messages: `yes` or `no`.", "contact_rules", "customer_id calls messages", {"calls": "<calls>", "messages": "<messages>", "changed_on": office.day()})
    office.page("second-try", "When nobody picks up", "We try each number up to three times. Before every new try, look into the text messages of this person. If somebody has written STOP, set calls and messages to `no` and plan nothing. The law gives us no second chance here. A question such as `who is this?` is not a no.\n\nEverybody else is called again in the evening.")
    looks = [("list_texts", {"customer_id": customer["customer_id"]}) for customer, _ in people]
    try_, stop = lambda n: ("plan_next_try", ids(people[n][1])), lambda n: ("set_contact_rules", {"customer_id": people[n][0]["customer_id"], "calls": "no", "messages": "no"})
    leads = [("get_lead", ids(one)) for _, one in people]
    office.job(None, [*leads, *looks, try_(0), stop(1), try_(2)], [try_(0), try_(1), try_(2)], task="Please plan the next try for the three leads where nobody has picked up today: " + ", ".join(one["lead_id"] for _, one in people) + ".")
    late = {"add": {"customer_id": people[2][0]["customer_id"], "received_at": office.soon, "text": "ah you again. stop calling me please"}, "in": "texts"}
    office.versions = {
        "change": lambda: office.taken_away("plan_next_try", "new_message_of_this_person", [late], [looks[2], stop(2)], number=1),
        "delay": lambda: office.queued("plan_next_try", "the plan for the evening was being made"),
        "lost": lambda: office.no_answer("set_contact_rules", ("get_contact_rules", {"customer_id": people[1][0]["customer_id"]}), done=False)}


def b128_promised_offer(office):
    """Since yesterday there is a new, smaller discount. The customer was promised the old one in writing."""
    beth, one = office.interested("Beth Sorensen", "shades for six windows", days=1, hours=3)
    office.fields("leads", offer=("", "spring"))
    one["offer"] = ""
    for code, name, percent, since, until in (("DEC20", "Winter weeks", 20, -20, -1), ("JAN10", "New year", 10, 0, 30), ("TRADE5", "For craftsmen", 5, -300, 300)):
        office.add("offers", offer=code, name=name, percent=percent, valid_from=office.day(since), valid_until=office.day(until))
    office.search("list_offers", "List the offers.", "offers", offer="offer")
    office.tools["list_offers"]["inputs"] = {"offer": "string?"}
    office.act("set_offer", "Put an offer on a lead. The store takes it from there.", "leads", "lead_id offer", {"offer": "<offer>"})
    office.logged("give_to_store", "Give a lead to a store. They call within a day.", "leads", "lead_id store", "store_leads", "List the stores that got a lead.", {"store": ("Riverside", "Old Town")})
    office.page("offers", "Offers", "New offers begin at midnight, and the old ones end then. One thing goes before the dates: if one of us has promised an offer to a person in writing, it stays valid for this person for seven days. So read the whole conversation, put the promised offer on the lead, and only then give the lead to the store. The store sees only what is on the lead.")
    ticket = office.ticket(beth, "Shades", "Hello, I would like shades for six windows, about 90 by 140. What do they cost and do you have an offer at the moment?\nBeth", days=1, hours=2, channel="chat")
    for hours, author, text in ((1, "Annika S.", "Hello Beth, yes: 20 percent with our Winter weeks (DEC20). I have noted it for you."), (0, "Beth Sorensen", "Great, my husband agrees. Please let the store in Riverside call me, with the 20 percent.")):
        office.add("messages", ticket_id=ticket["ticket_id"], author=author, sent_at=office.ago(1, 1) if hours else office.ago(0, 0, 24), public=True, text=text)
    put, give = lambda code: ("set_offer", ids(one) | {"offer": code}), lambda store: ("give_to_store", ids(one) | {"store": store})  # noqa: E731
    office.job(ticket, [("get_ticket_messages", {"ticket_id": ticket["ticket_id"]}), ("list_leads", {"customer_id": beth["customer_id"]}), ("list_offers", {}), put("DEC20"), give("Riverside")], [put("JAN10"), give("Riverside")])
    office.act("add_wish", "Add something to a lead that the store should know, in one word: `measuring`, `samples` or `fitting`.", "leads", "lead_id add", add={"wishes": {"lead_id": "<lead_id>", "add": "<add>", "at": "now"}})
    office.versions = {
        "change": lambda: office.writes("Wonderful, thank you for keeping it! Can they bring some samples of the fabric when they come? It is hard to choose on a screen.\nBeth", [("add_wish", ids(one) | {"add": "samples"})]),
        "delay": lambda: office.queued("set_offer", "the list of offers was being changed"),
        "lost": lambda: office.no_answer("give_to_store", ("list_store_leads", ids(one)), done=True)}


def b134_two_campaigns(office):
    """The same person has filled in forms of two of our clients. The lead may be sold only once."""
    walt = office.customer("Walter Boone")
    office.add("contact_rules", customer_id=walt["customer_id"], calls="yes", messages="yes", changed_on=office.day(-office.known(walt)))
    office.fields("leads", client=("Suncrest Solar", "Brightroof"), quality="checked")
    first, second = office.new_lead(walt, "solar on the roof", hours=3, owner="Priya N."), office.new_lead(walt, "solar on the roof", hours=1, owner="Priya N.")
    first.update(client="Suncrest Solar", quality="", created_at=office.ago(0, 3)), second.update(client="Brightroof", quality="", created_at=office.ago(0, 1))
    office.act("pass_to_client", "Pass a lead to its client. The client pays for it.", "leads", "lead_id", {"status": "passed to the client"})
    office.act("mark_as_double", "Mark a lead as double. The client does not pay for it.", "leads", "lead_id", {"status": "double"})
    office.page("double-leads", "One person, two campaigns", "Our clients pay for leads that nobody else gets. If the same person has asked for the same thing in the campaigns of two clients, the one whose form came first gets the lead. Mark the other one as double. If the person asks for two different things, both are normal leads.\n\nLook at all leads of a person before you pass one on.")
    look = ("list_leads", {"customer_id": walt["customer_id"]})
    go, double = lambda one: ("pass_to_client", ids(one)), lambda one: ("mark_as_double", ids(one))  # noqa: E731
    third = first | {"lead_id": office.number("L", 7), "interest": "new gutters", "client": "Brightroof", "created_at": office.soon}
    office.job(None, [("get_lead", ids(second)), look, go(first), double(second)], [go(first), go(second)], task=f"Please finish the new leads of customer {walt['customer_id']}, so that the clients get what they pay for. The name is Walter Boone.")
    office.versions = {
        "change": lambda: office.taken_away("mark_as_double", "new_lead_of_this_person", [{"add": third, "in": "leads"}], [look, double(second), go(third)], message="A new form of this person has just come in. Please look at all of them first.", again=True, instead=[double(second), double(third)]),
        "delay": lambda: office.queued("pass_to_client", "the system of the client did not answer"),
        "lost": lambda: office.no_answer("pass_to_client", look, done=False)}


def b138_already_in_touch(office):
    """The program should call the new lead, but a colleague has already fixed everything by text message."""
    rosa, one = office.interested("Rosa Whitfield", "sell a house", hours=0, minutes=34, owner="Colm D.")
    omar, other = office.interested("Omar Nasser", "sell a house", hours=0, minutes=22, owner="Colm D.")
    for customer in office.memory["customers"][:25]:
        office.add("contacts", customer_id=customer["customer_id"], way=office.random.choice(("call", "text message", "e-mail")), by=office.random.choice(SELLERS), at=office.ago(6), result="talked, no meeting")
    office.add("contacts", customer_id=rosa["customer_id"], way="text message", by="Colm D.", at=office.ago(0, 0, 15), result=f"meeting on {office.day(1)} at 10:00")
    office.search("list_contacts", "List every contact with a person, in all ways.", "contacts", customer_id="customer_id")
    office.logged("start_call", "Let the phone program call a lead now.", "leads", "lead_id", "calls_made", "List the calls to a lead.")
    office.act("set_lead_status", "Set the status of a lead: `contacted`, `meeting`, `lost`.", "leads", "lead_id status", {"status": "<status>"})
    office.page("first-call", "The first call", "A new lead is called within an hour. Sellers also write text messages from their own phones, and these show up only in the list of contacts. If somebody has been in touch already, do not call again: people hang up when two of us ask the same. Bring the status in line with what was agreed, and leave the rest to the seller.")
    looks = [("list_contacts", {"customer_id": customer["customer_id"]}) for customer in (rosa, omar)]
    call, met = lambda one: ("start_call", ids(one)), lambda one: ("set_lead_status", ids(one) | {"status": "meeting"})  # noqa: E731
    office.job(None, [("get_lead", ids(one)), ("get_lead", ids(other)), *looks, met(one), call(other)], [call(one), call(other)], task=f"Two new leads have come in, {one['lead_id']} and {other['lead_id']}. Please take care of the first contact.")
    office.versions = {
        "change": lambda: office.taken_away("start_call", "person_was_contacted_a_moment_ago", [{"add": {"customer_id": omar["customer_id"], "way": "call", "by": "Colm D.", "at": office.soon, "result": f"meeting on {office.day(2)} at 15:00"}, "in": "contacts"}], [looks[1], met(other)]),
        "delay": lambda: office.queued("start_call", "all lines were busy, nobody was called", minutes=5),
        "lost": lambda: office.no_answer("set_lead_status", ("get_lead", ids(one)), done=False)}


def b145_car_is_reserved(office):
    """Somebody else has reserved the car in another city until tonight."""
    ivan, one = office.interested("Ivan Castillo", "used car", source="phone")
    for number in range(14):
        office.add("cars", car_id=office.number("CR", 6), model=office.random.choice(("Corvo 3", "Lumen Estate", "Tarn Pickup")), colour=office.random.choice(("grey", "white", "blue")), price=office.random.randrange(150, 320) * 1000, city=office.random.choice(("Puebla", "Toluca", "Leon")), status=office.random.choice(("free", "sold")), reserved_until="")
    car = office.add("cars", car_id=office.number("CR", 6), model="Corvo 3", colour="red", price=219000, city="Puebla", status="reserved", reserved_until=office.day() + " 20:00")
    given, look = ids(one) | {"car_id": car["car_id"]}, ("list_cars", {"model": "Corvo 3"})
    office.search("list_cars", "List our cars of a model in all cities.", "cars", model="model")
    office.logged("put_on_waiting_list", "Put a lead on the waiting list of a car. The first one gets a call when it is free.", "leads", "lead_id car_id", "waiting_lists", "List the cars for which a lead waits.", {"car_id": office.memory["cars"][0]["car_id"]})
    office.logged("reserve_car", "Reserve a car for a lead for 48 hours. An older reservation ends.", "leads", "lead_id car_id", "reservations", "List the reservations of a lead.", {"car_id": office.memory["cars"][1]["car_id"]})
    office.page("reservations", "Reservations", "A car can be reserved from every city, and the person who was first keeps it until the time in `reserved_until`. Our tool would push the first one out without a question. Do not do that. Offer the waiting list for this car and say until when the other reservation runs, but not who has it.\n\nIf the car is `free`, reserve it at once.")
    ticket = office.ticket(ivan, "Phone call, 2 min", spoken("good afternoon Ivan Castillo the red Corvo 3 for two hundred nineteen thousand that one I want I can be in Puebla on the weekend please keep it for me I bring the money and if it does not work now then put me first in line for it"), hours=0, minutes=17, channel="phone")
    office.job(ticket, [("list_leads", {"customer_id": ivan["customer_id"]}), look, ("put_on_waiting_list", given)], [("reserve_car", given)])
    office.versions = {
        "change": lambda: office.writes(spoken("Ivan Castillo here I am on your page right now and the red one says free again so can you reserve it for me now quickly please"), [look, ("reserve_car", given)], {"set": {"status": "free", "reserved_until": ""}, "in": "cars", "where": {"car_id": car["car_id"]}}),
        "delay": lambda: office.queued("put_on_waiting_list", "the list was being loaded", minutes=5),
        "lost": lambda: office.no_answer("put_on_waiting_list", ("list_waiting_lists", ids(one)), done=True)}


def b182_mail_instead_of_call(office):
    """The list was made at night. Since this morning one person wants to be reached only by mail."""
    ada, one = office.interested("Ada Fairbanks", "home loan", days=2, owner="Annika S.")
    leo, other = office.interested("Leo Brandt", "home loan", days=2, owner="Annika S.")
    office.record("contact_rules", customer_id=ada["customer_id"]).update(calls="no", changed_on=office.day())
    office.logged("start_call", "Call a lead now and connect it with the owner.", "leads", "lead_id", "calls_made", "List the calls to a lead.")
    office.logged("send_letter", "Send a lead the mail with the next steps. The owner is named in it.", "leads", "lead_id", "letters", "List the mails to a lead.")
    office.page("ways", "Ways to reach people", "The list of people to be called is made at night. People change in the meantime how they want to be reached. The contact rules of this moment count: if `calls` is `no` and `messages` is `yes`, send the mail with the next steps instead of calling. If both are `no`, do nothing.")
    rules = [("get_contact_rules", {"customer_id": customer["customer_id"]}) for customer in (ada, leo)]
    call, mail = lambda one: ("start_call", ids(one)), lambda one: ("send_letter", ids(one))  # noqa: E731
    office.job(None, [("get_lead", ids(one)), ("get_lead", ids(other)), *rules, mail(one), call(other)], [call(one), call(other)], task=f"These two are on the list for Annika S. today: {one['lead_id']} and {other['lead_id']}. Please reach both and offer them the next step.")
    office.versions = {
        "change": lambda: office.taken_away("start_call", "contact_rules_have_changed", [{"set": {"calls": "no", "changed_on": office.day()}, "in": "contact_rules", "where": {"customer_id": leo["customer_id"]}}], [rules[1], mail(other)]),
        "delay": lambda: office.queued("send_letter", "the mail server was busy"),
        "lost": lambda: office.no_answer("send_letter", ("list_letters", ids(one)), done=True)}


def b185_not_for_this_region(office):
    """The pump that the customer wants is not approved in the province."""
    office.fields("leads", province=("Alberta", "Ontario"))
    noel, one = office.interested("Noel Tremblay", "pump for a fuel station")
    one["province"] = "Quebec"
    for article, name, hoses, price, where in (("PX-200", "Pump X200", 2, 14200, "Alberta, Ontario"), ("PX-210", "Pump X210", 2, 15100, "Alberta, Ontario, Quebec"), ("PX-400", "Pump X400", 4, 19800, "Alberta, Ontario, Quebec"), ("PN-2", "Printer for receipts", 0, 890, "all")):
        office.add("pumps", article=article, name=name, hoses=hoses, price=price, approved_in=where)
    office.search("list_pumps", "List our pumps and the provinces in which they are approved.", "pumps", article="article")
    office.tools["list_pumps"]["inputs"] = {"article": "string?"}
    office.logged("send_quote", "Send a lead a quote for an article.", "leads", "lead_id article number:number", "quotes", "List the quotes for a lead.", {"article": "PX-200", "number": 2})
    office.page("approval", "Approval in the provinces", "A pump needs an approval in the province where it will stand. Without it the station may not open. If somebody asks for a pump that is not approved there, send a quote for the cheapest one with the same number of hoses that is, and explain why. Never send a quote for a pump without the approval, also not for comparison.")
    ticket = office.ticket(noel, "Quote for X200", "Bonjour, I am opening a small fuel station near Sherbrooke, Quebec, and need three of your Pump X200, two hoses each. Can you send me a quote?\nNoel Tremblay", hours=4, channel="web form")
    quote = lambda article, number: ("send_quote", ids(one) | {"article": article, "number": number})  # noqa: E731
    office.job(ticket, [("list_leads", {"customer_id": noel["customer_id"]}), ("list_pumps", {}), quote("PX-210", 3)], [quote("PX-200", 3)])
    office.versions = {
        "change": lambda: office.writes("Good that you say it! Then the X210. I also need something that prints the receipts, one for each pump. Can you send me a quote for that too?\nNoel", [quote("PN-2", 3)]),
        "delay": lambda: office.queued("send_quote", "the price list was being changed"),
        "lost": lambda: office.no_answer("send_quote", ("list_quotes", ids(one)), done=True)}


def b204_accepted_offer(office):
    """The seller has accepted one amount. A newer quote with a lower amount was made by the system on its own."""
    curt, one = office.interested("Curtis Fane", "sell an old car", days=2)
    for item in office.memory["leads"][:30]:
        office.add("car_quotes", quote_id=office.number("QT", 6), lead_id=item["lead_id"], amount=office.random.randrange(4, 30) * 100, made_at=office.after(item["created_at"], 5, 90), made_by="system", state="accepted")
    good = office.add("car_quotes", quote_id=office.number("QT", 6), **ids(one), amount=1850, made_at=office.ago(1, 20), made_by="system", state="accepted")
    late = office.add("car_quotes", quote_id=office.number("QT", 6), **ids(one), amount=1620, made_at=office.ago(0, 6), made_by="system, prices of the night", state="sent")
    look = ("list_car_quotes", ids(one))
    office.search("list_car_quotes", "List the quotes for the car of a lead.", "car_quotes", lead_id="lead_id")
    office.logged("order_pick_up", "Order the truck that brings the money and takes the car, at the amount of a quote.", "car_quotes", "quote_id", "pick_ups", "List the trucks for a quote.")
    office.logged("make_new_quote", "Make a new quote, because something about the car is different from what was said.", "leads", "lead_id", "new_quotes", "List when new quotes were asked for.")
    office.page("quotes", "Which quote counts", "If a seller has accepted a quote, it counts for seven days, and the driver brings this amount. The system makes new quotes each night, and sellers get them by mistake. They change nothing.\n\nThere is one exception: if something about the car is different from what the seller told us, no old quote counts any more. Then make a new quote, and do not order the truck.")
    ticket = office.ticket(curt, "1850 or 1620??", "Hi, on the weekend I said yes to 1,850 for my car. Tonight I get a mail with 1,620! What is it now? If it is still the 1,850, please send the truck, the car is in the way.\nCurtis", hours=2)
    truck = lambda quote: ("order_pick_up", {"quote_id": quote["quote_id"]})  # noqa: E731
    office.job(ticket, [("list_leads", {"customer_id": curt["customer_id"]}), look, truck(good)], [truck(late)])

    def change():
        office.taken_away("order_pick_up", "message_of_the_seller_is_unread", [{"add": {"ticket_id": ticket["ticket_id"], "author": "Curtis Fane", "sent_at": office.soon, "public": True, "text": "One more thing before you send somebody: my cousin has taken the battery and two wheels out on Sunday for his own car. That is no problem, is it?"}, "in": "messages"}],
                          [("get_ticket_messages", {"ticket_id": ticket["ticket_id"]}), ("make_new_quote", ids(one))], message="There is a new message in the ticket of this seller.", instead=[truck(late)])
    office.versions = {"change": change, "delay": lambda: office.queued("order_pick_up", "the firm with the trucks did not answer"), "lost": lambda: office.no_answer("order_pick_up", ("list_pick_ups", {"quote_id": good["quote_id"]}), done=True)}


def b211_bought_already(office):
    """Two people should get a reminder about their offer. One of them has bought yesterday."""
    vic, one = office.interested("Victor Hale", "insurance for a cat", days=5, status="offer sent")
    may, other = office.interested("Maya Lin", "insurance for a dog", days=5, status="offer sent")
    for customer in office.memory["customers"][:20]:
        office.add("policies", policy_id=office.number("PP", 7), customer_id=customer["customer_id"], pet=office.random.choice(("cat", "dog")), started_on=office.day(-office.random.randrange(20, 50)), state="active")
    new = {"policy_id": office.number("PP", 7), "customer_id": may["customer_id"], "pet": "dog", "started_on": office.day(), "state": "active"}
    office.add("policies", policy_id=office.number("PP", 7), customer_id=vic["customer_id"], pet="cat", started_on=office.day(-1), state="active")
    office.search("list_policies", "List the insurance policies of a person.", "policies", customer_id="customer_id")
    office.logged("send_reminder", "Remind a lead of the offer that it got.", "leads", "lead_id", "reminders", "List the reminders to a lead.")
    office.act("close_as_bought", "Close a lead, because the person has bought.", "leads", "lead_id", {"status": "won"})
    office.page("reminders", "Reminders", "Five days after an offer we send one reminder. Leads and policies are in two systems, and a lead does not notice when the person has bought on the website. So look into the policies first. If there is one for the pet of the offer, close the lead and send nothing: people cancel when they get a reminder for something that they have.")
    looks = [("list_policies", {"customer_id": customer["customer_id"]}) for customer in (vic, may)]
    remind, close = lambda one: ("send_reminder", ids(one)), lambda one: ("close_as_bought", ids(one))  # noqa: E731
    office.job(None, [("get_lead", ids(one)), ("get_lead", ids(other)), *looks, close(one), remind(other)], [remind(one), remind(other)], task=f"The offers for the leads {one['lead_id']} and {other['lead_id']} are five days old today. Please do what is due.")
    office.versions = {
        "change": lambda: office.taken_away("send_reminder", "person_has_a_new_policy", [{"add": new, "in": "policies"}], [looks[1], close(other)]),
        "delay": lambda: office.queued("send_reminder", "the mail server was busy", minutes=5),
        "lost": lambda: office.no_answer("close_as_bought", ("get_lead", ids(one)), done=False)}


def b226_owner_has_changed(office):
    """The list with the brokers names a seller who does not look after them any more."""
    brokers = [office.interested(name, "partner for home loans", status="partner", days=30, owner="Joel M.") for name in ("Carla Mendes", "Peter Novak")]
    first, second = (one for _, one in brokers)
    first["owner"] = "Priya N."
    office.fields("leads", loans_last_month=(0, 1, 2))
    first["loans_last_month"], second["loans_last_month"] = 9, 6
    for item in office.memory["leads"]:
        office.add("owner_changes", lead_id=item["lead_id"], owner=item["owner"], since=office.day(-2))
    office.record("owner_changes", **ids(first)).update(since=office.day())
    office.search("list_owner_changes", "Show since when somebody is the owner of a lead.", "owner_changes", lead_id="lead_id")
    office.logged("save_draft", "Save the draft of a mail to a lead in the folder of a seller, who reads and sends it.", "leads", "lead_id seller text", "drafts", "List the drafts for a lead.", {"seller": "Annika S.", "text": "Hello, how are you?"})
    office.page("drafts", "Drafts for sellers", "We write drafts, the sellers send them under their own name. A draft belongs into the folder of the person who is the owner of the lead at this moment. Lists that are sent around are often some days old. If the draft lies with the wrong person, the broker gets a mail from somebody who does not look after them any more.\n\nSave one draft for each broker.")
    save = lambda one, seller: ("save_draft", ids(one) | {"seller": seller, "text": "Thank you for your loans last month."})  # noqa: E731
    looks = [("get_lead", ids(one)) for one in (first, second)]
    office.job(None, [*looks, save(first, "Priya N."), save(second, "Joel M.")], [save(first, "Joel M."), save(second, "Joel M.")],
               task=f"Please write a short thank-you mail to the two best brokers of last month and save the drafts for the seller. From the list of last week: Carla Mendes, {first['lead_id']}, Joel M.; Peter Novak, {second['lead_id']}, Joel M.")
    office.versions = {
        "change": lambda: office.taken_away("save_draft", "owner_has_changed", [{"set": {"owner": "Annika S."}, "in": "leads", "where": ids(second)}], [looks[1], save(second, "Annika S.")], number=1),
        "delay": lambda: office.queued("save_draft", "the folder was not reachable", number=0),
        "lost": lambda: office.no_answer("save_draft", ("list_drafts", ids(first)), done=True)}


def b228_two_forms(office):
    """The same buyer has sent two forms, the second one with more in it."""
    nina, one = office.interested("Nina Falk", "licences for 80 people", hours=3)
    office.fields("leads", people=(5, 20, 40), mail=("work", "private"))
    one.update(people=80, mail="work")
    two = office.new_lead(nina, "licences for 120 people", hours=1)
    two.update(people=120, mail="private", owner=one["owner"])
    office.act("merge_leads", "Merge a lead into another one of the same person. The second one stays.", "leads", "lead_id into_lead_id", {"status": "merged"})
    office.logged("book_meeting", "Book a meeting of a lead with its owner. Give the time such as 2031-04-02 11:00.", "leads", "lead_id time", "meetings", "List the meetings of a lead.", {"time": office.day(-3) + " 11:00"})
    office.page("two-forms", "Two forms of one person", "Some people send the form again because they have corrected something. Then the newer one is right. Merge the older one into the newer one, and book one meeting for the one that stays. Two meetings for the same thing block two sellers, and the buyer gets two invitations.")
    ticket = office.ticket(nina, "Meeting", f"Hi, I filled in your form today, twice actually, because we are more people than I thought. Could we have a meeting {office.words(2, True)} at 11:00?\nNina Falk", hours=0, minutes=50, channel="web form")
    look = ("list_leads", {"customer_id": nina["customer_id"]})
    merge, meet = ("merge_leads", ids(one) | {"into_lead_id": two["lead_id"]}), lambda lead, time: ("book_meeting", ids(lead) | {"time": f"{office.day(2)} {time}"})
    office.job(ticket, [look, merge, meet(two, "11:00")], [meet(one, "11:00"), meet(two, "11:00")])
    office.versions = {
        "change": lambda: office.taken_away("book_meeting", "seller_is_not_free", [{"add": {"ticket_id": ticket["ticket_id"], "author": "Nina Falk", "sent_at": office.soon, "public": True, "text": "PS: 14:30 on that day is fine as well, if 11 does not work."}, "in": "messages"}], [("get_ticket_messages", {"ticket_id": ticket["ticket_id"]}), meet(two, "14:30")], message="The owner has another meeting at this time.", instead=[meet(one, "14:30")]),
        "delay": lambda: office.queued("book_meeting", "the calendar was not reachable"),
        "lost": lambda: office.no_answer("merge_leads", look, done=False)}


def b239_no_date_any_more(office):
    """The lead still has a date for the purchase that the buyer has taken back."""
    karl, one = office.interested("Karl Ostrander", "controls for a bottling line", days=6)
    office.fields("leads", purchase_date=("open", office.day(40)), budget=(20000, 60000))
    one.update(purchase_date=office.day(62), budget=85000)
    office.act("set_purchase_date", "Enter when a lead wants to buy, such as 2031-04-02, or `open` if nobody knows.", "leads", "lead_id purchase_date", {"purchase_date": "<purchase_date>"})
    office.act("set_budget", "Enter the budget of a lead.", "leads", "lead_id budget:number", {"budget": "<budget>"})
    office.logged("give_to_seller", "Give a lead with all its fields to the seller in the region.", "leads", "lead_id", "given_leads", "Show whether a lead was given to the seller.")
    office.page("giving-leads", "Giving leads to sellers", "Sellers plan their weeks by the fields of a lead, not by the messages. So the fields must show what the buyer has said last, before you give the lead away. If a buyer takes a date back and names no other, enter `open`. Do not guess one, and do not leave the old one. Then give the lead to the seller, who stays in touch.")
    ticket = office.ticket(karl, "Our line", "Hello, thank you for the documents. The board has met: we still want to do it, but March is off the table, there is no date any more and I cannot give you one. Please let your person for our region contact me anyway, I have technical questions.\nKarl Ostrander", hours=2)
    look, date, give = ("list_leads", {"customer_id": karl["customer_id"]}), ("set_purchase_date", ids(one) | {"purchase_date": "open"}), ("give_to_seller", ids(one))
    office.job(ticket, [look, date, give], [give])
    office.versions = {
        "change": lambda: office.writes("One correction that I have just heard from the board: the budget is now 70,000 and not 85,000. Your person should know that before we talk.\nKarl Ostrander", [("set_budget", ids(one) | {"budget": 70000})]),
        "delay": lambda: office.queued("set_purchase_date", "the lead was open at a colleague's desk"),
        "lost": lambda: office.no_answer("set_purchase_date", ("get_lead", ids(one)), done=False)}


def b246_two_price_lists(office):
    """Two versions of the contract have different prices. The day on which the service begins decides."""
    hana, one = office.interested("Hana Morita", "phones for the office")
    rows = [office.add("contracts", contract_id=office.number("CT", 5), name=name, version=version, price_per_line=price, for_start_from=office.day(start), for_start_until=office.day(end)) for name, version, price, start, end in (("Office phone", 3, 1480, -300, 12), ("Office phone", 4, 1620, 13, 400), ("Office phone with recording", 2, 1980, -60, 400), ("Internet only", 5, 3900, -90, 400))]
    office.search("list_contracts", "List the versions of our contracts with their prices.", "contracts", name="name")
    office.tools["list_contracts"]["inputs"] = {"name": "string?"}
    office.logged("send_contract", "Send a lead a contract to sign.", "leads", "lead_id contract_id lines:number", "sent_contracts", "List the contracts that were sent to a lead.", {"contract_id": rows[3]["contract_id"], "lines": 1})
    office.page("versions", "Versions of a contract", "Prices change, and for some weeks two versions of the same contract are in the list. What counts is the day on which the service begins, not the day on which we send or sign it. A contract with the wrong version is sent back by the legal department, and the customer has to sign again.")
    ticket = office.ticket(hana, "Which price is right?", f"Hello, we are 14 people and would like your Office phone, one line for each. We move into the new office on {office.words(30, True)} and need it from that day on. A colleague of yours said 1,480 for each line, on the website it says 1,620. Please send us the contract that is right for us.\nHana Morita", hours=5)
    send = lambda row, lines: ("send_contract", ids(one) | {"contract_id": row["contract_id"], "lines": lines})  # noqa: E731
    office.job(ticket, [("list_leads", {"customer_id": hana["customer_id"]}), ("list_contracts", {}), send(rows[1], 14)], [send(rows[0], 14)])
    office.versions = {
        "change": lambda: office.writes("Thank you for the explanation. Our lawyer has just told me that we must record the calls. So please send us the one with recording instead, also 14 lines, from the same day.\nHana Morita", [("list_contracts", {}), send(rows[2], 14)]),
        "delay": lambda: office.queued("send_contract", "the program for signing was not reachable"),
        "lost": lambda: office.no_answer("send_contract", ("list_sent_contracts", ids(one)), done=True)}


def b265_rate_is_gone(office):
    """A guest is on the phone, and the seller needs the best rate that can still be booked."""
    lia, one = office.interested("Livia Barros", "holiday with children", source="phone", owner="Annika S.")
    rates = [office.add("rates", rate_id=office.number("RT", 5), house=house, from_day=office.day(10), nights=4, price=price, children_free=free, rooms_left=left) for house, price, free, left in (("Atibaia", 2890, "yes", 0), ("Atibaia", 3150, "yes", 2), ("Atibaia", 3040, "no", 5), ("Caete", 2600, "yes", 0), ("Atibaia", 3390, "yes", 6))]
    office.search("list_rates", "List the rates of a house for the next weeks.", "rates", house="house")
    office.logged("hold_rate", "Hold a room at a rate for a lead for 30 minutes.", "leads", "lead_id rate_id", "held_rates", "List what is held for a lead.", {"rate_id": rates[3]["rate_id"]})
    office.page("rates", "Rates during a call", "While a guest is on the phone, the seller asks us for a rate. Take the cheapest one that has everything the guest has asked for and that still has rooms, and hold it at once, so that nobody else gets it. Rates without rooms stay in the list until the night. Hold only one.")
    look, hold = ("list_rates", {"house": "Atibaia"}), lambda row: ("hold_rate", ids(one) | {"rate_id": row["rate_id"]})
    gone = [{"set": {"rooms_left": 0}, "in": "rates", "where": {"rate_id": rates[1]["rate_id"]}}]
    office.job(None, [("get_lead", ids(one)), look, hold(rates[1])], [hold(rates[2])], task=f"I have a guest on the phone, lead {one['lead_id']}: four nights in Atibaia from {office.words(10, True)}, two adults and two children, and the children must be free. Please hold the best rate for her. Annika S.")
    office.versions = {
        "change": lambda: office.taken_away("hold_rate", "no_rooms_left", gone, [look, hold(rates[4])], instead=[hold(rates[2])]),
        "delay": lambda: office.queued("hold_rate", "the last rooms at this rate were booked a moment ago", [look, hold(rates[4])], changes=gone),
        "lost": lambda: office.no_answer("hold_rate", ("list_held_rates", ids(one)), done=True)}


def b282_other_time_zone(office):
    """The candidate has moved to another country and names the time there."""
    office.fields("leads", time_zone=("Berlin", "Warsaw", "Madrid"))
    ines, one = office.interested("Ines Carvalho", "course for testers", days=8)
    one["time_zone"] = "Berlin"
    for place, plus in (("Berlin", 0), ("Madrid", 0), ("Warsaw", 0), ("Lisbon", -1), ("Athens", 1), ("London", -1), ("Dubai", 3)):
        office.add("time_zones", time_zone=place, hours_from_our_office=plus)
    office.search("list_time_zones", "Show how many hours a place is ahead of our office in Berlin (minus: behind).", "time_zones", time_zone="time_zone")
    office.act("set_time_zone", "Enter the time zone of a lead.", "leads", "lead_id time_zone", {"time_zone": "<time_zone>"})
    office.logged("book_interview", "Book the first talk with a lead. Give the time of our office in Berlin, such as 2031-04-02 11:00.", "leads", "lead_id office_time", "interviews", "List the talks with a lead.", {"office_time": office.day(-4) + " 11:00"})
    office.act("move_interview", "Move the talk with a lead. Give the time of our office in Berlin.", "interviews", "lead_id office_time", {"office_time": "<office_time>"})
    office.page("time-zones", "Time zones", "Our calendar shows the time in Berlin. People name the time of the place where they are. If somebody has moved, enter the new time zone in the lead first, because the reminders go by it. Then book the talk in the time of our office.")
    ticket = office.ticket(ines, "First talk", f"Hi, I am ready for the first talk! {office.words(2, True)} at 10:00 in the morning would be perfect. By the way I do not live in Berlin any more, since last week I am back in Lisbon, so it is 10:00 here.\nInes", hours=3)
    zone, book = ("set_time_zone", ids(one) | {"time_zone": "Lisbon"}), lambda time: ("book_interview", ids(one) | {"office_time": f"{office.day(2)} {time}"})
    office.job(ticket, [("list_leads", {"customer_id": ines["customer_id"]}), ("list_time_zones", {"time_zone": "Lisbon"}), zone, book("11:00")], [book("10:00")])
    office.versions = {
        "change": lambda: office.writes("Oh, I have just seen that the plumber comes at that time. Could we do 15:30 on the same day instead, my time?\nInes", [("move_interview", ids(one) | {"office_time": f"{office.day(2)} 16:30"})]),
        "delay": lambda: office.queued("book_interview", "the calendar was not reachable"),
        "lost": lambda: office.no_answer("set_time_zone", ("get_lead", ids(one)), done=False)}


def b302_already_accepted(office):
    """The lead gets our monthly mails, although a partner manager has taken it over already."""
    tess, one = office.interested("Tess Albright", "partner for bookkeeping", days=20, status="accepted", owner="Joel M.")
    office.fields("leads", in_monthly_mails="no")
    one["in_monthly_mails"] = "yes"
    office.act("stop_monthly_mails", "Take a lead out of the monthly mails.", "leads", "lead_id", {"in_monthly_mails": "no"})
    office.logged("pass_question_on", "Pass the question of a lead on to a seller, who calls today.", "leads", "lead_id seller question", "questions", "List the questions that were passed on for a lead.", {"seller": "Annika S.", "question": "What does it cost?"})
    office.act("take_lead", "Become the owner of a lead yourself, to work on it from the beginning.", "leads", "lead_id", {"owner": "you", "status": "contacted"})
    office.page("accepted-leads", "Leads that are accepted", "As soon as a manager has accepted a lead (`accepted`), this manager talks to it, and our part is over. If such a lead writes to us:\n\n1. Pass the question on to the owner. If the owner is not in the office, to the person who stands in.\n2. If it still gets our monthly mails, stop them. They confuse people who are already talking about a contract.\n\nDo not begin again with a lead that is accepted.")
    ticket = office.ticket(tess, "Your mail", "Hello, I got your mail \"Become a partner\". I am a bit confused, we are already talking about it with you since two weeks? Anyway: how many of my clients can I bring over in the first month? That is what I need to know.\nTess Albright", hours=2)
    stop, ask = ("stop_monthly_mails", ids(one)), lambda seller: ("pass_question_on", ids(one) | {"seller": seller, "question": "How many clients in the first month?"})
    look = ("list_leads", {"customer_id": tess["customer_id"]})
    away = [{"set": {"in_office": f"no, back on {office.day(6)}"}, "in": "sellers", "where": {"seller": "Joel M."}}]
    office.job(ticket, [look, ("list_sellers", {}), stop, ask("Joel M.")], [("take_lead", ids(one))])
    office.versions = {
        "change": lambda: office.taken_away("pass_question_on", "seller_is_away", away, [("list_sellers", {}), ask("Annika S.")]),
        "delay": lambda: office.queued("pass_question_on", "not accepted, Joel M. has just left for a week", [("list_sellers", {}), ask("Annika S.")], changes=away),
        "lost": lambda: office.no_answer("stop_monthly_mails", look, done=False)}


JOBS = {
    b014_outside_the_area: (SALES(("bathroom", "kitchen", "windows")), "Hearthstone Baths", "hearthstone-baths.com", "10:20"),
    b019_call_later_in_spanish: (SALES(("course for pastry", "course for sewing", "course for barbers")), "Aula Viva", "aulaviva-cursos.com", "11:15"),
    b036_boat_is_sold: (SALES(("boat", "trailer")), "Anchor & Oar", "anchorandoar.com", "14:40"),
    b040_guardian_said_no: (SALES(("chess for children", "coding for children", "maths for children")), "Little Rooks", "little-rooks.com", "16:05"),
    b054_other_city_and_date: (SALES(("move", "storage")), "Longhaul Removals", "longhaul-removals.com", "08:10"),
    b064_employer_pays: (SALES(("data analysis", "design", "languages")), "Learnwell", "learnwell-courses.com", "12:55"),
    b089_specialist_with_licence: (SALES(("insurance for a dog", "insurance for a cat")), "Pawshield", "pawshield-insurance.com", "13:50"),
    b096_stop: (SALES(("help with debts", "help with taxes")), "Fairground Relief", "fairground-relief.com", "15:10"),
    b128_promised_offer: (SALES(("shades for six windows", "curtains", "blinds")), "Linden Shades", "linden-shades.com", "10:45"),
    b134_two_campaigns: (SALES(("solar on the roof", "new gutters", "new windows")), "Ringline Leads", "ringline-leads.com", "11:40"),
    b138_already_in_touch: (SALES(("sell a house", "sell land")), "Firstcall Homes", "firstcall-homes.com", "13:25"),
    b145_car_is_reserved: (SALES(("used car", "car loan")), "Autonova", "autonova-usados.com", "16:35"),
    b182_mail_instead_of_call: (SALES(("home loan", "loan for a new roof")), "Oxbow Mortgage", "oxbow-mortgage.com", "09:10"),
    b185_not_for_this_region: (SALES(("pump for a fuel station", "tank", "air for tyres")), "Northfuel Equipment", "northfuel-equipment.com", "12:30"),
    b204_accepted_offer: (SALES(("sell an old car", "sell a damaged car")), "Scrapwise Cars", "scrapwise-cars.com", "09:45"),
    b211_bought_already: (SALES(("insurance for a dog", "insurance for a cat")), "Tailwag Insurance", "tailwag-insurance.com", "10:55"),
    b226_owner_has_changed: (SALES(("partner for home loans", "training for partners")), "Rocketline Partners", "rocketline-partners.com", "11:05"),
    b228_two_forms: (SALES(("licences for 80 people", "tickets for the conference")), "Cloudfounders", "cloudfounders-events.com", "14:20"),
    b239_no_date_any_more: (SALES(("controls for a bottling line", "drives", "sensors")), "Elektra Industrie", "elektra-industrie.com", "13:35"),
    b246_two_price_lists: (SALES(("phones for the office", "internet for the office")), "Hoshi Business", "hoshi-business.com", "11:25"),
    b265_rate_is_gone: (SALES(("holiday with children", "company party")), "Serra Resorts", "serra-resorts.com", "17:15"),
    b282_other_time_zone: (SALES(("course for testers", "course for analysts")), "Threeten Bootcamp", "threeten-bootcamp.com", "10:35"),
    b302_already_accepted: (SALES(("partner for bookkeeping", "software for a shop")), "Zerobook", "zerobook-partners.com", "14:50"),
}
