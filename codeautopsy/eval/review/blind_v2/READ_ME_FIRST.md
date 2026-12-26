# Label review: instructions for the independent reviewer

You are checking whether a set of questions about the Mealie source code have correct answers and references.
Your decision is the record. Nothing in the file has been approved.

## Who can do this
Someone who did not write these labels and has not seen any search or evaluation result for them. If you have seen
either, say so and stop.

## What you need
1. `REVIEW.md` (sent with this note).
2. The source at the exact commit:

       git clone --depth 1 --branch v3.33.0 https://github.com/mealie-recipes/mealie
       git -C mealie rev-parse HEAD     # must print 43922816a2b8a06c232a7c290e3f9bf58caa831b

Work only from these two. Do not ask for, or open, other files from the project that sent you this. Nothing in the
repository needs to be installed or run.

## What to do
Follow "How to review" at the top of `REVIEW.md`. There are 49 questions; one is marked as not included and needs
nothing from you. Send back the same file with your entries filled in. "Ambiguous" is a valid answer: do not guess.
