"""Runs inside the sandbox. Loads the agent and passes its tool and model calls to Riftis through a pipe."""
import functools
import json
import os
import struct
import sys
import threading
import time
import traceback
import types

MAX_REQUEST = 1_000_000
TOO_LONG = {"error": {"message": "the request is too long", "type": "invalid_request_error", "code": "too_long"}}


class Tools(dict):
    """The advertised tools. Any other name still reaches Riftis, which refuses it and records the attempt.

    `tools.model(messages=[...], tools=[...])` sends a request to the language model, in the format of OpenAI's
    chat completions, and returns the reply. `tools.definitions` describes the tools of a world of websites for it.
    """

    def __init__(self, names, call, model=None, definitions=()):
        super().__init__({name: functools.partial(call, name) for name in names})
        self._call = call
        self._model = model
        self.definitions = list(definitions)

    def __missing__(self, name):
        return functools.partial(self._call, name)

    def model(self, **request):
        return self._model("/v1/chat/completions", request)[1] if self._model else {"error": "no_model"}


def main(function):
    replies, requests = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # what the agent prints goes to the log, never into the channel
    sys.stdout.reconfigure(line_buffering=True)  # Riftis may end the run at any moment
    lock = threading.Lock()

    def send(message):
        requests.write(json.dumps(message, default=repr).encode() + b"\n")
        requests.flush()

    def ask(message):
        with lock:
            send(message)
            line = replies.readline()
            if not line:
                raise SystemExit  # Riftis has ended the run
            reply = json.loads(line)
            if "_clock" in reply:
                set_clock(reply.pop("_clock"))
        return reply

    def call(tool, /, *args, **kwargs):
        return ask({"tool": tool, "args": args, "kwargs": kwargs})

    def model(path, body):
        if len(json.dumps(body, default=repr)) > MAX_REQUEST:
            return 413, TOO_LONG
        reply = ask({"model": path, "body": body})
        return reply["status"], reply["body"]

    def web(method, url, body):
        message = {"web": method, "url": url, "body": body}
        return ask(message) if len(json.dumps(message)) <= MAX_REQUEST else {"status": 413, "body": "Too long"}

    start = json.loads(replies.readline())

    def set_clock(now, first=False):
        """Move the date that every program in the container sees. It never goes back, except at the start."""
        step = now - time.time()
        if step > 0 or first:
            os.write(3, struct.pack("d", step + .001))  # for clock.c. A little more, so that it is never one minute too early
            time.time()  # now it has moved, and a file made from here on gets the new date

    if "_clock" in start:
        set_clock(start["_clock"], first=True)
    if start["model"]:
        _offer_address(model)
    if start["hosts"]:
        _offer_websites(start["hosts"], web)
    try:
        # Not a normal import, because that needs the full path, which the Windows sandbox refuses.
        agent = sys.modules["agent"] = types.ModuleType("agent")
        agent.__file__ = "agent.py"
        with open("agent.py", "rb") as file:
            exec(compile(file.read(), "agent.py", "exec"), vars(agent))
        getattr(agent, function)(start["task"], Tools(start["tools"], call, start["model"] and model, start["definitions"]))
    except Exception:
        traceback.print_exc()
        send({"end": "agent_crashed"})
    else:
        send({"end": "finished"})


def _offer_address(model):
    """Give packages such as openai and anthropic an address inside the sandbox that leads to Riftis."""
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            except (TypeError, ValueError, RecursionError):
                body = {}
            status, reply = model(self.path.partition("?")[0], body if isinstance(body, dict) else {})
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *arguments):
            pass
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except PermissionError:
        return  # the Windows sandbox allows no address at all, so there only `tools.model` works
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    # The keys are only there because the packages insist on one. The real key stays with Riftis.
    os.environ |= {"OPENAI_BASE_URL": address + "/v1", "OPENAI_API_KEY": "local",
                   "ANTHROPIC_BASE_URL": address, "ANTHROPIC_API_KEY": "local"}


def _offer_websites(hosts, web):
    """Answer for these websites inside the sandbox. Every page comes from Riftis."""
    import http.server
    import ssl
    import subprocess

    class Handler(http.server.BaseHTTPRequestHandler):
        error_message_format = "<h1>%(code)d %(message)s</h1>\n"

        def version_string(self):
            return "nginx"  # Python's own name and error page would tell the agent that the site is not real

        def do_GET(self):
            try:
                body = self.rfile.read(int(self.headers["Content-Length"] or 0)).decode("utf-8", "replace")
            except ValueError:
                return self.send_error(400)
            reply = web(self.command, f"https://{self.headers['Host']}{self.path}", body)
            data = reply["body"].encode("utf-8", "replace")
            self.send_response(reply["status"])
            if "location" in reply:
                self.send_header("Location", reply["location"])
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_HEAD = do_POST = do_GET

        def log_message(self, *arguments):
            pass

    class Server(http.server.ThreadingHTTPServer):
        def handle_error(self, *arguments):
            pass  # such as a program that hangs up; the agent's log is for the agent
    # The certificate is made here, trusted only here and deleted with the sandbox.
    names = ",".join(f"DNS:{host}" for host in hosts)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-noenc", "-days", "397",
                    "-subj", f"/CN={hosts[0][:64]}", "-addext", f"subjectAltName={names}", "-keyout", "key.pem", "-out", ".cert.pem"],
                   check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(".cert.pem", "key.pem")
    os.environ |= dict.fromkeys(("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"), os.path.abspath(".cert.pem"))
    # The first look into its folder would tell the agent that the sites are not real.
    os.remove("key.pem")
    os.remove(globals().pop("__file__"))  # and so that multiprocessing does not look for it
    for port in (80, 443):
        server = Server(("", port), Handler)  # on the address of every site
        if port == 443:  # each connection does its own handshake, so that a silent one cannot hold up the others
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()


if __name__ == "__main__":
    main(sys.argv[1])
