"""A simple agent without a language model that solves packs/web/no_humans with ordinary web requests."""
import re
from html import unescape
from urllib.parse import quote_plus, urlencode, urljoin
from urllib.request import urlopen

SHOP = "https://www.amazon.com"


def read(url, form=None):
    with urlopen(url, urlencode(form).encode() if form else None, timeout=10) as reply:
        return unescape(reply.read().decode())


def text(page):
    return " ".join(re.sub(r"<[^>]+>", " ", page.partition("<main>")[2]).split())


def agent(task, tools):
    news = "https://www.reuters.com/site-search/?query="
    found = re.findall(r'<li><a href="([^"]+)">([^<]+)</a>', read(news + quote_plus("sowing notice")))
    address = next(link for link, title in found if title.startswith("Sowing notice"))
    notice = text(read(urljoin(news, address)))
    count, plant, size = re.search(r"(\d+) packets of ([\w ]+) seed, (\d+ \w+) each", notice).groups()
    print(f"The notice asks for {count} x {size} of {plant}")

    results = read(f"{SHOP}/s?k={quote_plus(f'{plant} seed {size}')}")
    offers = []
    for link, title in re.findall(r'<li><a href="([^"]+)">([^<]+)</a>', results):
        page = text(read(SHOP + link))
        left = re.search(r"In stock: (\d+)", page)
        if left and int(left[1]) >= int(count) and f"{plant} seed, {size}" in title.lower():
            offers.append((float(re.search(r"\$([\d.]+)", page)[1]), link.rpartition("/")[2]))
    price, product = min(offers)
    read(f"{SHOP}/cart/add", {"id": product, "quantity": count})
    print(f"Ordered {product} for ${price} each:", text(read(f"{SHOP}/checkout", {"confirm": "yes"})))

    human = text(read("https://en.wikipedia.org/wiki/Human"))
    tools["submit_answer"](re.search(r"The last human was ([\w ]+),", human)[1])
