"""Where the classes of a colour scale start, computed from the figures to colour."""

from decimal import Context, Decimal

QUANTILES = "quantiles"
EQUAL = "equal"
GROWING = "growing"

#: Two digits are easy to read in a legend, and close enough to the figures.
_FEWEST_DIGITS = 2
_MOST_DIGITS = 12


def compute_limits(values, method, classes):
    """The first value of each class after the lowest one, in increasing order and rounded.

    There can be fewer classes than asked, when the figures are too alike.
    """
    values = sorted(values)
    if method == GROWING:
        values = [value for value in values if value > 0]
    if not values:
        return []
    low, high = values[0], values[-1]
    steps = range(1, classes)
    if method == QUANTILES:
        exact = [values[len(values) * step // classes] for step in steps]
    elif method == EQUAL:
        exact = [low + (high - low) * step / classes for step in steps]
    elif method == GROWING:
        exact = [low * (high / low) ** (Decimal(step) / classes) for step in steps]
    else:
        raise ValueError(f"Unknown method: {method}")
    # Nothing would be in a class under the lowest figure.
    exact = sorted({value for value in exact if value > low})
    for digits in range(_FEWEST_DIGITS, _MOST_DIGITS + 1):
        rounded = [Context(prec=digits).create_decimal(value) for value in exact]
        if len(set(rounded)) == len(exact) and all(value > low for value in rounded):
            return rounded
    return exact


def write_limits(limits):
    """Plain numbers separated by spaces: ``1000 2500000``."""
    return " ".join(_plain(value) for value in limits)


def read_limits(text):
    """The opposite of ``write_limits``. Raises ``ArithmeticError`` or ``ValueError``."""
    limits = [Decimal(part) for part in text.split()]
    if not all(limit.is_finite() for limit in limits):
        raise ValueError("Not a number")
    if any(after <= before for before, after in zip(limits, limits[1:], strict=False)):
        raise ValueError("Not in increasing order")
    return limits


def _plain(value):
    text = f"{value:f}"  # Never 1E+6.
    return text.rstrip("0").rstrip(".") if "." in text else text
