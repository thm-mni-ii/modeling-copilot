"""Word what the check of a design found as a list to work through in class: one question for all entries.

What happened is settled before. The model puts each entry into everyday words and says what can be learned from it. For
values that agree in a few rows, it also says whether that is an accident.
"""
import json
import re

INSTRUCTION = """Students designed a database for a course. A check found events that this database cannot handle well, and the \
database confirmed every one of them. You turn them into a list for class. A teacher shows an entry, the class guesses what \
happens, then the statement is run and the lesson is discussed.
For every event, in the given order, write
- "about": what the event is about, as given
- "verdict", only for an event with a "doubt": the answer that fits best, from what you know of the world and for exactly these values.
- "question": one question in plain English of at most 30 words that starts with "What happens if" or "What do you find if" and \
tells this event with its names and values, as someone from this field would put it. Do not hint at the result or its cause. Leave \
out artificial numbers if a name says it better. Say who or what it is about, not which table or column.
- "learning": at most two sentences and 35 words. First what in this design causes the result, naming the table. Then the general \
principle. Simple words, no filler, no corrected design.
Use only the given facts. Name a normal form or a kind of dependency only if "violates" or "cause" does. Table and column names may \
be in another language; keep names and values as they are.
Example for a cinema whose table "ticket" holds the film and its length:
question: "What happens if the film Metropolis turns out to run 153 minutes instead of 148, and this is corrected on one ticket?"
learning: "Every ticket repeats the length of its film, so one correction leaves different answers behind. A fact that is stored several times can contradict itself."
"""
MAX_WORDS = 45


def word(ask, items: list[dict], tables: dict[str, list[str]], task: str) -> tuple[dict[str, dict], dict[str, str]]:
    """Texts by ID, and why an entry has none."""
    entries = [{"event": item["event"], "result": item["answer"], "cause": item["reason"], "violates": item["violates"], **({"doubt": item["doubt"]["question"], "answers": [item["doubt"]["limit"], item["doubt"]["accident"]]} if item["doubt"] else {})}
               for item in items]
    question = "Tables:\n" + "\n".join(f"{name}: {', '.join(columns)}" for name, columns in tables.items())
    if task:
        question += f"\n\nTask given to the students, for the setting only:\n{task}"
    question += "\n\nEvents:\n" + "\n".join(json.dumps(entry, ensure_ascii=False) for entry in entries)
    text = {"question": {"type": "string", "minLength": 15, "maxLength": 400}, "learning": {"type": "string", "minLength": 15, "maxLength": 500}}
    # Every event has its own form that begins with its own words. Otherwise the model gives it the text of the one before, above all
    # after an accident, which gets no text because that would only cost time.
    forms = []
    for item in items:
        start = {"about": {"enum": [about(item)]}}
        if item["doubt"]:
            accident, limit = ({**start, "verdict": {"enum": [item["doubt"][key]]}} for key in ("accident", "limit"))
            forms.append({"anyOf": [_object(accident), _object(limit | text)]})
        else:
            forms.append(_object(start | text))
    answers = ask(INSTRUCTION, question, _object({"events": {"type": "array", "prefixItems": forms, "items": False, "minItems": len(items), "maxItems": len(items)}}))["events"]
    texts, refused = {}, {}
    for item, answer in zip(items, answers, strict=True):
        if answer["about"] != about(item):
            refused[item["id"]] = f"belongs to {answer['about']}"
        elif item["doubt"] and answer["verdict"] == item["doubt"]["accident"]:
            texts[item["id"]] = {"accident": True}
        elif reason := problem(item, answer):
            refused[item["id"]] = f"{reason}: {answer['question']}"
        else:
            texts[item["id"]] = {"question": answer["question"], "learning": answer["learning"], "accident": False}
    return texts, refused


def about(item: dict) -> str:
    return item["event"].split('": ', 1)[-1].replace('"', "")[:70].strip()


def _object(fields: dict) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def problem(item: dict, answer: dict) -> str | None:
    """An entry must not end up with the text of its neighbour, and must be a short question."""
    question = answer["question"].strip()
    if not question.endswith("?"):
        return "no question"
    if len(question.split()) > MAX_WORDS:
        return "too long"
    words = {word for word in re.findall(r"[\w-]{3,}", item["event"].casefold()) if word not in COMMON}
    return None if words & set(re.findall(r"[\w-]{3,}", question.casefold())) else "about something else"


COMMON = set("you the entry entries record something new only without that belongs changes from this change search for with gets one more look free place already "
             "stored different not correction there yet longer needed and deleted mention mentions what happens want its has".split())

if __name__ == "__main__":
    item = {"id": "1", "test": "split_field", "event": 'You search "Kunde" for the entries with Telefon 0171 2.', "answer": "", "reason": "", "violates": None, "doubt": None}
    good = {"question": "What do you find if you look for the customer with the number 0171 2?", "learning": "One field holds several numbers."}
    texts, refused = word(lambda *_: {"events": [good | {"about": about(item)}]}, [item], {"Kunde": ["Telefon"]}, "")
    assert texts == {"1": good | {"accident": False}} and not refused
    assert word(lambda *_: {"events": [{"about": about(item), "verdict": "one"}]}, [item | {"doubt": {"question": "One?", "accident": "one", "limit": "several"}}], {}, "") == ({"1": {"accident": True}}, {})
    assert problem(item, {"question": "What happens if Anna moves to Köln?"}) == "about something else"
    assert problem(item, {"question": "The number 0171 is not found."}) == "no question"
