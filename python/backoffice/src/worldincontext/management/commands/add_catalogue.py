from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django_geography_core.models import CodeScheme
from django_providerkit.sources import ApiSource

from worldincontext.configured.catalogue import get_descriptions
from worldincontext.configured.models import FigureSource
from worldincontext.geography.borders.setup import CODE_SCHEMES


class Command(BaseCommand):
    help = (
        "Add the sources without code that come with the product, ready to be imported. Those "
        "already there are left as they are, unless they are named."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--replace", nargs="+", default=[], metavar="CODE",
            help="Sources to describe again, for instance when their address has changed.",
        )  # fmt: skip

    def handle(self, replace, **options):
        descriptions = get_descriptions()
        if unknown := sorted(set(replace) - set(descriptions)):
            raise CommandError(f"Not in the catalogue: {', '.join(unknown)}.")
        known = set(ApiSource.objects.values_list("code", flat=True)) - set(replace)
        missing = [data for code, data in descriptions.items() if code not in known]
        for data in missing:
            # The borders may not be imported yet.
            scheme = data["figures"]["code_scheme"]
            CodeScheme.objects.get_or_create(key=scheme, defaults={"name": CODE_SCHEMES[scheme]})
            try:
                FigureSource.load(data, activate=True)
            except ValidationError as error:
                raise CommandError(f"{data['name']}: {'; '.join(error.messages)}") from None
        self.stdout.write(f"{len(missing)} sources added, {len(descriptions) - len(missing)} kept.")
