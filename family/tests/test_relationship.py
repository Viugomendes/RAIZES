"""The name of what one person of the family is to another.

`describe(graph, start, end, ...)` says what `end` is to `start`. The small
families are built as in test_kinship: letters or short names stand for people.
"""
import time

from django.conf import settings
from django.test import SimpleTestCase
from django.utils import translation

from family.graph import load_family_graph
from family.kinship import CHILD, PARENT, PARTNER, FamilyGraph, Step
from family.models import Person, Union
from family.relationship import describe

from .base import DemoFamilyTestCase
from .test_kinship import THREE_GENERATIONS, family, raised_by_grandparents, union

MARRIED = ("marriage", False)
DIVORCED = ("marriage", True)

# One line of descent: a0 is the oldest; b1 is a sister of a1, and so on down.
TWO_BRANCHES = (
    union("a0", "a1 b1"),
    *(union(f"{side}{n}", f"{side}{n + 1}") for side in "ab" for n in range(1, 7)),
)


def names(graph, start, end, sexes=None, unions=None, default_sex="f"):
    """The phrase in Brazilian Portuguese and in Spanish."""
    sexes = {person: default_sex for person in graph.people} | (sexes or {})
    unions = {record.id: MARRIED for record in graph.unions} | (unions or {})
    found = []
    for language in ("pt-br", "es"):
        with translation.override(language):
            relationship = describe(graph, start, end, sexes, unions)
            found.append(relationship and relationship.phrase)
    return tuple(found)


class PathTests(SimpleTestCase):
    def test_same_person_has_an_empty_path(self):
        self.assertEqual(family(union("a b", "c")).path("c", "c"), [])

    def test_people_who_are_not_linked_have_no_path(self):
        self.assertIsNone(family(union("a b", "c"), extra="stranger").path("c", "stranger"))

    def test_goes_up_to_the_shared_ancestor_and_down(self):
        self.assertEqual(
            family(*THREE_GENERATIONS).path("me", "cousin"),
            [Step("mother", PARENT), Step("gf2", PARENT), Step("aunt", CHILD), Step("cousin", CHILD)],
        )

    def test_each_step_says_how_the_person_is_linked_to_the_one_before(self):
        self.assertEqual(
            family(*THREE_GENERATIONS).path("partner", "father"),
            [Step("me", PARTNER), Step("father", PARENT)],
        )

    def test_blood_path_wins_over_a_shorter_one_by_marriage(self):
        # I married my cousin: one step as partners, four by blood.
        graph = family(
            union("gf gm", "father aunt"),
            union("father mother", "me"),
            union("aunt", "cousin"),
            union("me cousin", "child"),
        )

        self.assertEqual([step.link for step in graph.path("me", "cousin")],
                         [PARENT, PARENT, CHILD, CHILD])

    def test_foster_link_is_used_only_when_there_is_no_blood_path(self):
        graph = family(
            union("mother father", "me"),
            union("mother stepfather", foster="me"),
            union("gf", "stepfather mother"),
        )

        self.assertEqual(graph.path("me", "gf")[0], Step("mother", PARENT))
        self.assertEqual(graph.path("me", "stepfather"),
                         [Step("mother", PARENT), Step("gf", PARENT), Step("stepfather", CHILD)])

    def test_of_two_equal_paths_the_one_with_fewer_steps_up_wins(self):
        # "end" is a granddaughter of my brother (1 up, 3 down) and also
        # a first cousin (2 up, 2 down).
        graph = family(
            union("gf", "father aunt"),
            union("father", "me brother"),
            union("brother", "niece"),
            union("niece", "end"),
            union("aunt", "end"),
        )

        self.assertEqual([step.link for step in graph.path("me", "end")],
                         [PARENT, CHILD, CHILD, CHILD])


    def test_siblings_adopted_by_the_grandparents_are_linked_through_the_mother(self):
        graph = family(
            union("gf gm", "mother", adoptive="me brother"),
            union("mother", "me brother"),
        )

        self.assertEqual(graph.path("me", "brother"), [Step("mother", PARENT), Step("brother", CHILD)])


    def test_a_cycle_in_the_data_does_not_hang(self):
        graph = family(union("a", "b"), union("b", "c"), union("c", "a"), union("c d"))

        self.assertEqual(graph.path("a", "c"), [Step("c", PARENT)])
        for start in graph.people:
            for end in graph.people:
                with self.subTest(start=start, end=end):
                    self.assertEqual(names(graph, start, end) == (None, None), start == end)


