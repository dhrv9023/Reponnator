# Explain it: so that anybody understands it the first time

Read this part before you present the project. It starts with one picture that needs no technical knowledge, and adds one layer at a time. Everything after it in this guide is the detail behind these pages.

## The one picture to remember

Imagine a **library with a very careful librarian**.

You walk in with a question about a book nobody in the room has read. A normal chatbot is a clever visitor: it answers at once, from memory, and sounds sure. Sometimes it invents a chapter.

The careful librarian does something else:

1. **Goes to the shelves** and finds the few pages that matter.
2. **Reads only those pages.**
3. **Answers in one or two sentences.**
4. **Puts the open book in front of you**, with a finger on the line.

CodeAutopsy is that librarian, and the book is somebody's code.

| In the picture | In the project | The technical word |
|---|---|---|
| The library | A GitHub repository, downloaded once | ingestion |
| Cutting the book into cards, one idea per card | One card per function or class | chunking |
| The catalogue sorted by meaning | Every card becomes 384 numbers | embeddings, vector database |
| The catalogue sorted by words | A search for exact words | BM25 |
| Fetching the best cards from both catalogues | Search | hybrid retrieval |
| Reading the cards and answering | A small language model on your computer | LLM, generation |
| A second person who checks the answer against the cards | Names, numbers and sentences are compared | guard |
| The finger on the line | File and line numbers | citations |

**The most important sentence:** the finger on the line comes from the program, not from the model. So the place always exists. The model can still misread it. That is why you are shown the place.

## Say it in one sentence

> "You paste a GitHub link, ask questions about the code in plain English, and every answer shows you the exact lines it came from."

If you may say only one thing, say this. No RAG, no embeddings. Wait for the question "how?".

## Say it in 30 seconds

> "When you join a project, you spend days finding out where things are. You can ask ChatGPT, but it sometimes invents functions, and you can't tell.
>
> My project reads a GitHub repository, cuts the code into functions, and builds a search over it. When you ask something, it first finds the right pieces of code, and only then lets a language model answer, from those pieces only. Next to the answer you see the real file and lines.
>
> It all runs on my laptop, so the code never leaves it."

The order is the trick: **problem, what goes wrong today, what mine does differently, why that is good.** People remember the problem longer than the technology.

## Say it in two minutes, with a drawing

Draw this while you talk. Two rows, nothing else.

```text
ONCE PER REPOSITORY     link -> download -> read the structure -> cut into pieces -> index

FOR EVERY QUESTION      question -> search -> best pieces -> model -> check -> answer + lines
```

**First row, say:** "This happens once. I download one exact version. A parser finds every function and class, so I can cut the code where a developer would cut it, not in the middle of a function. Each piece goes into two indexes, one for meaning and one for words."

**Second row, say:** "This happens for every question. I search both indexes and merge the results. The best pieces go to the model with a strict instruction: use only this. Then a check compares the answer with the code, and my program adds the sources."

**Then stop and show it.** Open the app, ask a question, click a source. That convinces more than any further sentence.

## Walk through one real question

This is the best way to explain the whole system, because every step has something to point at. The project is `microblog`, a small web application.

**"How long is a password reset token valid?"**

| Step | Say | What really happened |
|---|---|---|
| Search by meaning | "It looks for code that is *about* the same thing." | First: `get_reset_password_token` |
| Search by words | "And for code with the same words." | First: `reset_password`. Fourth: the right one |
| Merge | "What both searches like goes to the top." | The right function is first |
| The deciding line | "Here is the answer, in a default value." | `expires_in=600` |
| Model | "The model turns that into a sentence." | "600 seconds (10 minutes)" |
| Check | "Is 600 really in the code? Yes." | The number is confirmed |

**Why this example is good:** the question never says "expires_in", and the code never says "how long" or "valid". Somebody who sees that understands at once why searching for words alone is not enough.

## The same thing for different people

| Listener | Say | Leave out |
|---|---|---|
| Family, friends | "A search engine for code that answers in normal sentences and shows where it found it." | All technical words |
| A recruiter | "An AI application I built from end to end: Python backend, React frontend, search, a local language model, and an honest test of how often it is right." | Internals |
| A developer | "RAG over code: chunks from the syntax tree, BM25 plus vectors, rank fusion, a local model, citations built by code." | The library picture |
| An AI engineer | "The interesting part is evaluation. I traced failures and found that retrieval was fine in 40 of 42 cases. The reader model was the limit." | What RAG is |
| A manager | "New people find their way faster, and private code stays on the machine. It is a finished prototype, not a product with logins." | Benchmarks |

## If they ask "how exactly?"

Explain one word at a time, always in this order: **what it is, why it is needed, what happens without it.**

**RAG.** The model gets an open book instead of answering from memory. *Without it:* it does not know the repository at all, and guesses.

**Chunking.** The code is cut into pieces, one per function. *Without it:* the whole repository does not fit into the model. If you cut every 500 characters, you cut functions in half.

**Embeddings.** Every piece becomes a list of 384 numbers. Pieces that mean something similar get similar numbers, like towns that are close on a map. *Without it:* "log in" does not find `authenticate`.

**BM25.** A word search in which rare words count more. "return" is everywhere and says nothing; `URLSafeSerializer` is rare and says everything. *Without it:* exact names get lost among similar meanings.

**Rank fusion.** The two searches give scores that cannot be compared, like metres and kilograms. So only the place in each list counts. *Without it:* one search would always drown out the other.

**The guard.** After the answer, a check: are the names and numbers in the code? Does the code support each sentence? *Without it:* invented names would look the same as real ones. *Careful:* it warns, it does not prove.

