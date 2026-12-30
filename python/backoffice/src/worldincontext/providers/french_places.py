"""The codes that the French Ministry of the Interior gives to places in its results."""

from worldincontext.society.population.records import ISO

DEPARTMENT, COMMUNE = "insee-departement", "insee-commune"
#: Overseas departments: code of the ministry, code of Insee.
_OVERSEAS = {"ZA": "971", "ZB": "972", "ZC": "973", "ZD": "974", "ZM": "976"}
#: What is overseas but is not a department, with its ISO code.
_COLLECTIVITIES = {
    "ZN": ("988", "NCL"),
    "ZP": ("987", "PYF"),
    "ZS": ("975", "SPM"),
    "ZW": ("986", "WLF"),
}
#: The voters who live in other countries. They only count for the whole of France.
ABROAD = "ZZ"
_BY_INSEE = {insee: iso for insee, iso in _COLLECTIVITIES.values()}


def department(code):
    """The department, as Insee writes it: 1 is 01, and ZA is 971."""
    code = str(code).strip().upper()
    if code in _COLLECTIVITIES:
        return _COLLECTIVITIES[code][0]
    return _OVERSEAS.get(code, code.zfill(2))


def is_department(code):
    """Whether its municipalities have their own results and outlines."""
    return code != ABROAD and code not in _BY_INSEE


def place_of(code):
    """Code and scheme of the territory that ``department`` designates. None abroad."""
    if code == ABROAD:
        return None
    return (_BY_INSEE[code], ISO) if code in _BY_INSEE else (code, DEPARTMENT)


def commune(code, number):
    """The municipality ``number`` of a department: 4 in 01 is 01004, 424 in 974 is 97424."""
    return f"{code[:2]}{str(number).strip().zfill(3)}"