class NamesByBloodTests(SimpleTestCase):
    def assertNames(self, end, expected_f, expected_m, start="a6", graph=None):
        graph = graph or family(*TWO_BRANCHES)
        with self.subTest(start=start, end=end):
            self.assertEqual(names(graph, start, end, default_sex="f"), expected_f)
            self.assertEqual(names(graph, start, end, default_sex="m"), expected_m)

    def test_ancestors(self):
        self.assertNames("a5", ("sua mãe", "tu madre"), ("seu pai", "tu padre"))
        self.assertNames("a4", ("sua avó", "tu abuela"), ("seu avô", "tu abuelo"))
        self.assertNames("a3", ("sua bisavó", "tu bisabuela"), ("seu bisavô", "tu bisabuelo"))
        self.assertNames("a2", ("sua trisavó", "tu tatarabuela"), ("seu trisavô", "tu tatarabuelo"))
        self.assertNames("a1", ("mãe da sua trisavó", "madre de tu tatarabuela"),
                         ("pai do seu trisavô", "padre de tu tatarabuelo"))

    def test_descendants(self):
        self.assertNames("a2", ("sua filha", "tu hija"), ("seu filho", "tu hijo"), start="a1")
        self.assertNames("a3", ("sua neta", "tu nieta"), ("seu neto", "tu nieto"), start="a1")
        self.assertNames("a4", ("sua bisneta", "tu bisnieta"), ("seu bisneto", "tu bisnieto"), start="a1")
        self.assertNames("a5", ("sua trineta", "tu tataranieta"),
                         ("seu trineto", "tu tataranieto"), start="a1")
        self.assertNames("a6", ("filha da sua trineta", "hija de tu tataranieta"),
                         ("filho do seu trineto", "hijo de tu tataranieto"), start="a1")

    def test_siblings_and_their_descendants(self):
        self.assertNames("b1", ("sua irmã", "tu hermana"), ("seu irmão", "tu hermano"), start="a1")
        self.assertNames("b2", ("sua sobrinha", "tu sobrina"), ("seu sobrinho", "tu sobrino"), start="a1")
        self.assertNames("b3", ("sua sobrinha-neta", "tu sobrina nieta"),
                         ("seu sobrinho-neto", "tu sobrino nieto"), start="a1")
        self.assertNames("b4", ("sua sobrinha-bisneta", "tu sobrina bisnieta"),
                         ("seu sobrinho-bisneto", "tu sobrino bisnieto"), start="a1")

    def test_half_siblings(self):
        graph = family(union("a b", "c"), union("a x", "d"))

        self.assertNames("d", ("sua meia-irmã", "tu media hermana"),
                         ("seu meio-irmão", "tu medio hermano"), start="c", graph=graph)

    def test_children_of_a_couple_who_married_again_are_full_siblings(self):
        graph = family(union("a b", "c"), union("b a", "d", adoptive="e"))

        self.assertEqual(graph.siblings("c").full, ["d", "e"])
        for sibling in ("d", "e"):
            self.assertNames(sibling, ("sua irmã", "tu hermana"), ("seu irmão", "tu hermano"),
                             start="c", graph=graph)

    def test_full_siblings_whatever_the_unions_of_their_parents(self):
        graph = family(union("a b", "c"), union("a b", "d"), union("d x"))
        for first in (("dating", False), ("dating", True), DIVORCED):
            with self.subTest(first=first):
                self.assertEqual(names(graph, "c", "d", unions={0: first}), ("sua irmã", "tu hermana"))
                self.assertEqual(names(graph, "x", "c", unions={0: first}), ("sua cunhada", "tu cuñada"))

    def test_aunts_and_uncles(self):
        self.assertNames("b1", ("sua tia", "tu tía"), ("seu tio", "tu tío"), start="a2")
        self.assertNames("b1", ("sua tia-avó", "tu tía abuela"), ("seu tio-avô", "tu tío abuelo"), start="a3")
        self.assertNames("b1", ("sua tia-bisavó", "tu tía bisabuela"),
                         ("seu tio-bisavô", "tu tío bisabuelo"), start="a4")

    def test_cousins(self):
        self.assertNames("b2", ("sua prima", "tu prima"), ("seu primo", "tu primo"), start="a2")
        self.assertNames("b3", ("sua prima de segundo grau", "tu prima segunda"),
                         ("seu primo de segundo grau", "tu primo segundo"), start="a3")
        self.assertNames("b4", ("sua prima de terceiro grau", "tu prima tercera"),
                         ("seu primo de terceiro grau", "tu primo tercero"), start="a4")

    def test_descendants_of_a_cousin(self):
        self.assertNames("b3", ("filha da sua prima", "hija de tu prima"),
                         ("filho do seu primo", "hijo de tu primo"), start="a2")
        self.assertNames("b4", ("neta da sua prima", "nieta de tu prima"),
                         ("neto do seu primo", "nieto de tu primo"), start="a2")

    def test_cousins_of_an_ancestor(self):
        self.assertNames("b2", ("prima da sua mãe", "prima de tu madre"),
                         ("primo do seu pai", "primo de tu padre"), start="a3")
        self.assertNames("b2", ("prima da sua avó", "prima de tu abuela"),
                         ("primo do seu avô", "primo de tu abuelo"), start="a4")
        self.assertNames("b3", ("prima de segundo grau da sua mãe", "prima segunda de tu madre"),
                         ("primo de segundo grau do seu pai", "primo segundo de tu padre"), start="a4")

    def test_two_names_are_not_enough(self):
        self.assertNames("b6", ("uma parente sua", "una familiar tuya"),
                         ("um parente seu", "un familiar tuyo"))

    def test_the_steps_tell_the_rest(self):
        with translation.override("pt-br"):
            relationship = describe(family(*TWO_BRANCHES), "a5", "b5", {}, {})

        self.assertEqual(len(relationship.steps), 10)
        self.assertEqual(relationship.steps[0], ("a4", "pai ou mãe"))
        self.assertEqual(relationship.steps[-1], ("b5", "filho ou filha"))