**Static analysis.** Reading code without running it, like reading a recipe without cooking. *Why:* strangers' code is never executed. *The price:* what only happens while it runs stays invisible.

## The questions you will get, and good answers

Answer the first line. Add the second only if they want more.

**"Isn't this just ChatGPT with a file upload?"**
- "ChatGPT decides itself what it shows as a source. Here the program builds the sources, so a file and line can't be invented. And it runs without the internet."
- *More:* it also gives an overview without any language model, made only from facts found in the code.

**"How do you know that it works?"**
- "I tested it on 45 questions about three projects it had never seen. 30 were fully right, 4 partly, 11 wrong."
- *More:* the questions were sealed before the test and graded without knowing which model had answered. An AI assistant wrote and graded them, so I call it an indication.

**"Only 30 of 45? That's not great."**
- "Right. That is a small model on a 4 GB graphics card. A cloud model got 40 with the same input. So the search works, and the reader is the weak part."
- *More:* that is why the source is always next to the answer.

**"Why not use the better model, then?"**
- "Because then the code would leave the computer. It can be switched on, but the app asks first."

**"What was the hardest part?"**
- "Finding out *why* answers were wrong. I thought it was the search and spent a lot of time on it. When I traced every step, the right code had been there in 14 of 18 failures. The model had misread it."
- This is your strongest story. Tell it slowly.

**"What didn't work?"**
- "A reranker. Everyone recommends it. I measured it: slightly better, but the gain wasn't certain, and searching became more than ten times slower. So I switched it off."

**"Did you find bugs you didn't expect?"**
- "Yes. All tests passed, but on Linux the parser read no code at all. A time limit used a signal that only works in the main thread. Tests run there, the server doesn't."

**"Can it handle private code?"**
- "The answers stay on the machine. But it has no login, so I use it on my own computer only."

**"Does it work for every language?"**
- "Eight languages are parsed properly. Python is understood best, for example calls between files."

**"Did you use AI to build it?"**
- "Yes, a lot. I set the goals, made the decisions and tested it, and an AI assistant wrote much of the code. What I can show is why each decision was taken and what the numbers were."
- Say it openly. Then prove that you understand it by explaining any part they pick.

**"What would you do next?"**
- "A set of questions written and graded by people, and a stronger local model on better hardware."

## Five numbers to know by heart

| Number | Meaning |
|---|---|
| **30 of 45** | Fully right answers on new projects, local model |
| **40 of 45** | The same with a cloud model |
| **40 of 42** | How often the deciding code reached the model |
| **6.9 seconds** | A typical answer on a laptop |
| **1,501** | Automatic tests of the backend |

## What not to say

| Do not say | Because | Say |
|---|---|---|
| "It never hallucinates" | 11 of 45 were wrong | "It shows its source, so you can check" |
| "It understands the code" | It finds and rephrases | "It finds the right place and explains it" |
| "I trained a model" | Nothing was trained | "I use existing models" |
| "It uses AI agents" | The question feature does not | "It is a fixed sequence of steps, so I can test it" |
| "It is production-ready" | No login, one user | "It is a finished local application" |
| "The guard proves the answer" | It only warns | "The guard flags what it cannot confirm" |

## A five-minute demo

1. **Before anybody watches:** start the app and ask one question, because the first one loads the models.
2. **Say the 30 seconds.**
3. **Open the overview** of `microblog`. "No AI on this page. Everything comes from the code."
4. **Ask** "What does the translate_text route return?"
5. **Click a source.** Wait. Let them read the line. *This is the moment that convinces.*
6. **Ask something that is not there:** "How does the application accept payments?" It should say that it did not find this.
7. **Say the weakness yourself:** "About one in three answers has a mistake with this small model. That is why the source is there."

Naming the weakness first makes everything else more believable. If an answer is wrong in the demo, use it: open the source and show how you notice.

## Test yourself

Answer aloud, in one or two sentences, then compare. If you can do all twelve, you know this project.

1. **What are the two rows of the drawing?** Once per repository: download, parse, cut, index. For every question: search, choose, model, check, sources.
2. **Why two searches?** One finds meaning, the other exact names. Developers ask both ways.
3. **Why can a source not be invented?** The program takes it from the index. The model has no part in it.
4. **Can a source still be useless?** Yes. It exists, but it may not prove the sentence.
5. **Why cut by function?** So a piece is complete, and its line numbers are exact.
6. **Why does "it" work in a follow-up question?** Rules put the name from your earlier question into the search. Earlier answers are not used, because they can be wrong.
7. **What happens if the model is off?** You get the places the search found, and the reason. No other model is asked secretly.
8. **What is the blueprint?** One checked document with all facts about the repository. The overview is made from it, without a model.
9. **What does "inferred" mean?** A careful guess of the program, and it is labelled as one.
10. **Why is the reranker off?** The gain was not certain, and searching took more than ten times as long.
11. **What limits the quality most?** The small model misreads code that it has in front of it.
12. **What would you need for real users?** Logins, separation of data, limits, HTTPS and a security review.

## A plan to learn it in one evening

| Time | Do |
|---|---|
| 15 minutes | This part. Say the 30 seconds aloud three times |
| 20 minutes | Follow the recorded question in [section 5](COMPLETE_GUIDE.md#5-the-journey-of-a-question), step by step |
| 30 minutes | [The full story](THE_FULL_STORY.md). Remember three moments that you like to tell |
| 20 minutes | Use the app. Find one wrong answer and work out why |
| 15 minutes | "Test yourself" without looking |
| Later | Sections [4](COMPLETE_GUIDE.md#4-the-journey-of-a-repository), [5](COMPLETE_GUIDE.md#5-the-journey-of-a-question) and [7](COMPLETE_GUIDE.md#7-the-techniques-explained) in depth, one per day |
