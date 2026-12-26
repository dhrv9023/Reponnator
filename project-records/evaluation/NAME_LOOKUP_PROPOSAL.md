# Name lookup: false positives and a proposed correction

**Status: proposal only. No code has changed.** Name lookup is separate from the BM25 tokenizer: it lives in
`QueryProcessor._extract_entities` (what counts as a name in a question) and `_entity_lookup` (exact key in
`chunk_index.json`). A hit gets a fixed RRF boost of 0.9, far above the ~0.016 a first place in a ranking earns,
so **every false hit goes to the top of the results**.

## What happens today (Mealie index, actual output)

| Question | Extracted as names | Chunk boosted |
|---|---|---|
| How do I login? | `login` | a helper in `tests/utils/user_login.py` |
| Where do we get the client? | `get`, `client` | two unrelated test functions |
| how does `create` work | `create`, `work` | a mealplan test |
| Where is verify_password defined? | `verify_password`, `defined` | nothing |
| CredentialsProvider.verify_password | class, method, qualified | the class **and** the method (correct) |
| What does is_blocked_ip do? | `is_blocked_ip` | the function (correct) |
| What does getUserById do? | none | nothing |
| Explain HTTPResponseParser | none | nothing |

## Causes
1. Any lowercase word of three letters or more that is not a stopword counts as a name. The index has 52 one-word
   lowercase keys.
2. A method is indexed only as `Class.method`, so its bare name finds nothing.
3. One key holds one chunk. 110 qualified names exist in more than one file (`upgrade` in 67); all but the first
   are unreachable, and the first is often test code.
4. The CamelCase pattern misses `getUserById` and names starting with an acronym.

## Proposed strategy (precision first)
| Kind of mention | Example | Lookup |
|---|---|---|
| Qualified | `CredentialsProvider.verify_password` | exact key |
| Identifier-shaped: `_`, inner capital, backticks or `()` | `verify_password`, `getUserById`, `logout()` | exact key; otherwise a method of that name, only if exactly one class has it |
| Ordinary word | login, get, client | none; BM25 and semantic search still see the word |
| Partial identifier | "password verify" | none; this is BM25's job |

Trade-off: "what does logout do" without `()` loses its boost. Causes 3 and its test-code bias need a change to
the index format and are left out of this correction.

## Proposed test cases
| # | Question | Expected lookup | Today |
|---|---|---|---|
| 1 | How do I login? | nothing | test helper |
| 2 | Where do we get the client? | nothing | 2 test functions |
| 3 | Where is verify_password defined? | `CredentialsProvider.verify_password` | nothing |
| 4 | CredentialsProvider.verify_password | that method first | correct (also the class) |
| 5 | What does is_blocked_ip do? | `is_blocked_ip` | correct |
| 6 | What does logout() do? | `logout` | correct |
| 7 | Explain HTTPResponseParser (synthetic) | `HTTPResponseParser` | not extracted |
| 8 | What does getUserById do? (synthetic) | `getUserById` | not extracted |
| 9 | A method name owned by two classes, bare | nothing | nothing |

## Before adopting it
Measure on development questions only, against the current default, and keep it only if exact and partial
identifier results do not drop. The evidence above comes from development questions and the index itself; the
author has nevertheless seen the held-out questions, so a change tuned after reading them is not blind. Decide
**before** the held-out run: a change afterwards needs new held-out questions.
