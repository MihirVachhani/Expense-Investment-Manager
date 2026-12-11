"""Lossless boundary between decimal amount strings and SQLite INTEGERs."""

import re

MIN_MINOR = -(2**63)
MAX_MINOR = 2**63 - 1
_AMOUNT = re.compile(r"(-?)(0|[1-9][0-9]*)(?:\.([0-9]+))?", re.ASCII)


def _check_scale(scale: int) -> None:
    if type(scale) is not int or not 0 <= scale <= 9:
        raise ValueError("Scale must be an integer from 0 to 9.")


def parse_minor(text: str, scale: int) -> int:
    """Parse plain decimal text at the specified scale, without rounding."""
    _check_scale(scale)
    # Even the largest valid signed 64-bit amount with a decimal point fits.
    if not isinstance(text, str) or len(text) > 21 or not (match := _AMOUNT.fullmatch(text)):
        raise ValueError("Expected a plain decimal amount string.")
    sign, whole, fraction = match.groups(default="")
    if len(fraction) > scale:
        raise ValueError("Amount exceeds the permitted fractional precision.")
    magnitude = int(whole + fraction.ljust(scale, "0"))
    value = -magnitude if sign else magnitude
    if not MIN_MINOR <= value <= MAX_MINOR:
        raise ValueError("Amount exceeds the signed 64-bit storage range.")
    return value


def format_minor(value: int, scale: int) -> str:
    """Return fixed-scale decimal text suitable for a JSON string or display."""
    _check_scale(scale)
    if type(value) is not int or not MIN_MINOR <= value <= MAX_MINOR:
        raise ValueError("Expected a signed 64-bit integer amount.")
    whole, fraction = divmod(abs(value), 10**scale)
    suffix = f".{fraction:0{scale}d}" if scale else ""
    return f"{'-' if value < 0 else ''}{whole}{suffix}"
