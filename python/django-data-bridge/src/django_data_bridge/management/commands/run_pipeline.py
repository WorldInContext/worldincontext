from django.core.management.base import BaseCommand, CommandError

from django_data_bridge.engine import create_batch, enabled_codes, execute, next_run, start
from django_data_bridge.models import Batch, Run
from django_data_bridge.pipelines import get_pipelines, in_order


class Command(BaseCommand):
    help = "Run pipelines here and now, or hand them to the task worker with --enqueue."

    def add_arguments(self, parser):
        parser.add_argument("codes", nargs="*", help="Pipelines to run; none lists them.")
        parser.add_argument(
            "--all",
            action="store_true",
            dest="everything",
            help="Load everything, in the right order, and keep it up to date from then on.",
        )
        parser.add_argument("--enqueue", action="store_true", help="Let the task worker do it.")
        parser.add_argument(
            "--allow-withdrawals",
            action="store_true",
            help="Accept that the source lost more facts than usual.",
        )

    def handle(self, codes, everything, enqueue, allow_withdrawals, **options):
        pipelines = get_pipelines()
        if everything:
            codes = enabled_codes()
        if not codes:
            for pipeline in pipelines.values():
                self.stdout.write(f"{pipeline.code}: {pipeline.name}")
            return
        if unknown := [code for code in codes if code not in pipelines]:
            raise CommandError(f"Unknown pipelines: {', '.join(unknown)}")
        options = {
            "allow_withdrawals": allow_withdrawals,
            "reason": Batch.Reason.EVERYTHING if everything else Batch.Reason.SELECTION,
        }
        if enqueue:
            start(*codes, **options)
            self.stdout.write(f"Requested: {', '.join(in_order(codes))}")
            return
        batch = create_batch(codes, **options)
        errors = []
        # A failure does not stop the others: they have their last valid data.
        while run := next_run(batch):
            self.stdout.write(f"{run.pipeline.code}: running")
            execute(run)
            if run.status != Run.Status.SUCCEEDED:
                errors.append(f"{run.pipeline.code}: {run.error}")
                self.stderr.write(errors[-1])
                continue
            self.stdout.write(
                f"{run.pipeline.code}: {run.created} created, {run.updated} updated, "
                f"{run.withdrawn} withdrawn, {run.unchanged} unchanged, {run.set_aside} set aside"
            )
            if run.source_error:
                self.stdout.write(
                    f"{run.pipeline.code}: from the copy of {run.snapshot.day}, because the source "
                    f"could not be reached. {run.source_error}"
                )
        for run in batch.runs.filter(status=Run.Status.SKIPPED).order_by("pk"):
            text = f"{run.pipeline.code}: skipped. {run.step}"
            self.stdout.write(text)
            if run.is_requested:
                errors.append(text)
        if errors:
            raise CommandError("\n".join(errors))
