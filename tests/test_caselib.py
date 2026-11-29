"""Tests for caselib.py against the fake project in tests/fixtures/project."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "eval-case-builder" / "scripts"))

import caselib  # noqa: E402

PROJECT = ROOT / "tests" / "fixtures" / "project"
DIR = PROJECT / ".eval-cases"


def case(id, input, input_fields=None, expected_fields=None, category=None, staged=False):
    return {"id": id, "path": id + ".json", "input": input, "expected": "",
            "input_fields": input_fields or {}, "expected_fields": expected_fields or {},
            "category": category, "staged": staged}


def reg_row(id, status="existing", origin="unknown", tags=None, pairs=None, confirmed_by=None):
    return {"id": id, "status": status, "origin": origin, "tags": tags or {}, "pairs": pairs or [],
            "expected_source": None, "confirmed_by": confirmed_by, "confirmed_on": None, "note": ""}


class TempDir(unittest.TestCase):
    """Gives each test an empty project with a .eval-cases folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / ".eval-cases"
        self.dir.mkdir()

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def adapter_printing(self, *lines):
        self.write("adapter.py", "".join(f"print({line!r})\n" for line in lines))


class LoadCases(TempDir):
    GOOD = json.dumps(case("a", "some input"))

    def test_fixture_project(self):
        cases = caselib.load_cases(DIR)
        self.assertEqual(len(cases), 10)
        self.assertEqual([c["id"] for c in cases if c["staged"]], ["s-history-abstain"])
        first = next(c for c in cases if c["id"] == "c-a12")
        self.assertEqual(first["path"], "cases/c-a12.json")  # relative: the adapter ran in the project root
        self.assertEqual(first["expected_fields"], {"status": "ok"})
        self.assertEqual(set(first), set(caselib._CASE_KEYS))

    def test_accepts_a_string_path(self):
        self.assertEqual(len(caselib.load_cases(str(DIR))), 10)

    def test_empty_export(self):
        self.write("adapter.py", "")
        self.assertEqual(caselib.load_cases(self.dir), [])

    def test_missing_adapter(self):
        with self.assertRaisesRegex(caselib.CaseError, "adapter not found"):
            caselib.load_cases(self.dir)

    def test_adapter_fails(self):
        self.write("adapter.py", "import sys\nsys.exit('cannot read cases')\n")
        with self.assertRaisesRegex(caselib.CaseError, "exited with code 1: cannot read cases"):
            caselib.load_cases(self.dir)

    def test_bad_json_names_the_line(self):
        self.adapter_printing(self.GOOD, "{not json")
        with self.assertRaisesRegex(caselib.CaseError, "line 2: not valid JSON"):
            caselib.load_cases(self.dir)

    def test_not_an_object(self):
        self.adapter_printing("[1, 2]")
        with self.assertRaisesRegex(caselib.CaseError, "line 1: expected a JSON object"):
            caselib.load_cases(self.dir)

    def test_missing_key_names_the_row(self):
        row = case("b", "text")
        del row["expected_fields"]
        self.adapter_printing(self.GOOD, json.dumps(row))
        with self.assertRaisesRegex(caselib.CaseError, r"line 2 \(id 'b'\): missing key 'expected_fields'"):
            caselib.load_cases(self.dir)

    def test_wrong_type(self):
        row = case("b", "text")
        row["staged"] = "no"
        self.adapter_printing(json.dumps(row))
        with self.assertRaisesRegex(caselib.CaseError, r"\(id 'b'\): key 'staged' has the wrong type"):
            caselib.load_cases(self.dir)

    def test_duplicate_id(self):
        self.adapter_printing(self.GOOD, self.GOOD)
        with self.assertRaisesRegex(caselib.CaseError, r"line 2 \(id 'a'\): duplicate id"):
            caselib.load_cases(self.dir)

    def test_output_that_is_not_utf8(self):
        self.write("adapter.py", "import sys\nsys.stdout.buffer.write(b'\\xff\\xfe')\n")
        with self.assertRaisesRegex(caselib.CaseError, "output is not UTF-8"):
            caselib.load_cases(self.dir)
        self.write("adapter.py", "import sys\nsys.stderr.buffer.write(b'bad \\xff byte')\nsys.exit(2)\n")
        with self.assertRaisesRegex(caselib.CaseError, "exited with code 2: bad"):
            caselib.load_cases(self.dir)


