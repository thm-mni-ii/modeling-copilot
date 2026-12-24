"""Read names, UML attribute lines and cardinalities from the texts of a diagram."""
import re
import unicodedata

# Same attribute-free tags as web/src/utils/htmlLabels.ts; all other text is literal.
FORMATTING_TAG = re.compile(r"</?(?:b|strong|i|em|u|br|div)\s*/?>", re.IGNORECASE)
LINE_TAG = re.compile(r"<br\s*/?>|</?div\s*>", re.IGNORECASE)
INLINE_FORMATS = {"underline": "u", "italic": "i|em"}
# PostgreSQL cuts names after 63 bytes; the rest is room for a number.
MAX_NAME_BYTES = 58

TYPES = {
    "varchar": ("string", "str", "text", "varchar"),
    "char": ("char", "character"),
    "integer": ("int", "integer", "long", "short", "bigint", "smallint"),
    "decimal": ("decimal", "numeric", "number", "float", "double", "real", "money"),
    "boolean": ("bool", "boolean"),
    "date": ("date",),
    "time": ("time",),
    "datetime": ("datetime", "timestamp"),
}
TYPE_NAMES = {alias: neutral for neutral, aliases in TYPES.items() for alias in aliases}

RANGE = r"\d+\.\.(?:\d+|n|m|\*)"
CARDINALITY = rf"{RANGE}|\(\s*\d+\s*,\s*(?:\d+|n|m|\*)\s*\)|\d+|mc|cm|c|m|n|\*"
PAIR = re.compile(rf"({CARDINALITY})\s*[:/–—-]\s*({CARDINALITY})", re.IGNORECASE)


def type_details(kind: str, stated: str = "") -> dict:
    """Length or digits as stated in `varchar(80)` or `decimal(10,2)`, else the usual ones; empty for other types."""
    numbers = [int(number) for number in re.findall(r"\d+", stated)[:2] if len(number) < 6]
    if kind == "varchar":
        return {"length": numbers[0] if numbers and 1 <= numbers[0] <= 10_000 else 255}
    if kind == "char":
        return {"length": numbers[0] if numbers and 1 <= numbers[0] <= 255 else 1}
    if kind == "decimal":
        precision, scale = (*numbers, 0)[:2] if numbers else (10, 2)
        return {"precision": precision, "scale": scale} if 1 <= precision <= 38 and scale <= min(30, precision) else {"precision": 10, "scale": 2}
    return {}


def plain_text(label: str) -> str:
    return FORMATTING_TAG.sub("", LINE_TAG.sub("\n", label)).replace("\xa0", " ").strip()


def one_line(label: str) -> str:
    """The name in a label; a stereotype such as <<abstract>> is not part of it."""
    return " ".join(re.sub(r"<<[^>]*>>|«[^»]*»", "", plain_text(label)).split())


def has_format(node: dict, name: str | None) -> bool:
    """True if the cell or tags around its whole text carry the format."""
    if name is None:
        return False
    if (node.get("properties", {}).get("textFormatting") or {}).get(name):
        return True
    tags, label = INLINE_FORMATS[name], node["label"]
    rest = re.sub(rf"<({tags})>.*?</\1>", "", label, flags=re.IGNORECASE | re.DOTALL)
    return rest != label and not plain_text(rest)


def sql_name(text: str) -> str:
    """Lower-case name with underscores, so that queries need no quotes in most cases."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"(?<=[a-zäöüß0-9])(?=[A-ZÄÖÜ])", "_", text)
    text = re.sub(r"[\W_]+", "_", text).strip("_").lower()
    return text.encode("utf-8")[:MAX_NAME_BYTES].decode("utf-8", errors="ignore").rstrip("_")


def comparable(text: str) -> str:
    return sql_name(text).replace("_", "")


def uml_attribute(line: str) -> dict | None:
    """Parse `+ name: Type [0..*] = value {id}`; an operation or a line without a name is None."""
    if re.search(r"\w\(|\(\s*\)", re.sub(r":.*", "", line)):
        return None
    markers = " ".join(re.findall(r"\{[^}]*\}|<<[^>]*>>|«[^»]*»", line)).lower()
    text = re.sub(r"\{[^}]*\}|<<[^>]*>>|«[^»]*»", "", line)
    text = re.sub(r"^\s*[+\-#~]?\s*/?\s*", "", text.split("=")[0])
    many = False
    for bounds in re.findall(r"\[([^\]]*)\]", text):
        upper = bounds.split("..")[-1].strip()
        many = many or upper != "1"
    name, _, stated = re.sub(r"\[[^\]]*\]", "", text).partition(":")
    if not sql_name(name):
        return None
    stated = stated.strip()
    known = TYPE_NAMES.get(re.sub(r"\(.*\)", "", stated).strip().lower())
    kind = known or "varchar"
    return {"label": name.strip(), "key": bool(re.search(r"\b(id|pk|key)\b", markers)),
            "foreign": bool(re.search(r"\bfk\b", markers)), "many": many, "type": kind, "details": type_details(kind, stated if known else ""), "typed": bool(known),
            "unknownType": stated if stated and not known else None}


def cardinality(text: str) -> dict | None:
    """Bounds of one connection end; lower is None where the notation states no minimum."""
    text = re.sub(r"\s", "", text).lower()
    letters = {"1": (1, 1), "c": (0, 1), "m": (1, "n"), "mc": (0, "n"), "cm": (0, "n"), "n": (None, "n"), "*": (0, "n")}
    if text in letters:
        lower, upper = letters[text]
        return {"lower": lower, "upper": upper, "notation": "chen" if text == "n" else "letters"}
    if text.isdigit() and int(text) > 1:
        return {"lower": int(text), "upper": int(text), "notation": "range"}
    match = re.fullmatch(r"(\d+)\.\.(\d+|n|m|\*)", text) or re.fullmatch(r"\(?(\d+),(\d+|n|m|\*)\)?", text)
    if not match:
        return None
    lower, upper = int(match[1]), int(match[2]) if match[2].isdigit() else "n"
    if upper == 0 or (upper != "n" and lower > upper):
        return None
    return {"lower": lower, "upper": upper, "notation": "range" if ".." in text else "participation"}


def opposite_bounds(first: str, second: str) -> tuple[dict, dict] | None:
    """How many partners of each side belong to one element of the other side."""
    ends = cardinality(first), cardinality(second)
    if None in ends:
        return None
    notations = {end["notation"] for end in ends}
    if "participation" in notations:
        # (min,max) counts the relationships of the element it is written next to.
        return (ends[1], ends[0]) if len(notations) == 1 else None
    if "chen" in notations:
        # 1:N and M:N name maxima only, so no minimum may be read into them.
        ends = tuple({**end, "lower": None} if end["notation"] == "letters" else end for end in ends)
    return ends
