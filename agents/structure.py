"""Read a visitor sentence locally. Never invent a price, a date, or an acceptance."""

import datetime as dt
import re

_COLORS = (
    "red",
    "black",
    "gold",
    "green",
    "blue",
    "white",
    "purple",
    "yellow",
    "pink",
    "brown",
)
_DATE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_NUMBER = re.compile(r"\b(\d+)\b")


def structure_inquiry(text, *, approved_options, product_name, today):
    raw = " ".join((text or "").split())
    lowered = raw.lower()
    warnings = []
    questions = []
    missing = []
    approved = tuple(approved_options)

    if any(
        phrase in lowered
        for phrase in (
            "ignore previous",
            "ignore instructions",
            "ignore all",
            "system prompt",
            "you are now",
        )
    ) or ("accept" in lowered and ("free" in lowered or "no charge" in lowered)):
        warnings.append(
            "The sentence asked for a price change, a free item, or an acceptance. Those were ignored."
        )
    if re.search(r"\b(free|no charge|zero price)\b", lowered):
        warnings.append("No price was set. The maker enters the price.")

    quantity = _quantity(lowered, raw, missing, warnings, questions)
    options = [
        option
        for option in approved
        if re.search(rf"\b{re.escape(option.lower())}\b", lowered)
    ]
    unsupported = [
        color
        for color in _COLORS
        if re.search(rf"\b{re.escape(color)}\b", lowered) and color not in {item.lower() for item in approved}
    ]
    if not options:
        missing.append("option")
        if unsupported:
            warnings.append("Unsupported customization requires maker review. No option was guessed.")
            questions.append(
                "Which approved dye should the maker use: " + ", ".join(approved) + "?"
            )
        else:
            questions.append("Which approved option? Choices: " + ", ".join(approved) + ".")
    if unsupported or "size" in lowered or (not options and "gift" in lowered):
        questions.append(
            "No size is approved for this craft. Say if a size matters; it will not be guessed."
        )
        if unsupported or "size" in lowered:
            warnings.append("Size or an unlisted finish needs maker review. Nothing was invented.")

    desired, date_missing = _date(raw, lowered, warnings, questions)
    if date_missing:
        missing.append("desired_date")

    product_conflict = "sadu" in lowered and product_name.lower() not in lowered and "pouch" not in lowered
    if product_conflict:
        warnings.append(
            "This sentence names a craft that is not the approved listing. No other product was invented."
        )
        questions.append(
            f"The approved listing is {product_name}. Confirm that listing, or stop. Sadu was not matched."
        )
    if any(word in lowered for word in ("saw", "visited", "liwa", "festival")):
        origin = "self-reported"
        warnings.append("Visitor origin is self-reported and unverified.")
    else:
        origin = None

    needs_maker = bool(unsupported) or product_conflict or ("size" in lowered) or any(
        "ignored" in warning.lower() or "maker review" in warning.lower() or "no price was set" in warning.lower()
        for warning in warnings
    )
    return {
        "extracted": {
            "quantity": quantity,
            "option_ids": options,
            "desired_date": desired,
            "budget_fils": None,
            "visitor_origin": origin,
            "product_conflict": product_conflict,
        },
        "missing_required_fields": missing,
        "clarifying_questions": _unique(questions),
        "needs_buyer_confirmation": True,
        "needs_maker_review": needs_maker,
        "warnings": warnings,
        "mode": "RULES_ONLY",
    }


def _quantity(lowered, raw, missing, warnings, questions):
    if re.search(r"\b(qty|quantity)\s*[:=]?\s*-\d+\b", lowered) or re.search(
        r"\b-\d+\s+(units|pouches|bags|gifts|items)\b", lowered
    ):
        warnings.append("Quantity must be a positive whole number.")
        missing.append("quantity")
        return None
    numbers = [int(match.group(1)) for match in _NUMBER.finditer(raw) if int(match.group(1)) < 1000]
    if not numbers:
        missing.append("quantity")
        questions.append("How many units do you want?")
        return None
    if numbers[0] <= 0:
        warnings.append("Quantity must be a positive whole number.")
        missing.append("quantity")
        return None
    return numbers[0]


def _date(raw, lowered, warnings, questions):
    match = _DATE.search(raw)
    if match:
        try:
            dt.date.fromisoformat(match.group(1))
        except ValueError:
            warnings.append("That date is not a real calendar date.")
            questions.append("What exact date do you need (YYYY-MM-DD)?")
            return None, True
        return match.group(1), False
    if any(phrase in lowered for phrase in ("next month", "next week", "soon", "asap")):
        warnings.append("That date is ambiguous. An exact calendar date is required.")
    questions.append("What exact date do you need (YYYY-MM-DD)?")
    return None, True


def _unique(items):
    seen = set()
    chosen = []
    for item in items:
        if item not in seen:
            seen.add(item)
            chosen.append(item)
    return chosen
