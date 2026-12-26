# Engineering decision summary: answer correctness

Date: 2026-12-26. For the owner of the project. Evidence: [forensic audit](ANSWER_CORRECTNESS_FORENSIC_AUDIT.md), [experiments](ANSWER_QUALITY_EXPERIMENT_PLAN.md), [results](ANSWER_QUALITY_RESULTS.md), [open issues](../../docs/REMAINING_CORRECTNESS_ISSUES.md).

## Decision in short

Use `phi4-mini` as the local model. Keep the code changes, because they make answers repeatable and searches quicker, not because they make answers more often right. Do not add larger building blocks. Show the project as a tool that finds the place in the code and explains it with known limits: **30 of 45 answers about unseen repositories are fully right**.

## What was wrong, and the most important cause

The deciding code usually reached the model. The model then misread a condition, a default or a "not". **The most important cause is the reading ability of `qwen2.5:3b`.** Behind it come evidence that changed between runs, refusals of questions that the code does answer, and weak search for questions that name no code.

## What was fixed, and what it brought

| Change | Measured effect |
|---|---|
| Other local model | right answers on the last unseen set: 24 to 30 of 45 |
| Evidence in a fixed order | the same question gets the same evidence after a restart |
| Invented code sample switched off | about 2 s less for each question that used it |
| Five sorted sources instead of about ten | same chance that the deciding code is among them, half as much to read |
| Guard warns instead of replacing | 15 of 17 removed answers visible again, 12 of them right or partly right |

## What did not improve

- **Accuracy with the old model on new repositories:** 80 right before, 81 after, of 144.
- Follow-up questions.
- The guard still does not separate right from wrong reliably.
- An early gain of eight answers on the development questions did not hold on new repositories. Without sealed questions it would have been reported as a success.

## Docker

Both images were built and started from the project's compose file on 2026-12-26, with test names, other ports and a separate data folder. Analysis, a question and a follow-up worked through the web address, with Ollama on the host. The backend image has 3.24 GB, the frontend image 103 MB, and the backend used up to 0.9 GB of memory. The model files were taken from the computer, so their first download inside a container was not tested. Neither was Linux as host.

## What should not be built

Agents, a knowledge graph, fine-tuning, another vector database, a second search pipeline, a second model as judge, more prompt rules. None of them addresses the main cause, and the prompt rules tried here gained nothing on new repositories. Tuning the reranker or the guard thresholds is not worth it either.

## What next, in this order

1. Let the guard accept status numbers when the named constant is in the code. Small, and it cost 3 right answers in the last test.
2. Resolve "the two" and bare names in follow-ups.
3. Have a second person grade the 45 questions of held out 4. The present grades all come from one AI reviewer.
4. If a computer with 8 GB of GPU memory is available: measure a 7B model on new sealed questions.

## The fifteen questions

1. **Mainly search or reasoning?** Reasoning. At the baseline 14 of 18 failures had the deciding code in the prompt. On held out 4 it was 13 of 14 for `phi4-mini`. For questions that name no code, search is a real second problem.
2. **How often does the right evidence reach the final context?** Development 83 of 85, held out 4 40 of 42, held out 2 36 of 42. For descriptive questions 22 of 25, before the change 17.
3. **How often is it then read correctly?** On held out 4: `qwen2.5:3b` 22 of 40, `phi4-mini` 27 of 40.
4. **Are symbols and duplicate names reliable?** Full names yes. A bare method name that two classes share can still be mixed up (`Get` in go-cache).
5. **Is the context complete and sufficient?** The deciding line is usually there. Whether every helpful line is there was not measured.
6. **Are relations between files understood?** Not shown. Too few questions needed several files.
7. **Conditions, returns, exceptions, execution paths?** The weakest area. Execution paths and simple misreadings each caused 7 of the 18 baseline failures.
8. **Do sources support the claims?** They always exist and usually contain the deciding code (32 to 35 of 42). Support for each sentence was not measured.
9. **Does the guard improve correctness?** No. Its refusals removed 10 right, 7 partly right and 6 wrong answers. Its warnings are a weak hint.
10. **Are follow-ups based on fresh evidence?** Yes, each one searches again and never sees earlier answers. They are still often wrong: 4 of 6 right on held out 4 with `phi4-mini`, 2 of 6 with `qwen2.5:3b`.
11. **The three changes with the largest realistic effect?** The model; the guard fix for numbers; follow-ups that point to two things.
12. **What is not worth it?** See "What should not be built".
13. **Is a local model sufficient?** For a guide that leads to the right code, yes. For answers to rely on without checking, no.
14. **Is the evaluation trustworthy?** For the direction, yes: sealed questions, fixed rules, every answer listed. For exact percentages, no: small sets and one reviewer who also wrote the questions.
15. **Biggest obstacle to a credible portfolio project?** That about one answer in three about new code is not fully right. Stating it openly, with the measurements, is more credible than hiding it.
