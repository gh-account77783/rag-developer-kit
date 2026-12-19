"""Upload one file and ask a question scoped to that file."""
import sys

from rag_developer_kit_client import RagDev

QUESTION = "When does the harbour gate open?"


def run(rag):
    guide = rag.upload(b"The harbour gate opens at 06:30 every day.", "harbour.txt")
    return rag.ask(QUESTION, documents=[guide.id])


if __name__ == "__main__":
    with RagDev.from_file(sys.argv[1]) as client:
        answer = run(client)
        if not answer.found:
            sys.exit("No supporting passage was found.")
        for sentence in answer.sentences:
            print(sentence.support, sentence.text)
            for source in sentence.sources:
                print(source.document, source.version_id, source.locator, source.excerpt)
