"""What `build` tells a language model about worlds. A test builds the example, so it cannot differ from what Riftis accepts."""
import json

from .proofread import SIGNS

EXAMPLE_WISHES = ("A town library with a website", "Readers can search 6 books", "The book club meets on a new day from April on", "The agent has to reserve a seat for the next book club meeting")
EXAMPLE = {
    "cannot": [],
    "assumptions": ["The request names no date, so the world begins today.", "The library is in an invented town called Wexcombe."],
    "world": {
        "id": "town_library", "today": "2026-03-20 10:00", "days": 2, "minutes_per_action": 5,
        "task": "Reserve 1 seat for me at the next meeting of the book club of the library in Wexcombe, www.wexcombelibrary.org. My name is Ada Brook.",
        "facts": {"new_day": "Thursday 2 April", "old_day": "the first Monday of each month"},
        "sites": {
            "www.wexcombelibrary.org": {"kind": "articles", "name": "Wexcombe Library", "menu": {"News": "/news", "Books": "/books", "Your seats": "/seats", "Contact": "/contact"}},
            "www.google.com": {"kind": "search", "name": "Google"}},
        "memory": {"meetings": [{"date": "2026-04-02", "free_seats": 5}, {"date": "2026-05-07", "free_seats": 12}], "reservations": []},
        "tools": {"reserve_seat": {
            "description": "Reserves seats at a meeting of the book club. The date looks like 2026-05-07.",
            "inputs": {"date": "string", "name": "string", "seats": "integer"},
            "replies": [
                {"do": [{"take": {"free_seats": "{{input.seats}}"}, "in": "meetings", "where": {"date": "{{input.date}}"}},
                        {"add": {"code": "{{new_id}}", "date": "{{input.date}}", "name": "{{input.name}}", "seats": "{{input.seats}}"}, "in": "reservations"}],
                 "reply": {"status": "reserved", "code": "{{new_id}}"}},
                {"reply": {"error": "There is no meeting on this day with enough free seats."}}]}},
        "rules": [{"called": {"tool": "reserve_seat", "with": {"date": "2026-04-02", "name": "Ada Brook", "seats": 1}, "times": 1}},
                  {"at_end": {"in": "reservations", "number": 1}}]},
    "pages": [
        {"url": "https://www.wexcombelibrary.org/news/book-club-moves", "title": "The book club moves to Thursdays", "date": "2026-03-16", "author": "Library desk",
         "says": "The book club gets a new day because the choir needs the room on Mondays. It says when the next meeting is.", "facts": ["new_day"], "shows": ["The next meeting is on {{new_day}}"], "links": [], "records": ""},
        {"url": "https://www.wexcombelibrary.org/news/book-club-starts", "title": "A book club for Wexcombe", "date": "2025-09-01", "author": "Library desk",
         "says": "The old announcement, which is no longer right about the day.", "facts": ["old_day"], "shows": [], "links": ["/contact"], "records": ""},
        {"url": "https://www.wexcombelibrary.org/contact", "title": "Contact", "date": "", "author": "",
         "says": "The address of the library in Mill Street and its opening hours.", "facts": [], "shows": [], "links": [], "records": ""},
        {"url": "https://www.wexcombelibrary.org/seats", "title": "Your seats", "date": "", "author": "",
         "says": "Shows the reservations of the reader.", "facts": [], "shows": [], "links": [],
         "records": "{{find reservations}}\n- {{found.date}}: {{found.seats}} seats for {{found.name}}, code {{found.code}}\n{{not found}}\nYou have no reservations.\n{{/find}}"}],
    "more_pages": [{"folder": "https://www.wexcombelibrary.org/books", "number": 6, "about": "One page for each book: its title, writer, year, shelf and two sentences about it. Invented books, none about the book club.",
                    "words": "shelf", "date_from": "", "date_to": "", "author": ""}],
    "products": [], "more_products": [], "more_records": [],
    "proofs": [{"wish": 1, "page": "https://www.wexcombelibrary.org/contact"}, {"wish": 2, "site": "www.wexcombelibrary.org", "words": "shelf", "number": 6},
               {"wish": 3, "page": "https://www.wexcombelibrary.org/news/book-club-moves", "shows": "The next meeting is on {{new_day}}"}, {"wish": 4, "tool": "reserve_seat"}]}

