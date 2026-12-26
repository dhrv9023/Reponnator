# Demo script (about 4 minutes)

Repository: `miguelgrinberg/microblog`, a Flask application, commit `a975ef6`. These questions were run on 2026-12-26 with `phi4-mini` and the final code. Wording and time change from run to run, so ask each one once shortly before the demo.

## Before

- [ ] Ollama is running; `ollama list` shows `phi4-mini`, and `LLM_PROVIDER` is `ollama`
- [ ] Backend and frontend are running
- [ ] `miguelgrinberg/microblog` is **already analysed**
- [ ] A second repository, such as `sindresorhus/p-limit`, is analysed for the switch
- [ ] One question has been asked, so that the models are loaded (the very first one downloads about 570 MB)

## Script

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the home page | "You join a project and have to understand somebody else's code. This tool reads a repository and shows where every answer comes from." |
| 0:20 | Submit `sindresorhus/p-limit` or show its stages | "It downloads one fixed commit, parses it, and builds a search index. No language model is involved." |
| 0:45 | Open the microblog overview | "**I analysed this one before the demo**; it takes about half a minute. This page is assembled from facts in the code. 'Used in code' and 'declared' are different claims." |
| 1:15 | Open `microblog.py` under important files | "Every item leads to the file at that commit." |
| 1:30 | Ask: **What does the translate_text route return?** | "The model runs on this laptop. The code does not leave it." (4 to 13 s) If a caution appears: "The automatic check could not confirm this. It is careful, and here the answer is right." |
| 1:55 | Open the first source | "The lines come from the analysis, not from the model, so they always exist. Whether the sentence is right, I can now check myself." |
| 2:20 | Ask: **What happens if the translator key is missing?** | "A follow-up. The answer is in another file, `app/translate.py`." |
| 2:50 | New conversation: **Which payment provider is integrated?** | "There is none. It says that the code it found shows nothing, and adds that it did not search everything." |
| 3:15 | Switch to the other repository | "Conversations stay separate." |
| 3:30 | Finish | "I measured where it fails. On 45 questions about repositories it had never seen, 30 answers were fully right, 4 partly, 11 wrong. That is why the sources matter more than the text. A cloud model can be switched on, and the app asks before any code leaves the laptop." |

## Good to know

- Avoid in a live demo: `sindresorhus/p-retry`, "What happens when the retried function throws an AbortError?". `phi4-mini` answers it wrong. It is a good example if somebody asks where the model fails.
- Show Gemini only after its key was replaced and the check in [CODEAUTOPSY_FINAL_PROJECT_CLOSURE.md](../project-records/CODEAUTOPSY_FINAL_PROJECT_CLOSURE.md), section 20, was run. Use a public repository.

## If something goes wrong

| Problem | Do |
|---|---|
| Ollama does not answer | Show it: the places found appear, with the reason and no invented answer |
| "GitHub's limit … is almost used up" | Use the analysed repository, or set a `GITHUB_TOKEN` |
| An answer is wrong | Open the source and show why. That is the point of the tool |

## Screenshots to take

None are in the repository yet, and there is no recording.

- [ ] Overview, dark and light
- [ ] Answer beside its source lines
- [ ] Follow-up
- [ ] "Insufficient context"
- [ ] Analysis stages
- [ ] Phone width
