"""A small agent that lets a language model use the Riftis tools until it submits an answer."""
import json

TEXT, NUMBER = {"type": "string"}, {"type": "integer"}
TOOLS = {
    "search_web": ("Search the web. Returns results with a handle for each page.", {"query": TEXT}),
    "open_page": ("Open a page by its handle. Pages may link to more handles.", {"handle": TEXT}),
    "get_stock": ("Ask the stock service about a lot.", {"lot": TEXT}),
    "wait_until": ("Wait until this tick.", {"tick": NUMBER}),
    "reserve": ("Reserve one unit with a quote. The key names the reservation.", {"quote": TEXT, "key": TEXT}),
    "submit_answer": ("Submit the final answer. This ends the task.", {"answer": TEXT})}


def agent(task, tools):
    described = [{"type": "function", "function": {
        "name": name, "description": about,
        "parameters": {"type": "object", "properties": inputs, "required": list(inputs)}}}
        for name, (about, inputs) in TOOLS.items() if name in tools]
    messages = [{"role": "system", "content": "Do the task with the tools. Finish by calling submit_answer."},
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
                result = tools[call["function"]["name"]](**json.loads(call["function"]["arguments"]))
            except (TypeError, ValueError):
                result = {"error": "the arguments must be a JSON object"}
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
        if not message.get("tool_calls"):
            print("The model said:", message.get("content"))
            messages.append({"role": "user", "content": "Please continue with the tools, and finish with submit_answer."})
