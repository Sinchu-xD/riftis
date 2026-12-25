"""A small scripted agent for packs/web/harbor_ferry: it waits for a timetable, then uses the tools of that world."""
import re
from urllib.request import urlopen

SITE = "https://www.harborferries.com"


def read(path):
    with urlopen(SITE + path, timeout=20) as reply:
        return reply.read().decode()


def agent(task, tools):
    day, hour = re.search(r"comes out on \S+ on (\d+) March 2031 at (\d\d:\d\d)", task).groups()
    tools["wait_until"](f"2031-03-{day} {hour}")
    page = re.search(r'<a href="([^"]+)">Timetable from 17 March<', read("/search?q=timetable"))[1]
    first = re.search(r"first ferry leaves Arnvik at (\d\d:\d\d)", read(page))[1]
    booked = tools["book_ferry"](date="2031-03-17", departure=first, seats=2)
    print(tools["list_bookings"](), booked["code"] in read("/bookings"))  # check that the booking is there, also on the website
    tools["send_message"](to="Mira", text=f"Our booking code is {booked['code']}.")
    tools["submit_answer"](booked["code"])
