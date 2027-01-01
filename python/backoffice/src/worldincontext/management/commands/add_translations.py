from django.core.management.base import BaseCommand
from django.db import transaction

from worldincontext.wording import get_translations
from worldincontext.wording.models import Translation


class Command(BaseCommand):
    help = (
        "Bring the translations of the names that come with the product up to date. Those that an "
        "administrator wrote are left as they are."
    )

    @transaction.atomic
    def handle(self, **options):
        wanted = {
            (language, text): translation
            for language, translations in get_translations().items()
            for text, translation in translations.items()
        }
        changed, gone = [], []
        for row in Translation.objects.all():
            translation = wanted.pop((row.language, row.text), None)
            if row.is_custom:
                continue
            if translation is None:
                gone.append(row.pk)
            elif translation != row.translation:
                row.translation = translation
                changed.append(row)
        Translation.objects.filter(pk__in=gone).delete()
        Translation.objects.bulk_update(changed, ["translation"])
        Translation.objects.bulk_create(
            Translation(language=language, text=text, translation=translation)
            for (language, text), translation in wanted.items()
        )
        self.stdout.write(
            f"{len(wanted)} translations added, {len(changed)} changed, {len(gone)} removed."
        )