class NamesWithoutSexTests(SimpleTestCase):
    def test_both_words_when_the_sex_is_unknown_or_other(self):
        graph = family(*THREE_GENERATIONS)
        for sex in ("", "x", None):
            with self.subTest(sex=sex):
                self.assertEqual(names(graph, "me", "aunt", {"aunt": sex}),
                                 ("seu tio ou sua tia", "tu tío o tía"))

    def test_person_missing_from_the_sexes(self):
        with translation.override("es"):
            relationship = describe(family(*THREE_GENERATIONS), "me", "aunt", {}, {})

        self.assertEqual(relationship.phrase, "tu tío o tía")

    def test_joined_names(self):
        graph = family(*THREE_GENERATIONS)

        self.assertEqual(names(graph, "me", "aunt_husband", {"aunt": ""}),
                         ("esposa do seu tio ou da sua tia", "esposa de tu tío o tía"))
        self.assertEqual(names(graph, "me", "aunt_husband", {"aunt_husband": ""}),
                         ("cônjuge da sua tia", "cónyuge de tu tía"))

    def test_the_shared_ending_is_said_once(self):
        graph = family(*TWO_BRANCHES)

        self.assertEqual(names(graph, "a3", "b3", {"b3": ""}),
                         ("seu primo ou sua prima de segundo grau", "tu primo segundo o prima segunda"))
        self.assertEqual(names(family(union("a", foster="b")), "b", "a", {"a": ""}),
                         ("seu pai ou sua mãe de criação", "tu padre o madre de crianza"))

    def test_relative(self):
        self.assertEqual(names(family(*TWO_BRANCHES), "a6", "b6", {"b6": ""}),
                         ("alguém da sua família", "alguien de tu familia"))


class PartnerNamesTests(SimpleTestCase):
    def assertPartner(self, kind, ended, expected):
        graph = family(union("me other"))
        for sex, phrases in expected.items():
            with self.subTest(kind=kind, ended=ended, sex=sex):
                self.assertEqual(names(graph, "me", "other", {"other": sex}, {0: (kind, ended)}), phrases)

    def test_marriage(self):
        self.assertPartner("marriage", False, {
            "f": ("sua esposa", "tu esposa"),
            "m": ("seu marido", "tu marido"),
            "": ("seu cônjuge", "tu cónyuge"),
        })
        self.assertPartner("marriage", True, {
            "f": ("sua ex-esposa", "tu exesposa"),
            "m": ("seu ex-marido", "tu exmarido"),
            "": ("seu ex-cônjuge", "tu excónyuge"),
        })

    def test_partnership(self):
        self.assertPartner("partnership", False, {
            "f": ("sua companheira", "tu pareja"),
            "m": ("seu companheiro", "tu pareja"),
            "": ("seu companheiro ou sua companheira", "tu pareja"),
        })
        self.assertPartner("partnership", True, {
            "f": ("sua ex-companheira", "tu expareja"),
            "m": ("seu ex-companheiro", "tu expareja"),
            "": ("seu ex-companheiro ou sua ex-companheira", "tu expareja"),
        })

    def test_dating(self):
        self.assertPartner("dating", False, {
            "f": ("sua namorada", "tu novia"),
            "m": ("seu namorado", "tu novio"),
            "": ("seu namorado ou sua namorada", "tu novio o novia"),
        })
        self.assertPartner("dating", True, {
            "f": ("sua ex-namorada", "tu exnovia"),
            "m": ("seu ex-namorado", "tu exnovio"),
        })

    def test_unknown_kind(self):
        self.assertPartner("", False, {
            "f": ("sua companheira", "tu pareja"),
            "m": ("seu companheiro", "tu pareja"),
        })
        self.assertPartner("", True, {
            "f": ("sua ex-companheira", "tu expareja"),
            "m": ("seu ex-companheiro", "tu expareja"),
        })

    def test_the_latest_union_of_the_two_decides(self):
        graph = family(union("me other"), union("me other"))

        self.assertEqual(names(graph, "me", "other", unions={0: ("dating", True), 1: MARRIED}),
                         ("sua esposa", "tu esposa"))
        self.assertEqual(names(graph, "me", "other", unions={0: ("dating", True), 1: DIVORCED}),
                         ("sua ex-esposa", "tu exesposa"))

    def test_a_current_union_wins_over_an_ended_one_without_dates(self):
        # Unions without a start date come last in the graph.
        graph = family(union("me other"), union("me other"))

        self.assertEqual(names(graph, "me", "other", unions={0: MARRIED, 1: DIVORCED}),
                         ("sua esposa", "tu esposa"))


