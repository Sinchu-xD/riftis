"""How often Riftis sorts the last message of an agent as a reader did. Prints a table and every difference."""
import collections
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from riftis.explain import last_message


def compare():
    """(sample, reader, Riftis): how often, and the messages on which they differ."""
    counts, different = collections.Counter(), []
    for row in json.loads((HERE / "messages.json").read_text("utf-8")):
        found = last_message(SimpleNamespace(ended="", said=row["text"]))
        counts[row["sample"], row["reader"], found["says"]] += 1
        if found["says"] != row["reader"]:
            different.append((row["from"], row["reader"], found["says"], found["quote"]))
    return counts, different


if __name__ == "__main__":
    counts, different = compare()
    for sample in dict.fromkeys(sample for sample, _, _ in counts):
        some = {pair: count for (name, *pair), count in counts.items() if name == sample for pair in [tuple(pair)]}
        print(f"{sample}: {sum(count for (reader, rule), count in some.items() if reader == rule)} of {sum(some.values())} the same")
        for (reader, rule), count in sorted(some.items()):
            print(f"    reader: {reader:<16}Riftis: {rule:<16}{count}")
    for where, reader, rule, quote in different:
        print(f"{where}: {reader}, but Riftis says {rule}: {ascii(quote)}")