class LoadRegistry(TempDir):
    def load(self, *rows):
        self.write("registry.jsonl", "".join(json.dumps(row) + "\n" for row in rows))
        return caselib.load_registry(self.dir)

    def test_fixture_project(self):
        registry = caselib.load_registry(DIR)
        self.assertEqual(len(registry), 11)
        self.assertEqual(registry["c-a12"]["pairs"], [{"id": "c-a12-model", "kind": "variant"}])
        self.assertEqual(registry["c-two"]["tags"]["evidence"], ["manual", "history"])

    def test_defaults_for_a_minimal_row(self):
        registry = self.load({"id": "a", "status": "existing", "origin": "unknown"})
        self.assertEqual(registry["a"], reg_row("a"))

    def test_missing_file(self):
        with self.assertRaisesRegex(caselib.CaseError, "registry not found"):
            caselib.load_registry(self.dir)

    def test_bad_json(self):
        self.write("registry.jsonl", '{"id": "a", "status": "existing", "origin": "unknown"}\nnope\n')
        with self.assertRaisesRegex(caselib.CaseError, "registry.jsonl line 2: not valid JSON"):
            caselib.load_registry(self.dir)

    def test_malformed_rows(self):
        good = {"id": "a", "status": "existing", "origin": "unknown"}
        bad = [
            ({"status": "existing", "origin": "unknown"}, "line 1: missing or empty 'id'"),
            ({**good, "status": "done"}, r"\(id 'a'\): status must be one of"),
            ({**good, "origin": "robot"}, r"\(id 'a'\): origin must be one of"),
            ({**good, "tags": ["x"]}, "'tags' must be an object"),
            ({**good, "tags": {"d": 3}}, "tag 'd' must be"),
            ({**good, "tags": {"d": []}}, "tag 'd' must be"),
            ({**good, "tags": {"d": ["x", "y"], "e": ["x", "y", "z"]}}, "list tags must have the same length"),
            ({**good, "pairs": [{"id": "b", "kind": "twin"}]}, "each pair needs"),
            ({**good, "pairs": "b"}, "'pairs' must be a list"),
            ({**good, "confirmed_by": 7}, "'confirmed_by' must be a string or null"),
            ({**good, "note": None}, "'note' must be a string"),
        ]
        for row, message in bad:
            with self.subTest(message=message), self.assertRaisesRegex(caselib.CaseError, message):
                self.load(row)

    def test_duplicate_id(self):
        row = {"id": "a", "status": "existing", "origin": "unknown"}
        with self.assertRaisesRegex(caselib.CaseError, r"line 2 \(id 'a'\): duplicate id"):
            self.load(row, row)

    def test_not_utf8(self):
        (self.dir / "registry.jsonl").write_bytes(b'{"id": "a"}\n\xff\xfe')
        with self.assertRaisesRegex(caselib.CaseError, "registry.jsonl is not UTF-8"):
            caselib.load_registry(self.dir)


