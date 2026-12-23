# Make it your own

Three things can be changed without touching the kit's code: its settings, the
wishes it gives to the models, and [how files are read and split](extend.md).
Change one at a time, and [test it on your own questions](evaluate.md) before
and after.

## Look a setting up

```sh
./ragdev admin config --explain                 # all of them, by purpose
./ragdev admin config --explain chunk_size      # one: what it does, its value now
```

The [settings reference](settings.md) has the same texts. In a Docker
installation, settings go in `reader.toml`, **below the line `[ragdev]`**, and keys in
`reader.env`. If the setting is there already, change that line. Then run
`./ragdev restart reader worker`. It checks the file first: if something is misspelt
or in the wrong place, it says so and leaves the running server alone.
`./ragdev admin config --check` only checks.

## Tell the models how to answer

`answer_instructions` adds your wishes to the kit's own instructions for writing
answers, in up to 4000 characters:

```toml
# in reader.toml, below the line [ragdev]
answer_instructions = """
Answer in German. Keep it under four sentences.
"SLA" always means the service agreement of 2026.
"""
```

The fixed rules stay above them: an answer uses only the passages found, cites
them, and says so when they do not hold the answer. Each sentence is still checked
against its sources without these wishes, so they cannot make an unsupported
sentence look supported. Remembered answers are not reused after a change.

When the passages do not hold the answer, the text is always one of two fixed English
sentences that begin with "I don't know based on", whatever your instructions say. Your app
should look at `outcome` (`answer.found` in Python), not at the text, and show its own words.

## Tell the fact reader what matters

`facts_instructions` does the same for reading facts, if you turned that on:

```toml
# in reader.toml, below the line [ragdev]
facts_instructions = "Always record which regulation replaces which, with both numbers."
```

It counts for files read from then on. To read every file again, which costs
about one model request for each passage, run `./ragdev admin facts --again`.

## Settings worth trying first

| If | Try |
| --- | --- |
| Answers miss a detail that is in a file | A larger `retrieval_max_evidence` |
| Passages end in the middle of a thought | A larger `chunk_size`, or your own splitter |
| Citations point to too much text | A smaller `chunk_size` |
| Answers are slow | `./ragdev admin query "..."`: `stages_ms` shows which stage takes the time |

A changed `chunk_size` or splitter counts for files uploaded from then on. Upload
the others again under the same names.
