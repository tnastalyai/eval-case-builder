"""Tests for check.py: copy a fixture project, break one thing, run the command."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECK = ROOT / "skills" / "eval-case-builder" / "scripts" / "check.py"
# check_project is fixtures/project with the one unknown tag value corrected,
# so that check.py passes on it. fixtures/project is pinned by test_caselib.py.
CLEAN = ROOT / "tests" / "fixtures" / "check_project"
ORIGINAL = ROOT / "tests" / "fixtures" / "project"

TWO = "Two problems at once: the thermostat resets itself at night, and last winter the same valve was replaced twice"
PROMPT_EXAMPLE = "The boiler shuts down after ten minutes of heating and shows a flashing red light on the front panel"


class CheckTest(unittest.TestCase):
    """Gives each test its own copy of the clean fixture project."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "project"
        shutil.copytree(CLEAN, self.project, ignore=shutil.ignore_patterns("__pycache__"))
        self.dir = self.project / ".eval-cases"

    def run_check(self, *args, dir=None):
        done = subprocess.run(
            [sys.executable, str(CHECK), str(dir or self.dir), *args],
            capture_output=True, text=True, encoding="utf-8",
        )
        return done.returncode, done.stdout + done.stderr

    def rows(self):
        text = (self.dir / "registry.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def write_rows(self, rows):
        text = "".join(json.dumps(row) + "\n" for row in rows)
        (self.dir / "registry.jsonl").write_text(text, encoding="utf-8")

    def edit_row(self, id, **changes):
        rows = self.rows()
        next(row for row in rows if row["id"] == id).update(changes)
        self.write_rows(rows)

    def stage(self, id, report, status="ok", **row):
        """Add a staged case file and a complete proposed registry row."""
        case = {"id": id, "report": report, "model": None, "status": status,
                "category": "multi", "expected_note": "note"}
        path = self.dir / "staging" / "cases" / f"{id}.json"
        path.write_text(json.dumps(case), encoding="utf-8")
        new = {"id": id, "status": "proposed", "origin": "model",
               "tags": {"expected": "answer", "evidence": "manual"},
               "expected_source": "manual p.30: 'resets at night'"}
        new.update(row)
        self.write_rows(self.rows() + [new])

    def assert_fails(self, *needles, args=()):
        code, output = self.run_check(*args)
        self.assertEqual(code, 1, output)
        for needle in needles:
            self.assertIn(needle, output)
        return output


class Passing(CheckTest):
    def test_clean_fixture(self):
        code, output = self.run_check()
        self.assertEqual((code, output), (0, "check.py: OK\n"))

    def test_clean_fixture_with_prompt(self):
        # c-prompt repeats the prompt example, but it is not staged.
        code, output = self.run_check("--prompt", str(self.project / "prompts" / "triage.txt"))
        self.assertEqual((code, output), (0, "check.py: OK\n"))

    def test_without_dimensions_tags_are_not_checked(self):
        (self.dir / "dimensions.json").unlink()
        self.edit_row("c-two", tags={"anything": "goes"})
        self.assertEqual(self.run_check()[0], 0)

    def test_original_fixture_has_exactly_one_problem(self):
        code, output = self.run_check(dir=ORIGINAL / ".eval-cases")
        self.assertEqual(code, 1)
        self.assertIn("check.py: 1 problem\n", output)
        self.assertIn("c-leak-conflict", output)
        self.assertIn("telepathy", output)


class RegistryRows(CheckTest):
    def test_case_without_registry_row(self):
        self.write_rows([row for row in self.rows() if row["id"] != "c-two"])
        output = self.assert_fails("c-two: case has no row")
        self.assertIn("1 problem\n", output)

    def test_row_for_a_missing_case(self):
        (self.project / "cases" / "c-two.json").unlink()
        self.assert_fails("c-two: registry row points at a case that does not exist")

    def test_rejected_row_needs_no_case(self):
        self.assertNotIn("x-rejected", self.run_check()[1])

    def test_unknown_tag_value(self):
        self.edit_row("c-two", tags={"expected": "answer", "evidence": "telepathy"})
        self.assert_fails("c-two", "evidence='telepathy'")

    def test_unknown_dimension(self):
        self.edit_row("c-two", tags={"expected": "answer", "evidence": "manual", "mood": "bad"})
        self.assert_fails("c-two", "'mood'")

    def test_confirmed_without_source(self):
        self.edit_row("c-leak", expected_source=None)
        output = self.assert_fails("c-leak: status 'confirmed' without expected_source")
        self.assertNotIn("confirmed_by,", output)

    def test_confirmed_without_confirmer_and_date(self):
        self.edit_row("c-leak", confirmed_by="  ", confirmed_on=None)
        self.assert_fails("c-leak: status 'confirmed' without confirmed_by, confirmed_on")

    def test_confirmed_by_a_model(self):
        for name in ("Claude", "MODEL", " assistant ", "ai", "Agent", "GPT", "llm", "bot",
                     "Claude Fable 5.2", "claude-fable-5-2", "GPT-4o", "ChatGPT", "AI assistant",
                     "the model", "Claude (AI)", "claude-code"):
            with self.subTest(name=name):
                self.edit_row("c-leak", confirmed_by=name)
                self.assert_fails("c-leak: confirmed_by is", "only a person confirms")

    def test_a_person_whose_name_contains_a_reserved_word(self):
        self.edit_row("c-leak", confirmed_by="Ai Weiwei")
        self.assertEqual(self.run_check()[0], 0)

    def test_confirmed_on_is_not_a_date(self):
        for value in ("next week", "29.11.2026", "2026-13-01", "20261129"):
            with self.subTest(value=value):
                self.edit_row("c-leak", confirmed_on=value)
                self.assert_fails(f"c-leak: confirmed_on is {value!r}")

    def test_proposed_case_in_the_real_set(self):
        self.edit_row("c-two", status="proposed", expected_source="manual p.30")
        output = self.assert_fails("c-two: proposed case is in the real set")
        self.assertIn("1 problem\n", output)

    def test_staged_case_moved_without_confirming(self):
        shutil.move(self.dir / "staging" / "cases" / "s-history-abstain.json", self.project / "cases")
        self.assert_fails("s-history-abstain: proposed case is in the real set")

    def test_rejected_case_that_still_has_a_file(self):
        self.edit_row("c-two", status="rejected")
        output = self.assert_fails("c-two: rejected case still has a file")
        self.assertIn("1 problem\n", output)

    def test_proposed_case_without_tags(self):
        self.edit_row("s-history-abstain", tags={"expected": "abstain"})
        output = self.assert_fails("s-history-abstain: proposed case has no tag for 'evidence'")
        self.assertIn("1 problem\n", output)
        self.edit_row("s-history-abstain", tags={})
        self.assert_fails("check.py: 2 problems", "no tag for 'expected'")

    def test_confirmed_case_without_tags(self):
        self.edit_row("c-leak", tags={"expected": "answer"})
        self.assert_fails("c-leak: confirmed case has no tag for 'evidence'")

    def test_existing_case_may_stay_untagged(self):
        self.edit_row("c-two", tags={})
        self.assertEqual(self.run_check()[0], 0)

    def test_dimensions_nobody_approved(self):
        path = self.dir / "dimensions.json"
        for change in (lambda d: d.pop("approved_by"), lambda d: d.update(approved_by=" ")):
            dimensions = json.loads(path.read_text(encoding="utf-8"))
            change(dimensions)
            path.write_text(json.dumps(dimensions), encoding="utf-8")
            output = self.assert_fails("dimensions.json: approved_by is empty")
            self.assertIn("1 problem\n", output)

    def test_staged_case_with_status_existing(self):
        self.edit_row("s-history-abstain", status="existing")
        self.assert_fails("s-history-abstain: staged case has status 'existing'")

    def test_proposed_case_without_source(self):
        self.edit_row("s-history-abstain", expected_source="")
        self.assert_fails("s-history-abstain: proposed case has no expected_source")


class Pairs(CheckTest):
    def test_one_sided_pair(self):
        self.edit_row("c-noise-nomanual", pairs=[])
        output = self.assert_fails("c-noise: bounding pair with 'c-noise-nomanual' is not recorded")
        self.assertIn("1 problem\n", output)

    def test_mismatched_kind_is_reported_once(self):
        self.edit_row("c-noise-nomanual", pairs=[{"id": "c-noise", "kind": "variant"}])
        output = self.assert_fails("c-noise: pair with 'c-noise-nomanual' is 'bounding' here and 'variant'")
        self.assertEqual(output.count(" here and "), 1)

    def test_bounding_pair_with_the_same_expected_result(self):
        # Declaring a copy "bounding" must not switch the duplicate gate off.
        self.stage("s-copy", TWO, pairs=[{"id": "c-two", "kind": "bounding"}])
        self.edit_row("c-two", pairs=[{"id": "s-copy", "kind": "bounding"}])
        output = self.assert_fails("bounding pair with", "has the same expected fields")
        self.assertIn("1 problem\n", output)

    def test_variant_pair_with_the_same_input_fields(self):
        self.edit_row("c-a12", pairs=[{"id": "c-a12-copy", "kind": "variant"}, {"id": "c-a12-model", "kind": "variant"}])
        self.edit_row("c-a12-copy", pairs=[{"id": "c-a12", "kind": "variant"}])
        output = self.assert_fails("variant pair with", "has the same input fields")
        self.assertIn("1 problem\n", output)

    def test_pair_with_a_missing_case(self):
        self.edit_row("c-two", pairs=[{"id": "c-gone", "kind": "bounding"}])
        self.assert_fails("c-two: pair points at 'c-gone'")

    def test_pair_with_a_rejected_case(self):
        self.edit_row("c-two", pairs=[{"id": "x-rejected", "kind": "bounding"}])
        self.assert_fails("c-two: pair points at 'x-rejected'")

    def test_pair_with_a_case_that_has_no_row(self):
        self.write_rows([row for row in self.rows() if row["id"] != "c-a12-model"])
        self.assert_fails("c-a12-model: case has no row", "c-a12: variant pair with 'c-a12-model' is not recorded")


class StagedCopies(CheckTest):
    def test_staged_duplicate(self):
        self.stage("s-copy", TWO)
        output = self.assert_fails("s-copy: staged case is a duplicate of 'c-two'")
        self.assertIn("1 problem\n", output)

    def test_staged_conflict(self):
        self.stage("s-clash", TWO, status="no_data")
        self.assert_fails("s-clash: staged case conflicts with 'c-two'")

    def test_declared_pair_is_not_a_duplicate(self):
        self.stage("s-pair", TWO, status="no_data", pairs=[{"id": "c-two", "kind": "bounding"}])
        self.edit_row("c-two", pairs=[{"id": "s-pair", "kind": "bounding"}])
        self.assertEqual(self.run_check()[0], 0)

    def test_staged_prompt_reuse(self):
        (self.project / "cases" / "c-prompt.json").unlink()
        self.write_rows([row for row in self.rows() if row["id"] != "c-prompt"])
        self.stage("s-prompt", PROMPT_EXAMPLE)
        prompt = str(self.project / "prompts" / "triage.txt")
        self.assert_fails("s-prompt: staged case repeats", "triage.txt", args=("--prompt", prompt))
        self.assertEqual(self.run_check()[0], 0)  # not detectable without --prompt


class Adapter(CheckTest):
    def test_adapter_check_failing(self):
        adapter = self.dir / "adapter.py"
        text = adapter.read_text(encoding="utf-8").replace(
            'elif command != "check":',
            'elif command == "check":\n'
            '    print("s-history-abstain: unknown key \'colour\'")\n'
            '    sys.exit("loader rejected 1 case")\n'
            'else:')
        adapter.write_text(text, encoding="utf-8")
        self.assert_fails("adapter.py check exited with code 1",
                          "s-history-abstain: unknown key 'colour'", "loader rejected 1 case")


class Several(CheckTest):
    def test_two_problems_are_both_reported(self):
        self.edit_row("c-leak", confirmed_by="Claude")
        self.edit_row("s-history-abstain", expected_source=None)
        self.assert_fails("check.py: 2 problems", "c-leak: confirmed_by",
                          "s-history-abstain: proposed case has no expected_source")


class MalformedInput(CheckTest):
    def test_broken_registry_is_one_line(self):
        (self.dir / "registry.jsonl").write_text("{not json\n", encoding="utf-8")
        code, output = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertIn("registry.jsonl line 1", output)

    def test_missing_prompt_file(self):
        code, output = self.run_check("--prompt", str(self.project / "prompts" / "none.txt"))
        self.assertEqual(code, 1)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertIn("none.txt", output)

    def test_registry_or_dimensions_that_are_not_utf8(self):
        for name in ("dimensions.json", "registry.jsonl"):
            with (self.dir / name).open("ab") as file:
                file.write(b"\xff\xfe")
            code, output = self.run_check()
            self.assertEqual(code, 1)
            self.assertEqual(len(output.splitlines()), 1, output)
            self.assertIn(f"{name} is not UTF-8", output)

    def test_prompt_file_that_is_not_utf8(self):
        prompt = self.project / "prompts" / "binary.txt"
        prompt.write_bytes(b"\xff\xfe")
        code, output = self.run_check("--prompt", str(prompt))
        self.assertEqual(code, 1)
        self.assertEqual(len(output.splitlines()), 1)
        self.assertIn("not UTF-8", output)


if __name__ == "__main__":
    unittest.main()