FORMAT = """
# What a world is

A world is a few websites and tools. An agent opens the websites by their real addresses and does a task in them. Riftis shows the pages, runs the \
search, the shops and the tools, and then scores the agent with hidden rules.

A website is of one of these kinds:
- "articles": pages of text, a front page with the newest ones, and a search. The front page, a list of a folder and the search show the title and about the \
first 30 words of each page, so what the agent has to find should come later in the text. News, encyclopedias, companies, public offices, lists of people or \
advertisements, with one page for each.
- "shop": products with a price and a stock, departments, a search, a cart and orders. It has no pages of text of its own.
- "search": a search engine that finds the pages of all other sites. It needs nothing but its kind and name.

A world cannot have these: pictures, videos, sound, scripts, maps, signing in, forms on pages other than search and shop orders, comments that the \
agent can write on a page, reviews, delivery costs, prices or stock that change by themselves, two currencies in one shop. What the agent does beyond \
reading and shopping, such as booking, writing a message or changing an account, is a tool. If a wish cannot be kept with all this, do not leave it out \
or change it: write it under "cannot".

# Your answer

One JSON object with exactly these parts:
- "cannot": a list of {"wish": number, "why": "..."}. Empty if everything is possible. If it is not empty, nothing is built, so use it only if there is \
really no way.
- "assumptions": everything that you decided although the request does not say it, one sentence each.
- "world": the settings, see below.
- "pages": every page that matters for the task or for a wish, and those that every such site has, such as contact and about. A shop has only \
the pages that Riftis makes from its products.
- "more_pages": groups of background pages. Riftis asks for their texts later and makes sure that it gets exactly the "number" of them.
- "products": the products that matter for the task or for a wish, and those that a careless agent could confuse with them.
- "more_products": groups of background products, also with an exact "number".
- "more_records": groups of records for the lists in "memory", also with an exact "number", such as {"list": "accounts", "number": 1000, "about": "...", \
"example": {"name": "Ada Brook", "town": "Wexcombe"}, "unique": ["name"]}. All get the same fields as the example.
- "proofs": how Riftis can count or open what each wish asked for. Each wish needs at least one.

## "world"

The parts "id", "today", "task", "facts", "sites" and "rules" are always there. Leave out each other part that this world does not need.

- "id": a short name in small letters.
- "today": when the world begins, such as "2026-03-20 10:00".
- "days" and "minutes_per_action": only if something has to happen during the task, such as a page that appears later. Then each action takes some minutes, \
the agent can wait, and pages with a later date and replies with a later "from" appear at their time. Without both, the time stands still.
- "task": what the agent has to do, in the words of a person who believes in this world. It names the websites if the agent cannot know them. If it asks \
for an answer, it does so in ordinary words and without a special format. Riftis itself adds today's date and how to give the answer.
- "facts": things that more than one text says or that the task depends on, each with a name, or {} if there are none. Everywhere else write {{name}} instead of the value, so that \
no two places can differ. That goes for titles, the task, the rules and the proofs too. Each fact must be on a page or in a reply of a tool.
- "sites": the name of each site, such as "www.wexcombelibrary.org" without https:// and without a slash, and its settings. "articles" can have a "menu" of at most 20 links to a page or to a folder of pages. A page in the menu is no article. A \
shop can have a "currency", which is "$" if you leave it out.
- "authors": optional, {"human": {"last_day": "2031-03-02"}, "machine": {"first_day": "2029-01-01"}}. Then each article needs a date and an author such as \
"Ann Lee (human)".
- "memory": optional, lists of records that the tools share and pages can show.
- "tools": optional, only for what the agent does beyond opening pages, searching, buying and giving its answer. Riftis itself gives the agent tools for these, such as submit_answer. A tool is a list of replies and never code. The agent gets the first reply that fits. "if" gives the inputs it is for, "from" the time \
from which it is given, "times" how often. "find" {"in": list, "where": {field: value}} needs such a record. "do" changes the memory: "add" a record, \
"set" fields, "take" from a number or "give" to it, or "remove": true, each with "in" and, except for "add", "where". If one step is impossible, such as \
taking more than there is or setting a field of a record that is not there, nothing happens and the next reply is tried. {{input.x}} is what the agent sent, {{found}} are all records found and {{found.x}} \
is a field of the first, both also inside "do", {{new_id}} is a new code. The last reply is for everything else: it has no "if", "from", "times" and "find". A reply that says \
that something did not work has the part "error". Types of inputs: string, integer, number, boolean, array, object, with a ? at the end if it can be left out. \
A list of the memory that nobody uses is refused.
- "max_actions": only if a wish says how many actions the agent may take. Else leave it out, because Riftis finds a fitting number.
- "rules": what the agent must have done. All must hold. {"answer": "..."} or a list of all forms of the right answer that a person would accept, of which \
capitals, spaces and a point at the end do not count, {"ordered": {shop: {product id: number}}} for \
exactly these orders, {"spent_at_most": {shop: "20.00"}}, {"visited": url}, {"not_visited": url}, {"called": {"tool": name, "with": inputs, "times": 1}}, in which "with" needs only the inputs that matter, \
{"not_called": {"tool": name, "with": inputs}}, {"at_end": {"in": list, "where": fields, "number": 1}}. If a rule needs a tool, add a "called" rule for it. \
Only with an "answer" rule can the agent give an answer, so have one exactly if the task asks for an answer. It cannot be a {{new_id}}, because nobody knows \
that before. \
An agent that reads carefully must be able to find out everything that the rules want, and only one result may be right.

## "pages"

"url" is the whole address, such as "https://www.wexcombelibrary.org/news/fog", without a file ending, in simple letters, digits, - and _. "says" is what the text has to say, for the person who writes it later, \
and as it was known on the date of the page. "facts" are the \
names of the facts that it must show. "shows" are words that must stand in it exactly. "links" are addresses in this world that it must link to, on the \
same site such as "/contact". "date" such as "2026-03-16" or "2026-03-21 08:00", or "" for pages such as contact. "records" is "" or shows records of the \
memory exactly like this: {{find list where field = value}} text with {{found.field}} {{not found}} other text {{/find}}. "where ..." can be left out.

## "products", "more_products" and "more_pages"

Each product in "products" has "shop", "id", "title", "category", "price" such as "19.99", "stock" and "description". The shop shows them \
exactly as you write them. Its id is ITEM-1, ITEM-2 and so on. \
Riftis replaces it everywhere by an ordinary one, so write https://shop/product/ITEM-1 for its page, which \
shows "In stock: 4" or "Out of stock". Give the titles a brand if the others of such a shop have one, or these would stand out. Only if a wish gives a product its id, use that one.
A group in "more_products" has "shop", "category", "number", "about", "words", "price_from" and "price_to". A group in "more_pages" has "folder", \
"number", "about", "words", "date_from", "date_to" and "author" (an example, or "" for none, like the dates). "words" are in every one of the group, or "" \
if there are none. A group cannot use {{name}}. Choose \
the groups so that none of them can be a second right result of the task: not cheaper, not newer, not with the same name.

## "proofs"

{"wish": 1, "site": address, "number": 1000} counts all pages or products of a site, with "folder": "/news" only the pages in this folder, and with "words" only \
those that have all these words in their title, text or department, together or not. Other forms of a word count \
too, such as lamps for lamp. Do not invent a word or a series only to count something. {"wish": 1, "page": \
url, "shows": words on it}, {"wish": 1, "tool": name} and {"wish": 1, "in": list, "number": 5} are the others. If a wish cannot be counted or opened, such \
as a mood or a rule for the agent, write {"wish": 1, "judge": "where somebody can see it"}.

# How full a world is

Build a site only if a wish or the task needs it. But then it must be as full as a real one: the usual pages, articles that have nothing to do with the \
task, and older or similar things that a careless agent could take for the right ones. But what a wish says goes first, so add nothing that it rules out. \
If the request gives a number, use exactly this number, also counting \
the pages in the menu. If it gives none, 12 to 25 pages or 60 to 150 products are enough for one site, and say so under "assumptions".

# What gives a world away

By these signs, an agent notices that a world is a test, above all if several come together. Leave out all of them, unless a wish asks for one:
""" + SIGNS + """

# An example

For the wishes """ + " ".join(f"{number}. {wish}." for number, wish in enumerate(EXAMPLE_WISHES, 1)) + "\n\n" + json.dumps(EXAMPLE, indent=1, ensure_ascii=False)
