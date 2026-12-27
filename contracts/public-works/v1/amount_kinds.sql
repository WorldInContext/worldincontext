-- Public works SQL contract, version 1: what each kind of amount means, in order of display.
SELECT kind.code, kind.name, kind.description, kind.is_cost, kind.position
FROM django_public_works_amountkind AS kind
