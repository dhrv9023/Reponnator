# Two new questions: instructions for the question author

Two questions have to be replaced. Write two new ones about Mealie, from the source code only.

## Who can do this
Someone who has not seen any search or evaluation result for this project. You also cannot be the person who reviews
your own two questions, so a second person must review them.

## The source
Mealie `v3.33.0`, commit `43922816a2b8a06c232a7c290e3f9bf58caa831b`, folders `mealie/` and `tests/`.

## Each question
- Category `configuration`: how a setting or wiring choice changes what the application does.
- Answerable from the source, in your own words, without copying identifier names into the question where you can
  avoid it.
- Do not cite `mealie/app.py` or `mealie/core/settings/settings.py`.
- Three to five references is typical. For each, one source line that itself shows the claim.

Do not search for the question with any tool from this project. Plain reading, and your editor's text search, are fine.

## Send back, for each question
- `question`
- `expected`: the answer
- per reference: `file`, `symbol` (function or `Class.method`, empty for module-level code), `anchor` (text copied
  from the line, which must be its first occurrence in the file), `grade` (2 answers, 1 supports), `reason`

The project owner checks that your references do not reuse code from the development questions, and may ask for another.
