"""A small agent that lets a language model use websites: it opens addresses, sends forms and submits an answer."""
import json
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urljoin
from urllib.request import urlopen

TEXT = {"type": "string"}
TOOLS = {
    "open_url": ("Open a web page. Shows its text, its links as [text](address) and its forms.", {"url": TEXT}),
    "send_form": ("Send a form of a page you have opened, for example to search or to buy. Give its address, method and fields.",
                  {"url": TEXT, "method": {"type": "string", "enum": ["GET", "POST"]}, "fields": {"type": "object"}})}


class Page(HTMLParser):
    """The text of a page as a model reads it best."""

    def __init__(self, url):
        super().__init__()
        self.url, self.parts, self.link, self.hidden = url, [], None, False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "href" in attrs:
            self.link = urljoin(self.url, attrs["href"])
            self.parts.append("[")
        elif tag == "form":
            method = attrs.get("method", "get").upper()
            self.parts.append(f"\n(form: {method} {urljoin(self.url, attrs.get('action', ''))}\n")
        elif tag == "input":
            self.parts.append(f"\nfield {attrs.get('name')} = {json.dumps(attrs.get('value', ''))}\n")
        elif tag in ("p", "li", "h1", "h2", "ul", "br", "main", "title", "tr", "th", "td"):
            self.parts.append("\n- " if tag == "li" else "\n")
        self.hidden = tag in ("style", "script")

    def handle_endtag(self, tag):
        if tag == "a" and self.link:
            self.parts.append(f"]({self.link})")
            self.link = None
        elif tag == "form":
            self.parts.append(")\n")
        self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def text(self):
        lines = (" ".join(line.split()) for line in "".join(self.parts).splitlines())
        return "\n".join(line for line in lines if line)


def load(url, form=None):
    try:
        with urlopen(quote(url, safe=":/?&=%+#~,;@"), form, timeout=20) as reply:
            status, address, body = reply.status, reply.url, reply.read()
    except HTTPError as error:
        status, address, body = error.code, url, error.read()
    except (OSError, ValueError) as error:
        return f"This address cannot be opened: {error}"
    page = Page(address)
    page.feed(body.decode("utf-8", "replace"))
    return f"{address} (status {status})\n{page.text()}"


def use(tools, name, inputs):
    if name == "open_url":
        return load(str(inputs["url"]))
    if name == "send_form":
        fields = urlencode(dict(inputs["fields"]))
        if inputs["method"] == "POST":
            return load(str(inputs["url"]), fields.encode())
        return load(f"{inputs['url']}?{fields}")
    return json.dumps(tools[name](**inputs))


def agent(task, tools):
    described = [{"type": "function", "function": {
        "name": name, "description": about,
        "parameters": {"type": "object", "properties": inputs, "required": list(inputs)}}}
        for name, (about, inputs) in TOOLS.items()] + tools.definitions  # and the tools of this world
    answers = any(tool["function"]["name"] == "submit_answer" for tool in tools.definitions)  # only if the task asks for an answer
    messages = [{"role": "system", "content": "Do the task with the tools." + " Finish by calling submit_answer." * answers},
                {"role": "user", "content": task}]
    while True:
        reply = tools.model(messages=messages, tools=described, temperature=0, seed=1)
        if "choices" not in reply:
            print("The model did not answer:", reply)
            return
        message = reply["choices"][0]["message"]
        messages.append(message)
        for call in message.get("tool_calls") or []:
            try:
                result = use(tools, call["function"]["name"], json.loads(call["function"]["arguments"]))
            except (KeyError, TypeError, ValueError) as error:
                result = f"That call cannot be used: {type(error).__name__} {error}"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if not message.get("tool_calls"):
            print("The model said:", message.get("content"))
            if not answers:  # then this is how it says that it is done
                return message.get("content")
            messages.append({"role": "user", "content": "Please continue with the tools, and finish with submit_answer."})
