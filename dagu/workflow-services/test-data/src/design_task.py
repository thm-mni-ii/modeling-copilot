"""Word one case of a database design as an everyday task. The case itself is fixed and already verified."""
import json
import re

INSTRUCTION = """You write one short exercise for students who have designed a database and now work with it.
They get one everyday case, predict the result, carry the case out and explain what they have seen.
Write simple, natural English and address the student as "you". Copy names of people and things and all values exactly as they are given, also German ones.
Translate the names of tables and columns into everyday words: write "the customer Meier" and not "Kunde Name Meier".

- situation: what happens in everyday life and what you have to record or look up, in one to three short sentences. A little story from the setting of the tables, not a description of tables. Use the given values.
- question: one short open question that asks for a prediction. It must not reveal whether anything goes wrong and does not mention entries that are already there.
- reflection: one question for after the result. It directs the attention to the fact in real life that the tables do not represent well. It asks, it does not explain and does not suggest a change.

The background is only for you: the situation has to agree with it, and the reflection may use it. Do not invent further facts, and do not guess anybody's gender. Do not say that something fails, is refused, is wrong or is a problem.
Never mention keys, normal forms, constraints, redundancy, dependencies, relationships or new tables and columns."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["situation", "question", "reflection"],
          "properties": {name: {"type": "string", "minLength": 15, "maxLength": length} for name, length in (("situation", 500), ("question", 250), ("reflection", 300))}}

# Rule and repair stay hidden in every text, the consequence only in those the student reads before the prediction.
RULE = re.compile(r"\b(primary|foreign|unique|composite)?\s*\bkeys?\b|\bidentifiers?\b|normal\s*form|normali[sz]|\b[123]nf\b|bcnf|constraint|redundan|anomal|\bunique|dependen|violat"
                  r"|\b(new|own|separate|another|additional|extra|second)\s+(table|column|attribute|field|entity)|schlüssel|normalform", re.IGNORECASE)
CONSEQUENCE = re.compile(r"\b(refus|reject|fail|error|problem|conflict|impossible|inconsisten|contradict|duplicate|cannot|can't|not (be )?(possible|accept|allow|work))", re.IGNORECASE)


def problems(texts: dict, mentions: list[list[str]]) -> list[str]:
    """Why these texts cannot be used; `mentions` lists what the situation has to name, each with its alternatives."""
    found = [f'"{match[0].strip()}" in {name} hints at the rule' for name, text in texts.items() if (match := RULE.search(text))]
    found += [f'"{match[0]}" in {name} gives the result away' for name in ("situation", "question") if (match := CONSEQUENCE.search(texts[name]))]
    found += [f"{name} is not a question" for name in ("question", "reflection") if not texts[name].rstrip().endswith("?")]
    situation = texts["situation"].casefold()
    # A date may be written out in words.
    return found + [f"the situation does not mention {alternatives[0]}" for alternatives in mentions
                    if not re.match(r"\d{4}-\d\d-\d\d", alternatives[0]) and not any(text.casefold() in situation for text in alternatives)]


def word(ask, case: dict, task: str) -> tuple[dict | None, list[dict]]:
    """Usable texts or None, and every attempt with its problems."""
    facts = {"table": case["tableLabel"], "case": case["event"], "background": case["background"], "the question is about": case["question"], "the reflection is about": case["reflection"]}
    question = json.dumps(facts, ensure_ascii=False, indent=1) + (f"\n\nThe tables were designed for this assignment:\n{task[:3000]}" if task else "")
    # Values in the case itself may contain any word.
    given = case["event"].casefold()
    attempts = []
    for _attempt in range(2):
        texts = {name: text.strip() for name, text in ask(INSTRUCTION, question, SCHEMA).items()}
        found = [problem for problem in problems(texts, case["mentions"]) if not (match := re.match(r'"(.+?)" in', problem)) or match[1].casefold() not in given]
        attempts.append({"texts": texts, "problems": found})
        if not found:
            return texts, attempts
        question += f"\n\nYour last answer was not usable: {'; '.join(found)}. Write it again.\n{json.dumps(texts, ensure_ascii=False)}"
    return None, attempts


if __name__ == "__main__":
    good = {"situation": "Anna Müller from Wetzlar registers.", "question": "What will the table contain?", "reflection": "Who is meant?"}
    assert not problems(good, [["Müller"]])
    assert problems(good, [["Schulz"]])
    assert problems(good | {"reflection": "Is the primary key right?"}, [])
    assert problems(good | {"question": "Why is it rejected?"}, [])
    assert not problems(good | {"reflection": "Why was it rejected?"}, [])
