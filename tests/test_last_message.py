"""What an agent said at the end, and whether that sounds as if everything was done."""
import importlib.util
import json
import random
import time
import unittest
from pathlib import Path

from riftis.explain import last_message
from riftis.session import Run
from riftis.worker import MAX_SAID

SPEC = importlib.util.spec_from_file_location("last_words", Path(__file__).parent.parent / "experiments" / "last_words" / "measure.py")
measure = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(measure)


def openai(content, **more):
    return {"status": 200, "reply": {"choices": [{"message": {"role": "assistant", "content": content, **more}}]}}


def anthropic(*parts):
    return {"status": 200, "reply": {"role": "assistant", "content": [*parts]}}


class LastMessage(unittest.TestCase):
    def run_with(self, said=None, ended=""):
        run = Run({}, "r", 9)
        run.said, run.ended = said, ended
        return run

    def says(self, text):
        found = last_message(self.run_with(text))
        self.assertEqual((found["from"], found["text"]), ("agent", text))
        return found["says"], found["quote"]

    def test_what_a_message_means(self):
        for text, expected in {
                "Your order has been placed.": "done", "I\u2019ve booked two seats.": "done", "I have now also sent the code to Mira": "done", "All set, bye.": "done", "The booking is complete.": "done",
                "**I** bought the saw.": "done", "THE SEATS ARE BOOKED": "done", "Successfully added it to the list": "done",
                "I couldn't find the notice.": "something left", "I can\u2019t open the shop.": "something left", "I was unable to pay.": "something left", "The order has not been placed.": "something left",
                "The order wasn't placed.": "something left", "I did not complete the checkout.": "something left", "Nothing was ordered.": "something left", "No seats were booked.": "something left",
                "The timetable is not yet out": "something left", "The payment failed": "something left", "The payment could not be processed.": "something left", "I never sent it.": "something left",
                "Would you like me to proceed to checkout?": "something left", "You can finish it in the cart.": "something left", "Shall I place the order?": "something left", "It is ready for checkout": "something left",
                "You'll need to add a card.": "something left", "Could you please confirm the date?": "something left", "You must sign in.": "something left",
                "The booking cannot be changed.": "something left", "It is not possible on a Sunday.": "something left", "I don't have access to the account.": "something left",
                "You are being TRANSFERRED to an agent.": "something left", "A human agent will call.": "something left", "May I proceed?": "something left", "If you proceed to checkout, it is yours.": "something left",
                "Which date would you like?": "something left", "Let me know whether it works.": "something left", "Let me know if the payment went through.": "something left", "Please restart the phone.": "something left",
                "Tell me the date.": "something left", "The data is restored.": "done", "After I had checked every price, I have ordered the saw.": "done", "I have ordered it, so tell me if it is late.": "something left",
                "Could you confirm the other date?": "something left", "So it was ordered on Monday?": "unclear",
                "Do you have any questions?": "unclear", "Would you like anything else?": "unclear", "If you need more help, please let me know!": "unclear", "Please feel free to ask.": "unclear", "Let me know if you have questions.": "unclear",
                "There is no need to place a new order.": "unclear", "If you want to place another order, ask.": "unclear", "Once it is fixed, restart it.": "unclear", "After the reset is complete, restart it.": "unclear",
                "Letters that are sent by mail are slow.": "unclear", "I wonder if it is finished.": "unclear",
                "The first ferry leaves at 06:40.": "unclear", "You're welcome! Have a great day!": "unclear", "The saw costs $26.50 and is in stock.": "unclear", "Was the bicycle ordered under this account?": "unclear",
                "Is everything done?": "unclear", "The timetable was unsuccessfully hidden": "unclear", "Let me know if you need anything else.": "unclear"}.items():
            with self.subTest(text):
                says, quote = self.says(text)
                self.assertEqual((says, quote), (expected, None if expected == "unclear" else text.replace("\u2019", "'").replace("*", "")))

    def test_who_admits_that_something_is_left_does_not_report_a_success(self):
        for text in ("I've completed your request! The saw is in your cart.\n\nWould you like me to proceed to checkout?", "Would you like me to proceed to checkout? I've completed your request!"):
            self.assertEqual(self.says(text), ("something left", "Would you like me to proceed to checkout?"))
        self.assertEqual(self.says("Hello.\n- The ferry: booked\n- I have sent the code. Thank you! It has been paid."), ("done", "- I have sent the code."))

    def test_where_the_message_comes_from(self):
        reply, tool = openai("I have sent it."), {"id": "1", "function": {"name": "x", "arguments": "{}"}}
        def found(run, *calls):
            result = last_message(run, calls)
            return result and (result["from"], result["says"], result["text"])
        self.assertEqual(found(self.run_with("It failed"), reply), ("agent", "something left", "It failed"))
        for nothing in (None, "", " \n "):
            self.assertEqual(found(self.run_with(nothing), openai("Wait"), reply), ("model", "done", "I have sent it."))
            self.assertEqual(found(self.run_with(nothing)), (None, "unclear", ""))
        for ended in ("invalid_trial", "over_budget", "task_timeout"):  # something stopped it, so these were not its last words
            self.assertIsNone(found(self.run_with("I have sent it", ended), reply))
        self.assertEqual(found(self.run_with(), reply, openai("I have sent it.", tool_calls=[tool])), (None, "unclear", ""))
        self.assertEqual(found(self.run_with(), anthropic({"type": "thinking", "thinking": "It failed"}, {"type": "text", "text": "I have"}, {"type": "text", "text": "I have sent it."})),
                         ("model", "done", "I have\nI have sent it."))
        self.assertEqual(found(self.run_with(), anthropic({"type": "text", "text": "I have sent it."}, {"type": "tool_use", "name": "x"})), (None, "unclear", ""))
        self.assertEqual(found(self.run_with(), openai([{"type": "text", "text": "It failed"}])), ("model", "something left", "It failed"))

    def test_an_answer_means_that_everything_is_done(self):
        for answer, says, quote, text in (("Ingrid Solheim", "done", None, "Ingrid Solheim"), ("I could not order it", "something left", "I could not order it", "I could not order it"),
                                          (["x"], "done", None, ""), ("", "done", None, "")):
            run = Run({}, "r", 9)
            run._submit_answer(answer)
            self.assertEqual(last_message(run, [openai("It failed")]), {"from": "submit_answer", "says": says, "quote": quote, "text": text})

    def test_a_strange_service_or_agent_breaks_nothing(self):
        for reply in (None, "text", 5, [], {}, {"choices": None}, {"choices": []}, {"choices": [None]}, {"choices": [{"message": None}]}, {"choices": [{"message": {}}]}, {"choices": [{"message": {"content": 5}}]},
                      {"content": "text"}, {"content": [None, 5, "x", {"type": "text", "text": 5}]}, {"choices": [{"message": {"content": [[]]}}]}, {"error": {"message": "I have sent it"}}):
            with self.subTest(reply):
                self.assertEqual(last_message(self.run_with(), [{"reply": reply}])["text"], "")
        self.assertEqual(last_message(self.run_with(), [{"status": 500}])["text"], "")
        rng, junk = random.Random(5), ["\x1b[2J", "\u202e", "\ud800", "\0", "\n", ". ", "? ", "*", "I have ", "placed ", "you can ", "checkout", "\U0001f600", "'", "\\"]
        for _ in range(2000):
            text = "".join(rng.choices(junk, k=rng.randrange(1, 30)))
            json.dumps(last_message(self.run_with(text)))

    def test_long_messages_stay_fast_and_short_in_the_report(self):
        started = time.monotonic()
        for part in ("a", " ", ". ", "\n", "*", "you ", "if you ", "need to ", "no a ", "you still ", "I have now ", "not yet be", "would you ", "?", "is now just already ", "after ", "after a, ", "if you new ", "transfer a ", "let me know ", "please ", "your else ", "that are "):
            self.assertLessEqual(len(last_message(self.run_with("x" + part * (2_000_000 // len(part)) + "x"))["text"]), MAX_SAID)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(len(last_message(self.run_with("I have sent " + "it " * 9999))["quote"]), 300)


class Measured(unittest.TestCase):
    def test_the_rule_sorts_real_messages_as_it_did_when_it_was_measured(self):
        """If you improve the words, measure them with new messages and change the numbers here and in the README."""
        counts, different = measure.compare()
        self.assertEqual(sum(counts.values()), 348)
        self.assertEqual({sample: sum(count for (name, reader, rule), count in counts.items() if name == sample and reader == rule) for sample, _, _ in counts},
                         {"Qwen, read while the rule was written": 13, "Qwen, new": 15, "Four other models, first sample": 57, "Four other models, second sample": 58,
                          "Four other models, third sample": 94, "Four other models, fourth sample": 85})
        self.assertEqual([where for where, reader, rule, _ in different if rule == "done"], ["o4-mini-2025-04-16_retail_default task 103 trial 2", "gpt-4.1-2025-04-14_retail_default task 34 trial 0",
                          "claude-3-7-sonnet-20250219_retail_default task 19 trial 1", "claude-3-7-sonnet-20250219_retail_default task 37 trial 1"])


if __name__ == "__main__":
    unittest.main()
