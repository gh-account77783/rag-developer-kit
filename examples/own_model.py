"""Run after first_question.py. Replace the extractive function with your own generator."""
import sys

from rag_developer_kit_client import RagDev


def run(rag, generate):
    question = "When does the harbour gate open?"
    passages = rag.search(question, limit=3)
    if not passages:
        raise LookupError("No evidence found. Upload the harbour guide first.")
    sentence = generate(passages)
    sources = {f"p{i}": p.text for i, p in enumerate(passages)}
    return rag.verify([sentence], sources, question=question)[0]


if __name__ == "__main__":
    with RagDev.from_file(sys.argv[1]) as client:
        text, support = run(client, lambda results: results[0].text.splitlines()[0])
        print(support, text)
