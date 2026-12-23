"""Testing answers with one's own questions."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from rag_developer_kit import cli
from rag_developer_kit.errors import EvaluationError, ProviderUnavailableError
from rag_developer_kit.evaluation import Question, QuestionTest, describe, read_questions
from rag_developer_kit.providers import ExtractiveProvider
from tests.support.application import make_app

QUESTIONS = b"""\xef\xbb\xbfQuestion,Answer,Files,Place,Notes
What is the launch code?,CERULEAN,codes.txt,line 1,ours
What is the launch code of the red ship?,VERMILION,codes.txt;ships.txt,,
What is the tide tomorrow?,Don\xe2\x80\x99t know,,,
"""


class Judging(ExtractiveProvider):
    def __init__(self):
        super().__init__()
        self.judged = []

    def same_answer(self, question, expected, given):
        self.judged.append(question)
        return expected.casefold() in given.casefold()


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.judge = Judging()
        self.app = make_app(self.root, provider=self.judge)
        self.addCleanup(self.app.close)
        path = self.root / "codes.txt"
        path.write_text("A synthetic source contains the launch code CERULEAN.", encoding="utf-8")
        self.app.jobs.run_job(self.app.ingestion.prepare_import(path).job.job_id)

    def run_test(self, questions=None, **options):
        return QuestionTest(self.app, **options).run(questions or read_questions(QUESTIONS), lambda *_: None)

    def command(self, *arguments):
        output, said = io.StringIO(), io.StringIO()
        with patch.object(cli, "RagDevApplication") as application, redirect_stdout(output), redirect_stderr(said):
            application.return_value.__enter__.return_value = self.app
            try:
                cli.main(["--data-dir", str(self.root), "evaluate", *map(str, arguments)])
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue(), said.getvalue()

    def test_the_file_is_read_as_spreadsheets_write_it(self):
        first, second, third = read_questions(QUESTIONS)
        self.assertEqual(first, Question("What is the launch code?", "CERULEAN", (("codes.txt", "line 1"),)))
        self.assertEqual(second.sources, (("codes.txt", ""), ("ships.txt", "")))
        self.assertEqual(third.sources, ())
        self.assertEqual(read_questions(b"question;answer\nWhen, and where?;Now\n"), [Question("When, and where?", "Now")])
        for raw, message in ((b"question\nWhat?\n", "must name the columns"), (b"question,answer\n", "between 1 and"),
                             (b"\xff\xfe", "UTF-8"), (b"question,files,place\nWhat?,a;b;c,x;y\n", "Line 2")):
            with self.subTest(raw=raw), self.assertRaisesRegex(EvaluationError, message):
                read_questions(raw)

    def test_search_and_answer_are_judged_apart(self):
        report = self.run_test()
        first, second, third = report["questions"]
        self.assertEqual((first["found"], first["verdict"]), (True, "correct"))
        self.assertEqual((second["found"], second["missing"], second["verdict"]), (False, ["ships.txt"], "wrong"))
        self.assertEqual(report["summary"]["found"], {"yes": 1, "of": 2})
        self.assertEqual(report["summary"]["found_and_correct"], {"yes": 1, "of": 2})
        self.assertNotIn("found", third)
        self.assertNotIn(third["question"], self.judge.judged)  # An expected "don't know" needs no judge.
        self.assertEqual(third["verdict"], "correct" if "don't know" in third["answer"] else "wrong")

    def test_a_place_is_matched_whole(self):
        report = self.run_test([Question("What is the launch code?", "", (("codes.txt", "line 11"),))])
        self.assertFalse(report["questions"][0]["found"])
        self.assertEqual(report["summary"]["answers"]["not judged"], 1)

    def test_a_judge_that_fails_judges_nothing_and_many_failures_stop_the_test(self):
        with patch.object(self.judge, "same_answer", side_effect=ProviderUnavailableError("down")):
            self.assertEqual(self.run_test()["questions"][0]["verdict"], "not judged")
        with patch.object(self.app.answers.provider, "answer", side_effect=ProviderUnavailableError("down")) as asked:
            with self.assertRaisesRegex(EvaluationError, "five failures in a row"):
                self.run_test([Question("What is the launch code?", "CERULEAN")] * 9)
        self.assertEqual(asked.call_count, 5)

    def test_the_command_asks_first_reports_and_compares(self):
        questions, report = self.root / "questions.csv", self.root / "report.json"
        questions.write_bytes(QUESTIONS)
        for terminal, typed, wanted in ((False, "y", 2), (True, "n", 0)):  # Without a terminal it never waits for a reply.
            with patch.object(cli.sys, "stdin", SimpleNamespace(isatty=lambda: terminal)), \
                    patch("builtins.input", return_value=typed) as asked:
                code, output, said = self.command(questions, "--report", report)
            self.assertEqual((code, output, report.exists(), asked.called), (wanted, "", False, terminal))
            self.assertIn("about 5 calls", said)
        self.assertEqual(self.judge.judged, [])
        code, output, _ = self.command(questions, "--report", report, "--yes")
        self.assertEqual(code, 0)
        self.assertRegex(output, r"Evidence found\s+1 of 2 \(50%\)")
        code, output, said = self.command(questions, "--report", "-", "--yes")
        self.assertEqual(json.loads(output)["summary"]["questions"], 3)
        self.assertIn("Evidence found", said)
        self.assertEqual(self.command(questions, "--report", report, "--yes")[0], 2)  # An old report is never replaced.
        code, output, said = self.command(questions, "--search-only", "--compare", report)
        self.assertEqual(code, 0, said)
        self.assertIn("without calls", said)

    def test_a_comparison_names_what_changed(self):
        before = self.run_test()
        after = json.loads(json.dumps(before))
        after["questions"][0].update(found=False, verdict="wrong")
        after["questions"][1].update(found=True)
        after["setup"]["chunk_size"] = 500
        text = describe(after, before)
        self.assertIn("No longer correct:\n  What is the launch code?", text)
        self.assertIn("Now found:\n  What is the launch code of the red ship?", text)
        self.assertIn("Setting chunk_size: 180 before, 500 now", text)
        with self.assertRaises(EvaluationError):
            describe(after, {"other": 1})


    def test_it_says_what_is_searched_and_what_the_numbers_cannot_show(self):
        questions = self.root / "questions.csv"
        questions.write_bytes(QUESTIONS)
        code, output, said = self.command(questions, "--yes")
        self.assertEqual(code, 0)
        self.assertRegex(said, r"Searching 1 file in 1 collection: ")
        self.assertIn("Not in the library: ships.txt", said)
        self.assertIn("most of the library", output)
        report = self.run_test()
        self.assertEqual((report["searched"]["files"], report["searched"]["passages"]), (1, 1))
        report["searched"]["passages"] = 500
        self.assertNotIn("most of the library", describe(report))
        del report["searched"]  # A report of 0.3.0 can still be compared.
        self.assertIn("before", describe(self.run_test(), report))


if __name__ == "__main__":
    unittest.main()
