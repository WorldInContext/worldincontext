from django.core.management.base import BaseCommand, CommandError

from django_data_bridge.engine import create_run, execute, start
from django_data_bridge.models import Run
from django_data_bridge.pipelines import get_pipelines


class Command(BaseCommand):
    help = "Run pipelines here and now, or hand them to the task worker with --enqueue."

    def add_arguments(self, parser):
        parser.add_argument("codes", nargs="*", help="Pipelines to run; none lists them.")
        parser.add_argument("--enqueue", action="store_true", help="Let the task worker do it.")
        parser.add_argument(
            "--allow-withdrawals",
            action="store_true",
            help="Accept that the source lost more facts than usual.",
        )

    def handle(self, codes, enqueue, allow_withdrawals, **options):
        pipelines = get_pipelines()
        if not codes:
            for pipeline in pipelines.values():
                self.stdout.write(f"{pipeline.code}: {pipeline.name}")
            return
        if unknown := [code for code in codes if code not in pipelines]:
            raise CommandError(f"Unknown pipelines: {', '.join(unknown)}")
        if enqueue:
            for code in codes:
                run = start(code, allow_withdrawals=allow_withdrawals)
                self.stdout.write(f"{code}: run {run.pk} queued")
            return
        # What follows several pipelines only runs once, after the last of them.
        waiting = list(dict.fromkeys(codes))
        while waiting:
            code = waiting.pop(0)
            self._run(code, allow_withdrawals and code in codes)
            for follower in pipelines[code].followed_by:
                if follower in waiting:
                    waiting.remove(follower)
                waiting.append(follower)

    def _run(self, code, allow_withdrawals):
        self.stdout.write(f"{code}: running")
        run = execute(create_run(code, allow_withdrawals=allow_withdrawals))
        if run.status != Run.Status.SUCCEEDED:
            raise CommandError(f"{code}: {run.error}")
        self.stdout.write(
            f"{code}: {run.created} created, {run.updated} updated, {run.withdrawn} withdrawn, "
            f"{run.unchanged} unchanged, {run.set_aside} set aside"
        )