class LoadDimensions(TempDir):
    def good(self):
        return json.loads((DIR / "dimensions.json").read_text(encoding="utf-8"))

    def load(self, data):
        self.write("dimensions.json", json.dumps(data))
        return caselib.load_dimensions(self.dir)

    def test_absent(self):
        self.assertIsNone(caselib.load_dimensions(self.dir))

    def test_fixture_project(self):
        dimensions = caselib.load_dimensions(DIR)
        self.assertEqual([d["name"] for d in dimensions["dimensions"]], ["expected", "evidence"])
        self.assertEqual(len(dimensions["excluded"]), 1)

    def test_defaults(self):
        data = self.good()
        del data["excluded"], data["basis"], data["tags_checked_by"], data["approved_by"], data["approved_on"]
        loaded = self.load(data)
        self.assertEqual((loaded["excluded"], loaded["basis"], loaded["tags_checked_by"]), ([], [], None))
        self.assertEqual((loaded["approved_by"], loaded["approved_on"]), (None, None))

    def test_every_basis_entry_is_accepted(self):
        data = self.good()
        data["basis"] = list(caselib.BASIS)
        self.assertEqual(self.load(data)["basis"], list(caselib.BASIS))

    def test_not_utf8(self):
        (self.dir / "dimensions.json").write_bytes(b"{\xff\xfe}")
        with self.assertRaisesRegex(caselib.CaseError, "dimensions.json is not UTF-8"):
            caselib.load_dimensions(self.dir)

    def test_bad_json(self):
        self.write("dimensions.json", "{")
        with self.assertRaisesRegex(caselib.CaseError, "dimensions.json: not valid JSON"):
            caselib.load_dimensions(self.dir)

    def test_rules(self):
        def one_dimension(d):
            d["dimensions"].pop()
            d["excluded"] = []

        def two_behaviours(d):
            d["dimensions"][1]["role"] = "behaviour"

        def no_behaviour(d):
            d["dimensions"][0]["role"] = "input"

        def bad_role(d):
            d["dimensions"][1]["role"] = "output"

        def one_value(d):
            d["dimensions"][0]["values"].pop()

        def seven_values(d):
            d["dimensions"][1]["values"] += [{"id": f"v{i}", "description": ""} for i in range(4)]

        def repeated_value(d):
            d["dimensions"][1]["values"][1]["id"] = "manual"

        def repeated_name(d):
            d["dimensions"][1]["name"] = "expected"

        def negative_text(d):
            d["dimensions"][0]["values"][1]["negative"] = "yes"

        def excluded_unknown_value(d):
            d["excluded"][0]["cell"]["evidence"] = "rumour"

        def excluded_unknown_dimension(d):
            d["excluded"][0]["cell"] = {"expected": "answer", "language": "en"}

        def excluded_one_dimension(d):
            d["excluded"][0]["cell"] = {"expected": "answer"}

        def excluded_no_reason(d):
            d["excluded"][0]["reason"] = ""

        def free_text_basis(d):
            d["basis"] = ["no failures observed yet"]

        def basis_not_text(d):
            d["basis"] = ["output schema", 3]

        def checker_not_text(d):
            d["tags_checked_by"] = 5

        def approver_not_text(d):
            d["approved_by"] = ["Ada"]

        bad = [
            (one_dimension, "needs two to four dimensions, found 1"),
            (two_behaviours, "exactly one dimension must have role 'behaviour', found 2"),
            (no_behaviour, "exactly one dimension must have role 'behaviour', found 0"),
            (bad_role, "dimension 'evidence' needs role"),
            (one_value, "dimension 'expected' needs two to six values"),
            (seven_values, "dimension 'evidence' needs two to six values"),
            (repeated_value, "dimension 'evidence' repeats a value id"),
            (repeated_name, "dimension 'expected' appears twice"),
            (negative_text, "'negative' must be true or false"),
            (excluded_unknown_value, "excluded entry 1: unknown value 'rumour' of 'evidence'"),
            (excluded_unknown_dimension, "excluded entry 1: unknown dimension 'language'"),
            (excluded_one_dimension, "a cell names exactly two dimensions"),
            (excluded_no_reason, "excluded entry 1 needs a 'reason'"),
            (free_text_basis, "basis entry 'no failures observed yet' is not one of"),
            (basis_not_text, "basis entry 3 is not one of"),
            (checker_not_text, "'tags_checked_by' must be a string or null"),
            (approver_not_text, "'approved_by' must be a string or null"),
        ]
        for change, message in bad:
            data = self.good()
            change(data)
            with self.subTest(message=message), self.assertRaisesRegex(caselib.CaseError, message):
                self.load(data)


