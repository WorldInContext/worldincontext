from datetime import date

import pytest
from django_temporal_core import PartialDate, TemporalRange
from town.data import load, load_town, load_vocabulary, term

from django_mandates.loading import TermFact
from django_mandates.models import Office, Person, Term

pytestmark = pytest.mark.django_db

START, END = date(2014, 4, 1), date(2020, 5, 25)
R7, R8 = (("register", "R7"),), (("register", "R8"),)


def names(day):
    terms = Term.objects.as_of(day).filter(office__role__key="mayor")
    return sorted((t.source.code, t.person.name) for t in terms.select_related("person", "source"))


def people():
    """Those who are not another name of someone else."""
    return sorted(Person.objects.filter(same_as=None).values_list("name", flat=True))


def test_two_sources_name_one_person():
    load_town()
    assert names(date(2018, 1, 1)) == [("gazette", "Ada Stone"), ("town-hall", "Ada Stone")]
    assert names(date(2010, 1, 1)) == [("gazette", "Dora Reed")]
    # Her two offices make two people: nothing but the name links a mayor to a councillor.
    assert people() == ["Ada Stone", "Ada Stone", "Ben Hill", "Cleo Marsh", "Dora Reed"]


@pytest.fixture
def vocabulary():
    load_vocabulary()


@pytest.mark.usefixtures("vocabulary")
class TestPeople:
    def test_a_code_wins_over_the_name(self):
        load("town-hall", created={"a": term("Ada Stone", START, END, codes=R7)})
        load("gazette", created={"b": term("A. Reed", END, codes=R7)})
        assert people() == ["Ada Stone"]
        assert Person.objects.with_code("register", "R7").get().terms.count() == 2

    def test_another_code_means_someone_else(self):
        load("town-hall", created={"a": term("Ada Stone", START, codes=R7)})
        load("gazette", created={"b": term("Ada Stone", START, codes=R8)})
        assert people() == ["Ada Stone", "Ada Stone"]

    def test_the_same_name_at_another_time_or_place_proves_nothing(self):
        load("town-hall", created={"a": term("Ada Stone", START, END)})
        elsewhere = term("Ada Stone", START, END, subject_key="shelbyville")
        load("gazette", created={"later": term("Ada Stone", END), "elsewhere": elsewhere})
        assert len(people()) == 3

    def test_a_middle_name_may_be_missing(self):
        load("town-hall", created={"a": term("Ada Mary Stone", START)})
        load("gazette", created={"b": term("Ada Stone", START), "c": term("Stone", START)})
        assert people() == ["Ada Mary Stone", "Stone"]

    def test_two_rows_become_one_when_a_code_links_them(self):
        load("town-hall", created={"mayor": term("Ada Stone", START, END)})
        council = {"role": "councillor", "is_shared": True}
        load("town-hall", created={"council": term("Ada Stone", START, **council)})
        assert len(people()) == 2
        coded = {
            "mayor": term("Ada Stone", START, END, codes=R7),
            "council": term("Ada Stone", START, codes=R7, **council),
        }
        _, failures = load("gazette", created=coded)
        assert not failures
        assert people() == ["Ada Stone"]
        # The other row still leads to the same person, and a second import adds nobody.
        load("gazette", created={"again": term("Ada Stone", END, codes=R7)})
        assert people() == ["Ada Stone"]

    def test_codes_of_two_people_are_refused(self):
        load("town-hall", created={"a": term("Ada Stone", START, codes=R7)})
        load("town-hall", created={"b": term("Ben Hill", START, codes=R8)})
        _, failures = load("gazette", created={"c": term("Ada Stone", START, codes=R7 + R8)})
        assert "2 different people" in failures["c"]


@pytest.mark.usefixtures("vocabulary")
class TestRevisions:
    def test_a_term_ends_and_its_person_stays(self):
        targets, failures = load("town-hall", created={"a": term("Ada Stone", START)})
        assert not failures
        first = Term.objects.get(pk=targets["a"])
        targets, _ = load("town-hall", targets, updated={"a": term("Ada Stone", START, END)})
        last = Term.objects.current().get()
        assert (last.record_id, last.person_id) == (first.record_id, first.person_id)
        assert last.valid == TemporalRange(START, END)
        load("town-hall", targets, withdrawn=["a"])
        assert not Term.objects.current().exists()

    def test_a_term_that_cannot_be_recorded_does_not_stop_the_others(self):
        wrong = {
            "role": term("Ada Stone", START, role="king"),
            "scheme": term("Ada Stone", START, codes=(("passport", "1"),)),
            "name": term(" - ", START),
            "twice": term("Ada Stone", END),
        }
        targets, failures = load("town-hall", created={"good": term("Ada Stone", START), **wrong})
        assert targets.keys() == {"good"}
        assert failures.keys() == wrong.keys()
        # A revision that fails leaves the former term.
        targets, failures = load("town-hall", targets, updated={"good": wrong["scheme"]})
        assert failures.keys() == targets.keys() == {"good"}
        assert names(END) == [("town-hall", "Ada Stone")]

    def test_a_correction_made_by_hand_is_kept(self):
        targets, _ = load("town-hall", created={"a": term("Ada Stone", START)})
        Term.objects.get().correct(valid=TemporalRange(START, END))
        _, failures = load("town-hall", targets, updated={"a": term("Ada Stone", date(2015, 1, 1))})
        assert "by hand" in failures["a"]
        assert Term.objects.current().get().valid.end == PartialDate.day(END)

    def test_a_recorded_term_can_be_said_again(self):
        fact = term("Ada Stone", START, codes=R7, title="Mayor", constituency="North")
        load("town-hall", created={"a": fact})
        recorded = Term.objects.get()
        again = TermFact.from_term(recorded, schemes=["register"])
        assert again == term(
            "Ada Stone", START, codes=R7, title="Mayor", constituency="North", evidence=""
        )
        ended = TermFact.from_term(recorded, valid=TemporalRange(START, END))
        assert (ended.codes, ended.valid.end) == ((), PartialDate.day(END))


def test_offices_are_created_once():
    load_town()
    offices = Office.objects.values_list("role__key", "name", "is_shared")
    assert sorted(offices) == [
        ("councillor", "Council of Springfield", True),
        ("mayor", "Mayor of Springfield", False),
    ]
