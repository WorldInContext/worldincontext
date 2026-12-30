"""Add up what is known of each country, at the end of every batch of imports."""

from dataclasses import asdict, replace

from data_bridge import Fact, Rejection, compare
from django_data_bridge import Pipeline
from django_data_bridge.models import PipelineState
from django_data_bridge.pipelines import get_pipelines
from django_data_bridge.schedule import interval

from worldincontext.borders.setup import REFERENCE
from worldincontext.progress.collect import EntryInfo, SourceInfo, TopicInfo, World, collect
from worldincontext.progress.models import Entry, Topic, TopicSource

_BATCH = 1000
_VALUES = ["first_day", "last_day", "items", "updated_at"]


class ProgressSink:
    """Writes the topics and the sources first: the entries refer to them."""

    def apply(self, changes, targets):
        gone = {kind: [] for kind in ("topic", "source", "entry")}
        for key in changes.withdrawn:
            kind, _, name = key.partition("/")
            gone[kind].append(int(targets[key]) if kind == "entry" else name)
        for start in range(0, len(gone["entry"]), _BATCH):
            Entry.objects.filter(pk__in=gone["entry"][start : start + _BATCH]).delete()

        changed = {**changes.created, **changes.updated}
        for fact in changed.values():
            if isinstance(fact, TopicInfo):
                values = asdict(fact)
                code = values.pop("code")
                chosen = {name: values.pop(name) for name in ("is_expected", "recent_days")}
                values["is_computed"] = True
                # An administrator can change the choices, or have announced this topic.
                Topic.objects.update_or_create(
                    code=code, defaults=values, create_defaults=values | chosen
                )
            elif isinstance(fact, SourceInfo):
                values = asdict(fact)
                TopicSource.objects.update_or_create(code=values.pop("code"), defaults=values)

        topics = dict(Topic.objects.values_list("code", "pk"))
        sources = dict(TopicSource.objects.values_list("code", "pk"))
        written, rows = {}, {}
        for key, fact in changed.items():
            if not isinstance(fact, EntryInfo):
                written[key] = key
                continue
            values = asdict(fact)
            rows[key] = Entry(
                pk=int(targets[key]) if key in changes.updated else None,
                topic_id=topics[values.pop("topic")],
                source_id=sources[values.pop("source")],
                **values,
            )
        Entry.objects.bulk_create(
            [row for row in rows.values() if not row.pk],
            batch_size=_BATCH,
            # The demonstration has some that no run recorded.
            update_conflicts=True,
            unique_fields=["topic", "source", "territory_key", "level"],
            update_fields=_VALUES,
        )
        Entry.objects.bulk_update(
            [rows[key] for key in changes.updated if key in rows],
            _VALUES,
            batch_size=_BATCH,
        )
        written |= {key: str(row.pk) for key, row in rows.items()}
        Topic.objects.filter(code__in=gone["topic"], is_computed=True).delete()
        TopicSource.objects.filter(code__in=gone["source"]).delete()
        return written, {}


class Progress(Pipeline):
    code = "progress"
    name = "Avancement par pays (calculé)"
    follows_everything = True
    # A map or a source that is withdrawn takes its entries with it.
    max_withdrawn_share = 1
    # The issues only say what no topic shows: they are not mistakes.
    max_set_aside_share = 1
    #: The map whose countries of today are followed.
    perspective = REFERENCE

    def facts(self, records, dataset):
        sources, used = {}, set()
        for info in collect(World(self.perspective)):
            if isinstance(info, TopicInfo):
                yield Fact(f"topic/{info.code}", info)
            elif isinstance(info, SourceInfo):
                sources[info.code] = info
            else:
                used.add(info.source)
                key = f"{info.topic}/{info.source}/{info.territory_key}/{info.level}"
                yield Fact(f"entry/{key}", info)
        pipelines = get_pipelines()
        states = {state.code: state for state in PipelineState.objects.all()}
        for code in sorted(used):
            days = None
            if code in pipelines and code in states:
                every = interval(states[code], pipelines[code])
                days = every.days if every else None
            yield Fact(f"source/{code}", replace(sources[code], refresh_days=days))
        for code, pipeline in pipelines.items():
            state = states.get(code)
            if pipeline.provider and state and state.published_at and code not in used:
                yield Rejection(
                    f"pipeline/{code}",
                    "No topic shows this source: it only helps another one, or the topics.py "
                    "of its package is to be completed.",
                )

    def get_sink(self):
        return ProgressSink()


def record_progress(perspective):
    """Write the progress of another map here and now, for the demonstration."""
    pipeline = Progress()
    pipeline.perspective = perspective
    pipeline.get_sink().apply(compare({}, pipeline.facts((), None)), {})
