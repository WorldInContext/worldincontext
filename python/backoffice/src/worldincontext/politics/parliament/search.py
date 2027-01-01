"""The laws, and the texts that could become one."""

from django_parliament.models import Text

from worldincontext.search.collect import Found

LAW = "law"
_ENACTED, _OTHERS = 350, 200


def collect(reference):
    texts = Text.objects.filter(same_as=None, source__is_published=True).order_by()
    for chamber, chamber_name, code, title, number, status, opened in texts.values_list(
        "chamber__code", "chamber__name", "code", "title", "law_number", "status", "opened_on"
    ).iterator():
        about = [number, chamber_name, str(opened.year) if opened else ""]
        yield Found(
            kind=LAW,
            key=f"{chamber}/{code}",
            nature=status,
            name=title,
            other_names=(number,),
            detail=" · ".join(filter(None, about)),
            weight=_ENACTED if status == Text.Status.ENACTED else _OTHERS,
        )
