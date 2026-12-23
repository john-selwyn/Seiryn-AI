"""Checks an arithmetic request and works out the answer Calculator should show."""
import re
from decimal import Decimal, InvalidOperation

NUMBER = r"\d{1,9}(?:\.\d{1,6})?"


def parse(text):
    """Return (expression, expected result). Raise ValueError if not allowed."""
    if not isinstance(text, str):
        raise ValueError("'text' must be a sum such as 25*4")
    expression = text.replace(" ", "").removesuffix("=")
    if not re.fullmatch(rf"{NUMBER}(?:[+\-*/]{NUMBER}){{1,5}}", expression):
        raise ValueError("'text' must be a sum using digits and + - * /, such as 25*4")
    # Standard mode works left to right, so mixing would give surprising answers.
    if re.search(r"[+\-]", expression) and re.search(r"[*/]", expression):
        raise ValueError("'text' must not mix + - with * /; do one step at a time")
    parts = re.split(r"([+\-*/])", expression)
    total = Decimal(parts[0])
    for operator, number in zip(parts[1::2], parts[2::2]):
        value = Decimal(number)
        if operator == "/" and value == 0:
            raise ValueError("'text' divides by zero")
        total = {"+": lambda: total + value, "-": lambda: total - value,
                 "*": lambda: total * value, "/": lambda: total / value}[operator]()
    return expression, total


def matches(shown, expected):
    """Compare the copied display with the answer. None if it is not a number."""
    try:
        value = Decimal((shown or "").strip().replace(",", ""))
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    return abs(value - expected) <= max(abs(expected), Decimal(1)) * Decimal("1e-9")