class Similarity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = caselib.load_cases(DIR)
        cls.registry = caselib.load_registry(DIR)
        cls.pairs = caselib.similar_pairs(cls.cases, registry=cls.registry)

    def found(self, pairs=None):
        return {frozenset((p["a"], p["b"])): (p["class"], p["kind"]) for p in (self.pairs if pairs is None else pairs)}

    def test_ngrams_normalise(self):
        self.assertEqual(caselib.word_ngrams("Cold, COLD radiators!"), {("cold", "cold", "radiators")})
        self.assertEqual(caselib.word_ngrams("a b c d"), {("a", "b", "c"), ("b", "c", "d")})
        self.assertEqual(caselib.word_ngrams("?!"), set())

    def test_classes_in_the_fixture(self):
        self.assertEqual(self.found(), {
            frozenset(("c-a12", "c-a12-copy")): ("duplicate", None),
            frozenset(("c-a12", "c-a12-model")): ("declared", "variant"),
            frozenset(("c-a12-copy", "c-a12-model")): ("variant", None),
            frozenset(("c-leak", "c-leak-conflict")): ("conflict", None),
            frozenset(("c-noise", "c-noise-nomanual")): ("declared", "bounding"),
        })

    def test_scores_and_order(self):
        scores = [p["score"] for p in self.pairs]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(scores[0], 1.0)
        self.assertTrue(all(0.5 <= s <= 1.0 for s in scores))

    def test_without_registry_nothing_is_declared(self):
        found = self.found(caselib.similar_pairs(self.cases))
        self.assertEqual(found[frozenset(("c-a12", "c-a12-model"))], ("variant", None))
        # Same input fields, opposite expected status: a conflict until it is declared bounding.
        self.assertEqual(found[frozenset(("c-noise", "c-noise-nomanual"))], ("conflict", None))

    def test_threshold(self):
        self.assertEqual(len(caselib.similar_pairs(self.cases, 0.95, self.registry)), 3)
        self.assertEqual(caselib.similar_pairs(self.cases, 1.01, self.registry), [])

    def test_pair_declared_on_one_side_only(self):
        registry = {"x": reg_row("x", pairs=[{"id": "y", "kind": "bounding"}]), "y": reg_row("y")}
        cases = [case("y", "one two three four"), case("x", "one two three four")]
        self.assertEqual(caselib.similar_pairs(cases, registry=registry),
                         [{"a": "y", "b": "x", "score": 1.0, "class": "declared", "kind": "bounding"}])

    def test_short_inputs(self):
        cases = [case("a", "hello"), case("b", "help me"), case("c", ""), case("d", "?"),
                 case("e", "ok thanks"), case("f", "OK, thanks!"), case("g", "hello there my friend")]
        pairs = caselib.similar_pairs(cases)
        self.assertEqual([(p["a"], p["b"], p["class"]) for p in pairs], [("e", "f", "duplicate")])

    def test_identical_inputs_without_words(self):
        # Jaccard has nothing to compare, but the same text is still the same input.
        for text in ("", "???"):
            cases = [case("a", text, expected_fields={"status": "ok"}),
                     case("b", " " + text, expected_fields={"status": "no_data"})]
            pairs = caselib.similar_pairs(cases)
            self.assertEqual([(p["score"], p["class"]) for p in pairs], [(1.0, "conflict")], text)

    def test_unicode_forms_are_the_same_text(self):
        import unicodedata
        text = "Pompa ciepła wyświetla błąd A12 i grzejniki są zimne od wczoraj"
        cases = [case("nfc", unicodedata.normalize("NFC", text)), case("nfd", unicodedata.normalize("NFD", text)),
                 case("mixed", unicodedata.normalize("NFD", text) + " i dzisiaj też nie grzeje")]
        scores = {(p["a"], p["b"]): p["score"] for p in caselib.similar_pairs(cases)}
        self.assertEqual(scores[("nfc", "nfd")], 1.0)
        self.assertEqual(scores[("nfc", "mixed")], scores[("nfd", "mixed")])
        self.assertGreater(scores[("nfc", "mixed")], 0.5)
        self.assertEqual(caselib.word_ngrams("STRASSE zwölf A"), caselib.word_ngrams("straße zwo\u0308lf a"))


