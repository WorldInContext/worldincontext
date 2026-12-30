"""What each choice received in one place, as it is kept in the database."""


def as_json(votes):
    """The votes by code of choice, from the most to the least voted for.

    Two choices with as many votes stay in the order of their codes, so that the same result is
    always written in the same way.
    """
    ranked = sorted(votes.items(), key=lambda item: (-item[1], item[0]))
    return [{"choice": choice, "votes": number} for choice, number in ranked]


def problem(votes, known):
    """Why ``votes`` cannot be recorded, or None. ``known`` has the codes of the choices."""
    if not isinstance(votes, list):
        return "The votes must be a list."
    codes, former = set(), None
    for item in votes:
        if not isinstance(item, dict) or item.keys() != {"choice", "votes"}:
            return f"Each item must have a choice and its votes: {item!r}"
        choice, number = item["choice"], item["votes"]
        if choice not in known:
            return f"Unknown choice: {choice}"
        if choice in codes:
            return f"This choice is given twice: {choice}"
        if type(number) is not int or number < 0:
            return f"Not a number of votes: {number!r}"
        if former is not None and number > former:
            return "The most voted for must come first."
        codes.add(choice)
        former = number
    return None