class InLawTests(SimpleTestCase):
    def setUp(self):
        self.graph = family(
            union("father mother", "me brother"),
            union("father other", "half"),
            union("me spouse"),
            union("brother brothers_wife"),
        )

    def test_parents_and_siblings_of_the_partner(self):
        self.assertEqual(names(self.graph, "spouse", "mother"), ("sua sogra", "tu suegra"))
        self.assertEqual(names(self.graph, "spouse", "father", {"father": "m"}), ("seu sogro", "tu suegro"))
        self.assertEqual(names(self.graph, "spouse", "brother", {"brother": "m"}), ("seu cunhado", "tu cuñado"))
        self.assertEqual(names(self.graph, "spouse", "half"), ("sua cunhada", "tu cuñada"))

    def test_partner_of_a_sibling_and_of_a_child(self):
        self.assertEqual(names(self.graph, "me", "brothers_wife"), ("sua cunhada", "tu cuñada"))
        self.assertEqual(names(self.graph, "father", "spouse"), ("sua nora", "tu nuera"))
        self.assertEqual(names(self.graph, "father", "spouse", {"spouse": "m"}), ("seu genro", "tu yerno"))
        self.assertEqual(names(self.graph, "father", "spouse", {"spouse": ""}),
                         ("seu genro ou sua nora", "tu yerno o nuera"))

    def test_adoptive_siblings_count(self):
        graph = family(union("a b", "me", adoptive="sister"), union("me spouse"))

        self.assertEqual(names(graph, "spouse", "sister"), ("sua cunhada", "tu cuñada"))

    def test_after_the_union_ends_there_are_no_in_laws(self):
        ended = {2: DIVORCED, 3: DIVORCED}
        sexes = {"me": "m", "brother": "m"}

        self.assertEqual(names(self.graph, "spouse", "mother", sexes, ended),
                         ("mãe do seu ex-marido", "madre de tu exmarido"))
        self.assertEqual(names(self.graph, "me", "brothers_wife", sexes, ended),
                         ("ex-esposa do seu irmão", "exesposa de tu hermano"))
        self.assertEqual(names(self.graph, "father", "spouse", sexes, ended),
                         ("ex-esposa do seu filho", "exesposa de tu hijo"))

    def test_foster_links_do_not_make_in_laws(self):
        graph = family(
            union("raised", foster="me"), union("raised", "sister"), union("me spouse"),
        )

        self.assertEqual(names(graph, "spouse", "raised"),
                         ("mãe de criação da sua esposa", "madre de crianza de tu esposa"))
        self.assertEqual(names(graph, "spouse", "sister"),
                         ("irmã de criação da sua esposa", "hermana de crianza de tu esposa"))
        self.assertEqual(names(graph, "raised", "spouse"),
                         ("esposa da sua filha de criação", "esposa de tu hija de crianza"))

    def test_partner_of_a_parent_who_did_not_raise_me(self):
        self.assertEqual(names(self.graph, "half", "mother", {"father": "m"}),
                         ("esposa do seu pai", "esposa de tu padre"))


class MarriedCousinsTests(SimpleTestCase):
    """Two cousins who had a child together: partners and blood relatives."""

    def setUp(self):
        self.graph = family(
            union("gf gm", "father aunt"),
            union("father mother", "me"),
            union("aunt", "cousin"),
            union("me cousin", "child"),
        )

    def steps(self, start, end, unions):
        with translation.override("pt-br"):
            return describe(self.graph, start, end, dict.fromkeys(self.graph.people, "f"), unions).steps

    def test_a_current_partner_is_named_as_partner(self):
        self.assertEqual(names(self.graph, "me", "cousin", {"cousin": "m"}),
                         ("seu marido", "tu marido"))
        self.assertEqual(names(self.graph, "cousin", "me"), ("sua esposa", "tu esposa"))
        self.assertEqual(self.steps("me", "cousin", {3: MARRIED}), [("cousin", "esposa")])

    def test_after_the_union_ends_they_are_cousins(self):
        ended = {3: DIVORCED}

        self.assertEqual(names(self.graph, "me", "cousin", unions=ended), ("sua prima", "tu prima"))
        self.assertEqual(
            self.steps("me", "cousin", ended),
            [("father", "mãe"), ("gf", "mãe"), ("aunt", "filha"), ("cousin", "filha")],
        )

    def test_a_current_union_counts_even_after_an_ended_one(self):
        graph = family(
            union("gf", "father aunt"), union("father", "me"), union("aunt", "cousin"),
            union("me cousin"), union("me cousin"),
        )

        self.assertEqual(names(graph, "me", "cousin", unions={3: DIVORCED}), ("sua esposa", "tu esposa"))

    def test_the_family_of_the_cousin_keeps_the_blood_name(self):
        self.assertEqual(names(self.graph, "me", "aunt"), ("sua tia", "tu tía"))


