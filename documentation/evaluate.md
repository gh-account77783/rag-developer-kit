# Test answers with your own questions

A setting or a model that helps one library can hurt another. Write down
questions whose answers you know, and measure.

## Write the questions

Save a CSV file in UTF-8. Only `question` is always needed, with `answer`,
`files` or both:

```text
question,answer,files,place
When does the harbour gate open?,06:30,harbour.txt,line 1
Who may enter after closing?,The harbour master and the pilots,harbour.txt;rules.pdf,line 4;page 2
What does a berth cost in 2031?,don't know,,
```

- `answer` is what a correct answer must say, in any wording. Write `don't know`
  for a question that your files do not answer.
- `files` names every file needed, with `;` between them. `place` narrows each one
  to the place a citation shows. Fill these in from the original files, never from
  what the kit found, or the search only confirms itself.
- Other columns, such as notes, are ignored.

Thirty questions show a large difference. For a small one you need hundreds.

## Run the test

```sh
install -m 644 questions.csv "$HOME/ragdev/imports/"
cd "$HOME/ragdev"
./ragdev admin evaluate /imports/questions.csv --yes --report - > before.json
```

`install -m 644` copies the file so that the kit's own user may read it.

It searches the shared files **and those of every app**, and says so at the start, with the
id of each collection. `--collection ID` searches one alone, as that app would. It also
names files in your questions that are not in the library.

Without `--yes` it first says how many model calls it needs and asks. A hosted
service may charge for them. `--search-only` judges the search alone and calls no
answering model.

```text
Evidence found                      26 of 30 (87%)
Answers correct                     24 of 32 (75%)
  wrong                             3
  don't know                        5
  not judged or failed              0
Found and correct                   22 of 30 (73%)
Unsupported sentences               2
Seconds, usual and slowest          6.1 and 14.8
Model calls, answering and judging  71 and 29
Tokens, where counted               148211
```

- **Evidence found:** every file and place you named was among the passages given to
  the model. If this is low, work on the search: settings, splitter, embedding model.
  In a library of a few files most passages reach the model anyway, so the number is high
  whatever you change. The report says so when that is the case.
- **Answers correct:** judged against your answer by the checking model, or by the
  answering model if there is none. Judges make mistakes, so read some verdicts in
  the report yourself.
- **Found and correct:** the strictest number. A right answer without the evidence may
  come from the model's memory.

The report holds every answer, its passages and what each question cost. It also
holds text from your files, so keep it private.

## Compare two settings

Change one thing, restart, and give the earlier report:

```sh
install -m 644 before.json imports/
./ragdev admin evaluate /imports/questions.csv --yes --compare /imports/before.json --report - > after.json
```

It prints both results side by side, the settings that differ, and each question
that became right or wrong. Models vary a little by themselves: run the same test
twice before you believe a difference of one or two questions.
