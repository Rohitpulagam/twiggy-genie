"""Stateful acceptance checks against an isolated service and the supplied seed."""

from test_atomic_cart import client, chat


def run():
    with client(budget=500) as h:
        _, initial = chat(h, "order dosa")
        for question, amount in [
            ("What if I make it two?", 686),
            ("Can you tell me how much two would cost?", 686),
            ("Would doubling it put me over my budget?", 686),
            ("I only want a price for three, please", 1029),
            ("What if I remove it?", 0),
            ("Would tripling it put me over my budget?", 1029),
        ]:
            a, items = chat(h, question)
            assert (
                items == initial
                and a["kind"] == "estimate"
                and f"₹{amount}." in a["text"]
                and not a.get("confirmation_id")
            )
            assert ("exceeds" in a["text"]) == (amount > 500)
        for text in [
            "how much is pizza",
            "I was going to order dosa but changed my mind",
            "Please leave my dosa as it is",
            "Never remove the dosa",
            "Don't add another dosa",
            "I am not asking you to order dosa",
            "yes",
        ]:
            a, items = chat(h, text)
            assert items == initial and a["kind"] not in {"preview", "estimate"}
    with client() as h:
        a, original = chat(h, "order dosa")
        assert chat(h, "show me cheaper options")[1] == original
        question, cart = chat(h, "the first one")
        assert cart == original and question["kind"] == "clarify"
        changed, new = chat(h, "yes")
        assert changed["kind"] == "preview" and new != original
        restored, items = chat(h, "undo that")
        assert items == original and restored["confirmation_id"] != a["confirmation_id"]
        assert chat(h, "undo that")[0]["kind"] == "blocked"
    with client() as h:
        a, items = chat(h, "order a dosa for me and an idli for my friend")
        assert len(items) == 2
        b, after = chat(h, "what if I make the dosa two?")
        assert items == after and "₹953." in b["text"]
    with client() as h:
        assert not chat(h, "order two dosas or three idlis under ₹1000")[1]
        _, items = chat(h, "second one")
        assert len(items) == 1 and items[0]["quantity"] == 3 and "Idli" in items[0]["name"]
    with client() as h:
        assert chat(h, "Which one?")[0]["kind"] == "clarify"
    print("Stateful checks passed")


if __name__ == "__main__":
    run()
