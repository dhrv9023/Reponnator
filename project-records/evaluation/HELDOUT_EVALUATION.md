# Held-out evaluation (Mealie): review, freeze, run once

**Status: not run. Waiting for an independent review of the labels and two replacement questions ([Evaluation gate](#evaluation-gate-held-out-se-pehle)).** No accuracy claim can be made yet.

## 1. Set up the snapshot (once)
From `codeautopsy/`, with a work folder outside the project that will not be cleaned up (about 10 minutes):

```bash
E=~/codeautopsy-eval
git clone --depth 1 --branch v3.33.0 --filter=blob:none --sparse -c core.autocrlf=false -c core.symlinks=false -c core.longpaths=true https://github.com/mealie-recipes/mealie "$E/mealie"
git -C "$E/mealie" sparse-checkout set mealie tests
venv/Scripts/python.exe -m eval.retrieval_benchmark build --dataset eval/datasets/mealie.json --checkout "$E/mealie" --workdir "$E/work"
```
The commit must be `43922816a2b8a06c232a7c290e3f9bf58caa831b`. Nothing in the repository is executed or installed.

## 2. Review (independent aur blind)

Status aur poore steps neeche "Evaluation gate" me hain. Reviewer ko sirf `eval/review/blind_v2/` ki do cheezein
jaati hain: `READ_ME_FIRST.md` aur `REVIEW.md`. `mealie_label_review_v2*.md` wali files **mat bhejo**: unme label
author ke flags aur experiment ki baatein hain.

**How to review one question**
1. Read the question first and decide what evidence a correct answer needs.
2. Compare that with the proposed answer. Check every claim in it against the source, not against search results.
3. Open each referenced line at the pinned commit. The line must be inside the named function or class and must
   itself show what the reason claims.
4. Look for evidence that is missing: the caller, the registration, the setting.
5. Write the verdict and notes. If you are unsure, do not approve.

Exact lines matter because a chunk gets credit only when it holds the referenced line. Two labels in v1 (m16,
m23) had an anchor whose first occurrence was in a different function: the label looked right and pointed at the
wrong code.

```bash
# Blind package (sirf tab dobara banao jab labels badlein; purani file overwrite nahi hoti)
venv/Scripts/python.exe -m eval.label_review package --dataset eval/datasets/mealie.json --checkout ~/codeautopsy-eval/mealie --chunks ~/codeautopsy-eval/work/repos/mealie-recipes__mealie/chunks/chunks.jsonl --blind --withhold m38 --out <new file>
# Reviewer ki bhari hui file record karna (ye dataset me likhta hai)
venv/Scripts/python.exe -m eval.label_review record --dataset eval/datasets/mealie.json --review <filled REVIEW.md> --reviewer "Reviewer name" --independent
venv/Scripts/python.exe -m eval.dataset_audit --dataset eval/datasets/mealie.json --checkout ~/codeautopsy-eval/mealie --chunks ~/codeautopsy-eval/work/repos/mealie-recipes__mealie/chunks/chunks.jsonl
```
`dataset_audit` sirf check karta hai, retrieve kabhi nahi.

## 3. Freeze, then run
```bash
venv/Scripts/python.exe -m eval.heldout check  --dataset eval/datasets/mealie.json --checkout ~/codeautopsy-eval/mealie --workdir ~/codeautopsy-eval/work
venv/Scripts/python.exe -m eval.heldout freeze --dataset eval/datasets/mealie.json --checkout ~/codeautopsy-eval/mealie --workdir ~/codeautopsy-eval/work
venv/Scripts/python.exe -m eval.heldout run    --dataset eval/datasets/mealie.json --checkout ~/codeautopsy-eval/mealie --workdir ~/codeautopsy-eval/work
```
`run` writes `eval/results/heldout_mealie-3.33.0-v2.json` and `.md`.

**Frozen:** questions and labels, snapshot, indexed content, parser, chunker, embedding model, tokenizer version,
configurations and settings, retrieval and evaluation code, library versions.

**Configurations:** semantic, BM25 (old and new tokenizer), hybrid RRF (old and new), default (old and new), and
default with reranker. **Metrics:** Recall@5, Recall@10, Precision@5, MRR, nDCG@5, latency, every question's
ranking, and why each missed reference was missed.

**Refuses** when: a label is not cleared, review metadata is missing, questions changed after the review, the
snapshot identity is missing or differs, development and held-out share a question, anything frozen changed, the
set already ran, the result file exists, or a fixture question has no replacement.

The guard is against mistakes, not against someone determined to edit the files. Commit the freeze file before
running if you want a tamper-evident record.

## Rules
Report the result as it comes out, failures included. Do not change any setting because of it; a later change
needs new held-out questions.

## Dataset quality findings (label author, not an independent review)

**v2 corrections.** m04, m10, m13, m16, m18, m20, m21, m23, m29, m36, m38, m39, m40, m43, m44, m45 were changed
after an advisory AI review and checked against the pinned source. No human has approved them. The Step 1
development numbers were measured on the v1 labels.

**Evidence classes.** A retrieved chunk is scored against each reference as one of:

| Class | Meaning | Counts in |
|---|---|---|
| `exact_source` | The whole referenced line is in the chunk's text and inside its line range | Recall, MRR, nDCG, Precision |
| `summary_supported` | A class or file summary of the referenced class or file that carries its docstring | A separate summary metric |
| `metadata_only` | File and symbol match, but the text does not support the label | Nothing |
| `no_match` | Anything else | Nothing |

**Coverage with structure chunks** (index of 9,948 chunks). Module-level statements and class fields are now chunked
(`chunking/structure.py`). An exact chunk exists for 44 of 46 development references and 49 of 50 held-out
references, so the best possible mean recall is 0.964 and 0.977 (it was 0.877 and 0.903 on the previous index under
the same rule). The three without one cite a `class` declaration line, which only a summary restates.

**Stale flags.** The dataset still marks seven references `not_indexed`; those flags describe the old index, and all
seven lines are indexed now (`dataset_audit` lists each one). The labels were not edited. The package built with
`--chunks` marks only the three references no chunk holds (m05, m08, m31).

**Evidence shared across splits** (22 answerable held-out questions):

| Level | Held-out questions affected | Which |
|---|---|---|
| Same chunk | 5 | m04 (dev m17), m08 (m23), m14 (m13, m19), m20 (m15), m36 (m29) |
| Same symbol | 4 | the first four above |
| Same file | 15 | m04 m08 m10 m12 m14 m18 m20 m24 m26 m28 m30 m34 m36 m38 m44 |

m36 and m29 share a chunk because two neighbouring settings fields are now one chunk; they cite different lines.
Sharing a file is not sharing a chunk, and is expected in a repository this size. The primary held-out score keeps
all questions; the result file also gives the score without the four that share a symbol. None is removed.

**Confidential items.** Anything in the dataset that could be a security problem in the upstream project stays in the
local dataset and review files. Do not describe it here or anywhere public, and check those files before pushing.

**Other notes**
- 49 questions, 11 categories, 25 development and 24 held-out; 1–3 per split per category, too few for
  per-category rates.
- No duplicate question wording.
- All six exact-symbol questions, and now m40, spell an identifier. That flatters a tokenizer written first;
  report them separately from natural-language questions.
- The four unanswerable questions have no references; a search of the indexed files found no payment, Celery or
  Redis, GraphQL or two-factor code. The frontend is not in the snapshot.

## Evaluation gate: held-out se pehle

**Held-out retrieval abhi tak nahi chala. Koi freeze nahi hai. Koi bhi label human-reviewed nahi hai.**

### m36 aur m38 fixture hain
Dono structural indexing banate waqt fixture ki tarah use hue, to ab wo independent test nahi hain. Dataset nahi
badla (ids, labels, `split: heldout` waise hi). List `eval/fixtures.py` me hai, repository ke naam se, taaki naya
dataset version inhe chupke se wapas na la sake. Tooling ab:

| Jagah | Behaviour |
|---|---|
| Held-out questions aur recall (`heldout run`) | Fixtures bahar: 22 questions, 20 answerable |
| `dataset_audit` overlap | Fixtures development side par ginte hain |
| Freeze | Mana, jab tak dono ka `replaced_by` kisi naye held-out question ko na dikhaye |
| Dev benchmark | Pehle jaisa 23 answerable; baseline se compare ho sakta hai |

20 independent answerable me se 4 ka ek chunk development ke saath shared hai: m04, m08, m14, m20.

### Review workflow (order me)
1. **Blind review.** Aisa insaan jisne labels nahi likhe aur results nahi dekhe (project owner ne dekhe hain, to wo
   nahi). Har reference par `Reference check`, har question par `Verdict` aur `Notes`.
2. **m38.** Blind file me sirf id aur hash hai. Owner decide kare kise private review dena hai, aur unka verdict usi
   file ki m38 line me aaye. Private copy `--withhold` hata kar project ke bahar banao.
3. **Do naye sawaal.** `blind_v2/REPLACEMENT_QUESTIONS.md` wala author. Phir ek doosra insaan unhe review kare.
4. **Naya dataset version.** Sudhaar aur do naye sawaal jodo, `eval/fixtures.py` me `replaced_by` bharo, blind package
   dobara banao. `--blind` `--previous` nahi leta (usse purane AI verdicts aa sakte hain): jin questions ka `Label hash`
   same hai, unke verdict reviewer ki file se haath se copy karo, baaki dobara review karao.
5. **`record`.** Har question ka clearing verdict chahiye (`Approved`, ya bina reference wale par `Unanswerable`).
6. **Config faisla, ek baar.** `BM25_REJOIN_DOUBLED_STEMS` on karna ho to dhyaan do: benchmark ka `default` config
   tokenizer khud chunta hai, env flag use nahi padhta. Held-out `CONFIGS` me `default_rejoin` bhi jodna padega.
7. **`check`, `freeze`, phir `run` ek hi baar.**

`Reference check` record me save nahi hota (schema sirf `Verdict` aur `Notes` rakhta hai), isliye bhari hui file
sambhal kar rakho. `record` ye check nahi karta ki `Approved` aur per-reference check aapas me match karte hain.

### Exact support aur summary support
**Exact** = referenced line indexed chunk ke text me hai. **Summary** = class/file summary claim samjhati hai par line
usme nahi. Summary ko kabhi exact mat maano. Blind package me 88 references exact line, 2 summary only, 1 dono nahi
(m38 ko chhod kar). Ye index ki jaankari hai, search result nahi.