class RelativesOfAPartnerTests(SimpleTestCase):
    def setUp(self):
        self.graph = family(*THREE_GENERATIONS, union("brother brothers_wife", "nephew"))
        self.sexes = {"me": "m", "uncle": "m", "nephew": "m"}

    def test_named_from_the_partner(self):
        for end, expected in {
            "gm1": ("avó do seu marido", "abuela de tu marido"),
            "uncle": ("tio do seu marido", "tío de tu marido"),
            "cousin": ("prima do seu marido", "prima de tu marido"),
            "nephew": ("sobrinho do seu marido", "sobrino de tu marido"),
            "brothers_wife": ("cunhada do seu marido", "cuñada de tu marido"),
        }.items():
            with self.subTest(end=end):
                self.assertEqual(names(self.graph, "partner", end, self.sexes), expected)

    def test_named_from_a_former_partner_too(self):
        ended = {4: DIVORCED}

        self.assertEqual(names(self.graph, "partner", "aunt", self.sexes, ended),
                         ("tia do seu ex-marido", "tía de tu exmarido"))
        self.assertEqual(names(self.graph, "partner", "brother", self.sexes, ended),
                         ("irmã do seu ex-marido", "hermana de tu exmarido"))

    def test_short_in_law_names_still_win(self):
        self.assertEqual(names(self.graph, "partner", "mother", self.sexes), ("sua sogra", "tu suegra"))
        self.assertEqual(names(self.graph, "partner", "brother", self.sexes), ("sua cunhada", "tu cuñada"))

    def test_without_one_name_from_the_partner_the_usual_rule_decides(self):
        self.assertEqual(names(self.graph, "partner", "aunt_husband", self.sexes),
                         ("cunhada da sua sogra", "cuñada de tu suegra"))


    def test_both_spouses_agree_about_who_raised_one_of_them(self):
        # "me" was raised by an uncle and his wife.
        graph = family(
            union("gf gm", "mother uncle"),
            union("mother father", "me"),
            union("uncle uncles_wife", "cousin", foster="me"),
            union("me spouse"),
        )
        sexes = {"me": "m", "uncle": "m"}
        for end, own, seen_by_spouse in (
            ("uncle", "seu tio", "tio do seu marido"),
            ("cousin", "sua prima", "prima do seu marido"),
            ("uncles_wife", "sua mãe de criação", "mãe de criação do seu marido"),
        ):
            with self.subTest(end=end):
                self.assertEqual(names(graph, "me", end, sexes)[0], own)
                self.assertEqual(names(graph, "spouse", end, sexes)[0], seen_by_spouse)
        self.assertEqual(names(graph, "uncle", "spouse", sexes),
                         ("esposa do seu sobrinho", "esposa de tu sobrino"))


class SeveralUnionsTests(SimpleTestCase):
    """People linked in more than one way by unions, some of them ended."""

    def assertName(self, expected, unions, start, end, ended=(), men=""):
        """The same name whatever the order of the people and the unions."""
        for order in (unions, unions[::-1]):
            for reverse_people in (False, True):
                graph = family(*order)
                if reverse_people:
                    graph = FamilyGraph(graph.people[::-1], graph.unions)
                kinds = {
                    record.id: DIVORCED if " ".join(record.partners) in ended else MARRIED
                    for record in graph.unions
                }
                sexes = dict.fromkeys(men.split(), "m")
                with self.subTest(end=end, order=[r.partners for r in graph.unions],
                                  reverse_people=reverse_people):
                    self.assertEqual(names(graph, start, end, sexes, kinds), expected)

    def test_mother_of_my_wife_and_of_my_former_wife(self):
        self.assertName(("sua sogra", "tu suegra"),
                        [union("mother", "a b"), union("me a"), union("me b")],
                        "me", "mother", ended=["me a"])

    def test_husband_of_a_daughter_and_former_husband_of_the_other(self):
        self.assertName(("seu genro", "tu yerno"),
                        [union("me", "a b"), union("a z"), union("b z")],
                        "me", "z", ended=["a z"], men="z")

    def test_wife_of_a_brother_and_former_wife_of_the_other(self):
        self.assertName(("sua cunhada", "tu cuñada"),
                        [union("x", "me b1 b2"), union("b1 w"), union("b2 w")],
                        "me", "w", ended=["b1 w"], men="b1 b2")

    def test_sister_of_my_wife_and_former_wife_of_my_brother(self):
        self.assertName(("sua cunhada", "tu cuñada"),
                        [union("x", "me brother"), union("p", "wife sister"),
                         union("brother sister"), union("me wife")],
                        "me", "sister", ended=["brother sister"], men="me brother")

    def test_wife_of_an_uncle_and_former_wife_of_another(self):
        self.assertName(("esposa do seu tio", "esposa de tu tío"),
                        [union("gf", "father u1 u2"), union("father", "me"),
                         union("u1 w"), union("u2 w")],
                        "me", "w", ended=["u1 w"], men="u1 u2")

    def test_mother_in_law_who_is_or_was_married_to_my_father(self):
        for ended in ([], ["father her_mother"]):
            self.assertName(("sua sogra", "tu suegra"),
                            [union("father x", "me"), union("her_mother", "wife"),
                             union("father her_mother"), union("me wife")],
                            "me", "her_mother", ended=ended, men="father")

    def test_my_former_wife_whose_sister_married_my_brother(self):
        self.assertName(("sua ex-esposa", "tu exesposa"),
                        [union("x", "me brother"), union("p", "wife sister"),
                         union("me wife"), union("brother sister")],
                        "me", "wife", ended=["me wife"], men="me brother")

    def test_my_former_wife_now_married_to_my_uncle(self):
        self.assertName(("sua ex-esposa", "tu exesposa"),
                        [union("gf", "father uncle"), union("father", "me"),
                         union("me wife"), union("uncle wife")],
                        "me", "wife", ended=["me wife"], men="me uncle")

    def test_my_former_wife_who_is_the_sister_of_my_wife(self):
        self.assertName(("sua cunhada", "tu cuñada"),
                        [union("p", "a b"), union("me a"), union("me b")],
                        "me", "a", ended=["me a"], men="me")

    def test_the_name_and_the_steps_go_through_the_same_union(self):
        graph = family(union("mother", "a b"), union("me a"), union("me b"))
        with translation.override("pt-br"):
            found = describe(graph, "me", "mother", dict.fromkeys(graph.people, "f"),
                             {0: MARRIED, 1: DIVORCED, 2: MARRIED})

        self.assertEqual(found.steps, [("b", "esposa"), ("mother", "mãe")])