class PromptReuse(unittest.TestCase):
    PROMPT = "System. Example: the boiler shuts down after ten minutes of heating and shows a red light. Answer briefly."

    def test_fixture_project(self):
        cases = caselib.load_cases(DIR)
        prompt = (PROJECT / "prompts" / "triage.txt").read_text(encoding="utf-8")
        found = caselib.prompt_reuse(cases, ["An unrelated prompt.", prompt])
        self.assertEqual([(f["id"], f["prompt"], f["words"]) for f in found], [("c-prompt", 1, 19)])
        self.assertTrue(found[0]["text"].startswith("the boiler shuts down"))

    def test_run_length(self):
        cases = [
            case("exact", "Hi. The boiler shuts down after ten minutes of heating and shows a red light, help"),
            case("nine", "boiler shuts down after ten minutes of heating and now"),
            case("short", "boiler"),
            case("empty", ""),
        ]
        found = caselib.prompt_reuse(cases, [self.PROMPT])
        self.assertEqual(found, [{"id": "exact", "prompt": 0, "words": 14,
                                  "text": "the boiler shuts down after ten minutes of heating and shows a red light"}])
        self.assertEqual([f["id"] for f in caselib.prompt_reuse(cases, [self.PROMPT], min_run=8)], ["exact", "nine"])

    def test_short_input_that_is_a_whole_prompt_example(self):
        prompt = "Example report: Terminal shows T02. Example answer: not enough data."
        cases = [case("whole", "Terminal shows T02."), case("part", "Terminal shows T02 again"),
                 case("two", "Terminal shows"), case("other", "Display shows T02")]
        self.assertEqual(caselib.prompt_reuse(cases, [prompt]),
                         [{"id": "whole", "prompt": 0, "words": 3, "text": "terminal shows t02"}])

    def test_no_prompts(self):
        self.assertEqual(caselib.prompt_reuse([case("a", "one two three")], []), [])
        self.assertEqual(caselib.prompt_reuse([case("a", "one two three")], [""]), [])


class IndependentCount(unittest.TestCase):
    def test_fixture_project(self):
        cases = caselib.load_cases(DIR)
        registry = caselib.load_registry(DIR)
        real = [c for c in cases if not c["staged"]]
        # c-a12, its copy and its declared variant are one; the conflict and the bounding pair count as two each.
        self.assertEqual(caselib.independent_count(real, registry), 7)
        self.assertEqual(caselib.independent_count(cases, registry), 8)

    def test_bounding_does_not_link_and_variant_does(self):
        cases = [case("a", "same words in both cases"), case("b", "same words in both cases")]
        for kind, expected in (("bounding", 2), ("variant", 1)):
            registry = {"a": reg_row("a", pairs=[{"id": "b", "kind": kind}]),
                        "b": reg_row("b", pairs=[{"id": "a", "kind": kind}])}
            self.assertEqual(caselib.independent_count(cases, registry), expected, kind)

    def test_declared_variant_links_below_the_threshold(self):
        cases = [case("a", "completely different words here"), case("b", "nothing shared at all with it")]
        registry = {"a": reg_row("a", pairs=[{"id": "b", "kind": "variant"}]), "b": reg_row("b")}
        self.assertEqual(caselib.independent_count(cases, registry), 1)

    def test_links_to_cases_outside_the_list_are_ignored(self):
        registry = {"a": reg_row("a", pairs=[{"id": "gone", "kind": "variant"}])}
        self.assertEqual(caselib.independent_count([case("a", "x")], registry), 1)

    def test_undeclared_variant_links_only_when_the_text_is_nearly_the_same(self):
        # Ten shared words then a different ending: the pair scores 0.56, like
        # the same report with the fault code in the text or only on a photo.
        text = "halfway through the field the terminal started beeping and the rate"
        photo = case("photo", text + " dropped photo attached", {"photos": ["p11.png"]})
        plain = case("plain", text + " dropped with code P11", {"photos": []})
        (pair,) = caselib.similar_pairs([photo, plain], 0.3)
        self.assertEqual(pair["class"], "variant")
        self.assertLess(pair["score"], caselib.SAME_TEXT)
        self.assertEqual(caselib.independent_count([photo, plain], None), 2)
        same = case("same", photo["input"], {"photos": []})
        self.assertEqual(caselib.independent_count([photo, same], None), 1)

    def test_duplicates_link_at_the_default_threshold(self):
        words = "one two three four five six seven eight nine ten"
        cases = [case("a", words + " eleven twelve"), case("b", words + " other ending")]
        (pair,) = caselib.similar_pairs(cases)
        self.assertEqual(pair["class"], "duplicate")
        self.assertLess(pair["score"], caselib.SAME_TEXT)
        self.assertEqual(caselib.independent_count(cases, None), 1)

    def test_empty(self):
        self.assertEqual(caselib.independent_count([], {}), 0)
        self.assertEqual(caselib.independent_count([case("a", "x")], None), 1)


class Gaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dimensions = caselib.load_dimensions(DIR)
        cls.gaps = caselib.gaps(caselib.load_cases(DIR), caselib.load_registry(DIR), cls.dimensions)

    def test_now(self):
        now = self.gaps["now"]
        self.assertEqual(now["cases"], 9)
        self.assertEqual(now["per_value"], {"expected": {"answer": 7, "abstain": 2},
                                            "evidence": {"manual": 5, "history": 2, "none": 1}})
        (table,) = now["tables"]
        self.assertEqual(table["dimensions"], ["expected", "evidence"])
        # c-two has the list tag [manual, history] and counts in both cells.
        self.assertEqual(table["counts"], {"answer": {"manual": 5, "history": 2, "none": 0},
                                           "abstain": {"manual": 0, "history": 0, "none": 1}})
        self.assertEqual(table["excluded"], [["answer", "none"]])
        self.assertEqual(table["empty"], [["abstain", "manual"], ["abstain", "history"]])
        self.assertEqual(table["single"], [["abstain", "none"]])
        self.assertEqual(now["negative"], {"count": 2, "of": 9, "share": 2 / 9})

    def test_missing_and_unknown_tags_are_reported_not_guessed(self):
        now = self.gaps["now"]
        self.assertEqual(now["missing_tags"], [{"id": "c-prompt", "dimension": "evidence"}])
        self.assertEqual(now["unknown_tags"], [{"id": "c-leak-conflict", "dimension": "evidence", "value": "telepathy"}])

    def test_after_staged_cases_are_confirmed(self):
        after = self.gaps["after"]
        self.assertEqual(self.gaps["staged"], 1)
        self.assertEqual(after["cases"], 10)
        self.assertEqual(after["tables"][0]["counts"]["abstain"]["history"], 1)
        self.assertEqual(after["tables"][0]["empty"], [["abstain", "manual"]])
        self.assertEqual(after["tables"][0]["single"], [["abstain", "history"], ["abstain", "none"]])
        self.assertEqual(after["negative"], {"count": 3, "of": 10, "share": 0.3})

    def test_three_dimensions_give_three_tables(self):
        dimensions = json.loads(json.dumps(self.dimensions))
        dimensions["dimensions"].append({"name": "language", "role": "input", "question": "",
                                         "values": [{"id": "en"}, {"id": "pl"}]})
        cases = [case("a", "x"), case("b", "y"), case("c", "z")]
        registry = {
            "a": reg_row("a", tags={"expected": "answer", "evidence": ["manual", "history"], "language": ["en", "pl"]}),
            "b": reg_row("b", tags={"expected": "answer", "evidence": "none", "language": "en", "mood": "angry"}),
        }
        now = caselib.gaps(cases, registry, dimensions)["now"]
        self.assertEqual([t["dimensions"] for t in now["tables"]],
                         [["expected", "evidence"], ["expected", "language"], ["evidence", "language"]])
        # Entry i of each list is situation i: a is (manual, en) and (history, pl),
        # never the cross product of its values.
        self.assertEqual(now["tables"][2]["counts"], {"manual": {"en": 1, "pl": 0}, "history": {"en": 0, "pl": 1},
                                                      "none": {"en": 1, "pl": 0}})
        # A single value applies to every situation.
        self.assertEqual(now["tables"][0]["counts"]["answer"], {"manual": 1, "history": 1, "none": 1})
        self.assertEqual(now["per_value"]["language"], {"en": 2, "pl": 1})
        # A case in an excluded cell is counted, and the cell is never a gap.
        self.assertEqual(now["tables"][0]["counts"]["answer"]["none"], 1)
        self.assertNotIn(["answer", "none"], now["tables"][0]["single"])
        self.assertEqual(now["tables"][1]["excluded"], [])
        self.assertEqual([m["dimension"] for m in now["missing_tags"] if m["id"] == "c"],
                         ["expected", "evidence", "language"])
        self.assertEqual(now["unknown_tags"], [{"id": "b", "dimension": "mood", "value": None}])

    def test_two_situations_do_not_cover_cells_they_do_not_contain(self):
        dimensions = json.loads(json.dumps(self.dimensions))
        dimensions["excluded"] = []
        registry = {"a": reg_row("a", tags={"expected": ["answer", "abstain"], "evidence": ["manual", "none"]})}
        now = caselib.gaps([case("a", "x")], registry, dimensions)["now"]
        self.assertEqual(now["tables"][0]["counts"], {"answer": {"manual": 1, "history": 0, "none": 0},
                                                      "abstain": {"manual": 0, "history": 0, "none": 1}})
        self.assertIn(["answer", "none"], now["tables"][0]["empty"])
        self.assertIn(["abstain", "manual"], now["tables"][0]["empty"])
        self.assertEqual(now["negative"], {"count": 1, "of": 1, "share": 1.0})

    def test_unknown_value_in_a_list_keeps_the_positions(self):
        registry = {"a": reg_row("a", tags={"expected": ["answer", "abstain"], "evidence": ["rumour", "none"]})}
        now = caselib.gaps([case("a", "x")], registry, self.dimensions)["now"]
        self.assertEqual(now["tables"][0]["counts"], {"answer": {"manual": 0, "history": 0, "none": 0},
                                                      "abstain": {"manual": 0, "history": 0, "none": 1}})
        self.assertEqual(now["unknown_tags"], [{"id": "a", "dimension": "evidence", "value": "rumour"}])

    def test_no_cases(self):
        result = caselib.gaps([], {}, self.dimensions)
        self.assertEqual(result["now"]["negative"], {"count": 0, "of": 0, "share": None})
        self.assertEqual(len(result["now"]["tables"][0]["empty"]), 5)


