"""Run every tutorial against the in-process server with stand-in models."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from tests.contracts.test_python_client import ClientCase


class Examples(ClientCase):
    def test_mcp(self):
        from examples import first_question, mcp_search
        first_question.run(self.rag)
        found = mcp_search.run(self.client, "new-token", first_question.QUESTION)
        self.assertTrue({"document_id", "version_id", "locator"} <= found[0].keys())
        self.assertEqual(found[0]["display_name"], "harbour.txt")

    def test_python_tutorials_and_folder_example(self):
        from examples import ask_folder, first_question, own_model
        self.assertEqual(first_question.run(self.rag).sources[0].document, "harbour.txt")
        sentence, support = own_model.run(self.rag, lambda passages: "The gate opens at 09:00.")
        self.assertEqual((sentence, support), ("The gate opens at 09:00.", "unsupported"))
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "guide.txt").write_text("The harbour gate opens at 06:30.", encoding="utf-8")
            with patch.object(ask_folder.RagDev, "from_file", return_value=self.rag), \
                    patch.object(sys, "argv", ["ask_folder.py", "unused", folder]), \
                    patch("builtins.input", side_effect=["When does the harbour gate open?", ""]), \
                    patch("builtins.print") as output:
                ask_folder.main()
            self.assertIn("06:30", str(output.call_args_list))