class SharedChildTests(SimpleTestCase):
    """People linked through a child, a grandchild or a niece of both."""

    def assertName(self, expected, graph, start, end, ended=(), men=""):
        kinds = {union_id: DIVORCED for union_id in ended}
        sexes = dict.fromkeys(men.split(), "m")
        self.assertEqual(names(graph, start, end, sexes, kinds), expected)

    def test_who_raises_my_daughter_and_the_father_of_the_girl_i_raise(self):
        graph = family(union("father mother", "girl"), union("mother stepfather", foster="girl"))
        men = "father stepfather"

        self.assertName(("pai de criação da sua filha", "padre de crianza de tu hija"),
                        graph, "father", "stepfather", ended=[0], men=men)
        self.assertName(("pai da sua filha de criação", "padre de tu hija de crianza"),
                        graph, "stepfather", "father", ended=[0], men=men)

    def test_adoptive_mother_of_my_child(self):
        # The two women are also linked by unions that ended.
        graph = family(
            union("me", "girl"), union("adoptive", adoptive="girl"), union("me ex"), union("ex adoptive"),
        )

        self.assertName(("mãe da sua filha", "madre de tu hija"), graph, "me", "adoptive", ended=[2, 3])
        self.assertName(("mãe da sua filha", "madre de tu hija"), graph, "adoptive", "me", ended=[2, 3])

    def test_other_grandmother_of_my_granddaughter(self):
        graph = family(union("me", "son"), union("other", "wife"), union("son wife", "girl"))

        self.assertName(("mãe da sua nora", "madre de tu nuera"), graph, "me", "other", men="son")
        self.assertName(("avó da sua neta", "abuela de tu nieta"), graph, "me", "other", ended=[2], men="son")

    def test_other_grandmother_of_my_niece(self):
        graph = family(union("x", "me brother"), union("other", "wife"), union("brother wife", "girl"))

        self.assertName(("mãe da sua cunhada", "madre de tu cuñada"),
                        graph, "me", "other", men="brother")
        self.assertName(("avó da sua sobrinha", "abuela de tu sobrina"),
                        graph, "me", "other", ended=[2], men="brother")

    def test_half_sister_of_my_granddaughter(self):
        graph = family(union("me", "son"), union("son wife", "girl"), union("wife other", "sister"))

        self.assertName(("meia-irmã da sua neta", "media hermana de tu nieta"),
                        graph, "me", "sister", ended=[1], men="son")

    def test_my_former_partner_is_not_named_through_our_child(self):
        graph = family(union("me other", "girl"))

        self.assertName(("sua ex-esposa", "tu exesposa"), graph, "me", "other", ended=[0])

    def test_the_steps_go_through_the_child(self):
        graph = family(union("me", "son"), union("other", "wife"), union("son wife", "girl"))
        with translation.override("pt-br"):
            found = describe(graph, "me", "other", {"son": "m"}, {2: DIVORCED})

        self.assertEqual([person for person, _name in found.steps], ["son", "girl", "wife", "other"])