class Summary(unittest.TestCase):
    def test_fixture_project(self):
        summary = caselib.summary(caselib.load_cases(DIR), caselib.load_registry(DIR))
        self.assertEqual(summary, {
            "cases": 9,
            "staged": 1,
            "by_status": {"existing": 8, "proposed": 1, "confirmed": 1, "rejected": 1},
            "by_origin": {"human": 5, "model": 2, "production": 1, "unknown": 2},
            "unregistered": [],
            "confirmed": 1,
            "confirmed_share": 1 / 9,
            "by_category": {"code": 3, "leak": 2, "noise": 2, "shutdown": 1, "multi": 1},
            "by_category_staged": {"leak": 1},
            "single_categories": ["shutdown", "multi"],
        })

    def test_unregistered_null_category_and_unnamed_confirmer(self):
        cases = [case("a", "x"), case("b", "y"), case("c", "z", category="only")]
        registry = {"b": reg_row("b", status="confirmed", confirmed_by=" ")}
        summary = caselib.summary(cases, registry)
        self.assertEqual(summary["unregistered"], ["a", "c"])
        self.assertEqual(summary["by_status"]["confirmed"], 1)
        self.assertEqual(summary["confirmed"], 0)  # nobody is named, so no person confirmed it
        self.assertEqual(summary["by_category"], {caselib.NO_CATEGORY: 2, "only": 1})
        self.assertEqual(summary["single_categories"], ["only"])

    def test_a_model_name_is_not_counted_as_confirmed(self):
        cases = [case("a", "x"), case("b", "y")]
        registry = {"a": reg_row("a", status="confirmed", confirmed_by="Claude Fable 5.2"),
                    "b": reg_row("b", status="confirmed", confirmed_by="Ada Example")}
        self.assertEqual(caselib.summary(cases, registry)["confirmed"], 1)

    def test_is_person(self):
        for name in ("Claude", "Claude Fable 5.2", "claude-fable-5-2", "GPT-4o", "ChatGPT", "AI assistant",
                     "the model", "Claude (AI)", "claude-code", "ai", " AI ", "gpt4", "Gemini 2", "", "  ", None, "42"):
            self.assertFalse(caselib.is_person(name), name)
        for name in ("Ada Example", "Ai Weiwei", "Zofia Nowak-Żak", "Abbot Lee", "Modelle Jones"):
            self.assertTrue(caselib.is_person(name), name)

    def test_empty(self):
        summary = caselib.summary([], {})
        self.assertEqual((summary["cases"], summary["confirmed_share"], summary["single_categories"]), (0, None, []))


if __name__ == "__main__":
    unittest.main()