class DistantCousinsTests(SimpleTestCase):
    """A couple whose blood relationship is too distant to have a name."""

    def setUp(self):
        self.graph = family(*TWO_BRANCHES[:-1], union("a6 b6"), union("b5", "b6 sister"))
        self.couple = next(u.id for u in self.graph.unions if u.partners == ("a6", "b6"))

    def test_the_union_gives_the_name(self):
        self.assertEqual(names(self.graph, "a6", "b6"), ("sua esposa", "tu esposa"))
        self.assertEqual(names(self.graph, "a6", "b5"), ("sua sogra", "tu suegra"))
        self.assertEqual(names(self.graph, "a6", "sister"), ("sua cunhada", "tu cuñada"))

    def test_also_after_it_ended(self):
        ended = {self.couple: DIVORCED}

        self.assertEqual(names(self.graph, "a6", "b6", unions=ended), ("sua ex-esposa", "tu exesposa"))
        self.assertEqual(names(self.graph, "a6", "b5", unions=ended),
                         ("mãe da sua ex-esposa", "madre de tu exesposa"))


class SameSexParentsTests(SimpleTestCase):
    def test_two_mothers(self):
        graph = family(union("ana bia", "k", adoptive="z"), union("gm", "bia"))

        self.assertEqual(names(graph, "k", "ana"), ("sua mãe", "tu madre"))
        self.assertEqual(names(graph, "k", "bia"), ("sua mãe", "tu madre"))
        self.assertEqual(names(graph, "ana", "bia"), ("sua esposa", "tu esposa"))
        self.assertEqual(names(graph, "k", "z"), ("sua irmã", "tu hermana"))
        self.assertEqual(names(graph, "ana", "gm"), ("sua sogra", "tu suegra"))


class AdoptionAndFosterNamesTests(SimpleTestCase):
    def test_adopted_people_are_named_like_the_others(self):
        graph = family(union("a b", "c", adoptive="d"), union("c x", "e"))

        self.assertEqual(names(graph, "d", "a"), ("sua mãe", "tu madre"))
        self.assertEqual(names(graph, "a", "d"), ("sua filha", "tu hija"))
        self.assertEqual(names(graph, "c", "d"), ("sua irmã", "tu hermana"))
        self.assertEqual(names(graph, "e", "d"), ("sua tia", "tu tía"))

    def test_foster_parent_child_and_sibling(self):
        graph = family(
            union("mother father", "me"),
            union("mother stepfather", foster="me"),
            union("stepfather ex", "other"),
        )
        sexes = {"stepfather": "m", "other": "m"}

        self.assertEqual(names(graph, "me", "stepfather", sexes),
                         ("seu pai de criação", "tu padre de crianza"))
        self.assertEqual(names(graph, "stepfather", "me", sexes),
                         ("sua filha de criação", "tu hija de crianza"))
        self.assertEqual(names(graph, "me", "other", sexes),
                         ("seu irmão de criação", "tu hermano de crianza"))

    def test_further_foster_links_are_joined(self):
        graph = family(union("gm", "raised"), union("raised", foster="me"), union("me", "child"))

        self.assertEqual(names(graph, "me", "gm"),
                         ("mãe da sua mãe de criação", "madre de tu madre de crianza"))
        self.assertEqual(names(graph, "raised", "child"),
                         ("filha da sua filha de criação", "hija de tu hija de crianza"))

    def test_grandparents_who_raised_or_adopted_a_grandchild(self):
        sexes = {"gf": "m", "uncle": "m"}
        for kind in ("foster", "adoptive"):
            graph = raised_by_grandparents(kind)
            with self.subTest(kind=kind):
                self.assertEqual(names(graph, "me", "gm", sexes), ("sua avó", "tu abuela"))
                self.assertEqual(names(graph, "gf", "me", sexes), ("sua neta", "tu nieta"))
                self.assertEqual(names(graph, "me", "uncle", sexes), ("seu tio", "tu tío"))
                self.assertEqual(names(graph, "uncle", "me", sexes), ("sua sobrinha", "tu sobrina"))

    def test_cousins_adopted_together_are_siblings_and_raised_together_are_cousins(self):
        for kind, expected in (
            ("adoptive", ("sua irmã", "tu hermana")), ("foster", ("sua prima", "tu prima")),
        ):
            graph = family(
                union("gf gm", "mother uncle", **{kind: "me cousin"}),
                union("mother", "me"),
                union("uncle", "cousin"),
            )
            with self.subTest(kind=kind):
                self.assertEqual(names(graph, "me", "cousin"), expected)

    def test_the_new_wife_of_the_grandfather_who_also_raised_me(self):
        graph = family(
            union("gf gm", "mother"),
            union("mother", "me"),
            union("gf new_wife", foster="me"),
        )

        self.assertEqual(names(graph, "me", "new_wife"),
                         ("sua mãe de criação", "tu madre de crianza"))


class NoRelationshipTests(SimpleTestCase):
    def test_nobody_in_common(self):
        graph = family(union("a b", "c"), extra="stranger")

        self.assertEqual(names(graph, "c", "stranger"), (None, None))

    def test_the_same_person(self):
        self.assertEqual(names(family(union("a b", "c")), "c", "c"), (None, None))


FROM_LIA = {  # other: (pt-br, es)
    "helena-figueira-1970": ("sua mãe", "tu madre"),
    "rui-pinheiro-1965": ("seu pai de criação", "tu padre de crianza"),
    "bento-carvalho-1993": ("seu irmão", "tu hermano"),
    "nina-pinheiro-2007": ("sua meia-irmã", "tu media hermana"),
    "otavio-pinheiro-1990": ("seu irmão de criação", "tu hermano de crianza"),
    "davi-amoreira-1995": ("seu namorado", "tu novio"),
    "theo-carvalho-2021": ("seu sobrinho", "tu sobrino"),
    "iris-salgueiro-1994": ("sua cunhada", "tu cuñada"),
    "olga-figueira-1943": ("sua tia-avó", "tu tía abuela"),
    "horacio-figueira-1912": ("seu bisavô", "tu bisabuelo"),
    "teodoro-figueira-1885": ("seu trisavô", "tu tatarabuelo"),
    "jonas-nogueira-2001": ("seu primo", "tu primo"),
    "gabriel-carvalho-2000": ("seu tio", "tu tío"),
    "paulo-nogueira-1963": ("marido da sua tia", "marido de tu tía"),
    "alice-loureiro-2016": ("filha do seu primo", "hija de tu primo"),
    "mauro-ipe-1976": ("ex-marido da sua tia", "exmarido de tu tía"),
    "zelia-pinheiro-1942": ("mãe do seu pai de criação", "madre de tu padre de crianza"),
    "sandra-macieira-1967": ("ex-esposa do seu pai de criação", "exesposa de tu padre de crianza"),
}
FROM_DAVI = {
    "helena-figueira-1970": ("sua sogra", "tu suegra"),
    "rui-pinheiro-1965": ("pai de criação da sua namorada", "padre de crianza de tu novia"),
    "anselmo-figueira-1940": ("avô da sua namorada", "abuelo de tu novia"),
    "gabriel-carvalho-2000": ("tio da sua namorada", "tío de tu novia"),
    "clara-nogueira-1995": ("prima da sua namorada", "prima de tu novia"),
}


class DemoFamilyRelationshipTests(DemoFamilyTestCase):
    def setUp(self):
        self.graph = load_family_graph()
        self.sexes = dict(Person.objects.values_list("identifier", "sex"))
        self.unions = {union.id: (union.kind, union.is_ended) for union in Union.objects.all()}

    def describe(self, start, end):
        return describe(self.graph, start, end, self.sexes, self.unions)

    def test_names_seen_from_two_people(self):
        for start, expected in (
            (settings.DEMO_CENTRAL_PERSON, FROM_LIA), ("davi-amoreira-1995", FROM_DAVI),
        ):
            for end, phrases in expected.items():
                for language, phrase in zip(("pt-br", "es"), phrases):
                    with self.subTest(start=start, end=end, language=language):
                        with translation.override(language):
                            self.assertEqual(self.describe(start, end).phrase, phrase)

    def test_a_widow_or_widower_keeps_the_name(self):
        for start, end, dead, phrase, language in (
            ("dalva-oliveira-1944", "anselmo-figueira-1940", "anselmo-figueira-1940", "seu marido", "pt-br"),
            ("joaquim-carvalho-1938", "amelia-castanheira-1941", "amelia-castanheira-1941", "tu esposa", "es"),
            ("dalva-oliveira-1944", "olga-figueira-1943", "anselmo-figueira-1940", "tu cuñada", "es"),
        ):
            with self.subTest(start=start, end=end), translation.override(language):
                self.assertTrue(Person.objects.get(identifier=dead).death_date)
                self.assertEqual(self.describe(start, end).phrase, phrase)

    def test_people_of_different_sides_who_are_not_blood_relatives(self):
        for start, end in (
            ("alice-loureiro-2016", "sofia-ipe-2006"), ("sofia-ipe-2006", "alice-loureiro-2016"),
        ):
            with self.subTest(start=start), translation.override("es"):
                relationship = self.describe(start, end)

                self.assertEqual(relationship.phrase, "una familiar tuya")
                self.assertEqual(relationship.steps[-1][0], end)
                self.assertTrue(all(name for _person, name in relationship.steps))

    def test_steps_name_each_link(self):
        with translation.override("es"):
            relationship = self.describe("lia-carvalho-1996", "paulo-nogueira-1963")

        self.assertEqual(
            relationship.steps,
            [
                ("helena-figueira-1970", "madre"),
                ("anselmo-figueira-1940", "padre"),
                ("marta-figueira-1966", "hija"),
                ("paulo-nogueira-1963", "marido"),
            ],
        )

    def test_every_pair_has_a_name_and_it_is_quick(self):
        started = time.perf_counter()
        with translation.override("pt-br"):
            found = {
                (start, end): self.describe(start, end)
                for start in self.graph.people
                for end in self.graph.people
                if start != end
            }
        elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 5)
        for pair, relationship in found.items():
            with self.subTest(pair=pair):
                texts = [relationship.phrase] + [name for _person, name in relationship.steps]
                self.assertTrue(all(texts))
                self.assertNotIn("None", " ".join(texts))
