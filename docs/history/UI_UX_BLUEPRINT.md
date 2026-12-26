# UI/UX blueprint

The plan that follows from [UI_UX_AUDIT.md](UI_UX_AUDIT.md). Numbers in brackets are audit issues.

## Users and goals

Developers reading an unfamiliar repository. They want to know what it is, how it is built, where something lives, and whether a statement can be trusted.

## One job per page

| Page | Primary question | Primary information | Primary action | Secondary | Moved, hidden or not shown |
|---|---|---|---|---|---|
| Repositories (new, `view=repos`) | Which repositories do I have and what state are they in? | Name, real stage status | Open | Follow or finish an analysis, add one | No activity counts |
| Analysis | What is happening and what can I use? | Four real stages | Open what is ready | Retry, leave | No percentage |
| Overview | What is this and what can I do next? | README sentence, what is ready | Next useful step | Parts, entry points, systems, limits | Lists capped at 6, the rest lives in Architecture |
| Architecture | How is it built? | The selected tab | Inspect | Search, filters, evidence | Method explained on request |
| Repponator | What do we know, and on what evidence? | Claims in reading order | Open evidence | Regenerate, rejected claims, history | Counts become one sentence |
| Q&A | What is the answer and where is it in the code? | Answer, then sources | Ask | Show code, GitHub | – |
| Academy | How does this system work? | The page | Read | Search, contents | No progress bar |

## Navigation

One header, two groups, routes unchanged:

`CodeAutopsy / owner/name @commit  Overview  Architecture  Repponator  Q&A` … `Repositories  Academy  Search  Help  Theme`

- The first group belongs to the open repository and only appears when there is one. The name links to its overview; the control beside it switches.
- The second group is the product. Active state is a thin underline.
- Below 1,000 px the links move into a menu; the repository name stays visible.

Content order inside a page: title and identity → the answer → supporting detail → method and history (collapsed).

## Changes

| Audit | Change | Benefit | Preserved | Test |
|---|---|---|---|---|
| 1, 20 | Palette as a dialog with a listbox: arrows, Enter, Escape, focus return; all pages; offline message | Usable without a mouse | Ctrl/Cmd+K, repository switching | Keyboard run |
| 2, 21 | `view=repos` from `GET /repos` and `GET /jobs`; also shown when a repository is missing | Work can be found again | Homepage list | Status rules against real and intercepted data |
| 3, 4, 5, 22 | `AppHeader` for every non-homepage view; `Navbar` untouched | Context at all widths | Routes, theme, shortcut | 6 widths, keyboard |
| 6, 7 | Readiness first; one primary action; findings grouped | Next step in the first screen | All links and notes | Journey script |
| 8, 9, 19 | Report layout: contents beside one reading column; labels as text; evidence below each statement | Text first | Labels, strength, checks, rejected, history, stale and fixture notices | Claim counts before = after |
| 10 | Small safe formatter (React elements only) | Readable answers | Text, citations | Markup is not interpreted as HTML |
| 11 | Help opens from the header; floating button only on the homepage | Nothing covered | Help itself | Open, Escape |
| 12 | Analysis page in the application shell; queued state; consequence plus detail | Clear state | Job sequence | Interrupted, failed, partial |
| 13, 14, 15 | One `h1`, one `main`, page titles, skip link, focus moves to content | Orientation | – | Measured |
| 16, 17 | Title line with "How to read this"; readable first zoom on phones | More graph | "Fit" shows everything | 390 px |
| 25 | Overview reads entry points from the flow view | Correct content | – | Compared with Application Flow |
| 26 | Architecture and Academy load on demand | Smaller first load | Routes, deep links | Build output, all pages open |
| 18 | Groups: Start, Phases, Further topics, Planned; hairlines instead of boxes | Topics can be found | Content, search, deep links | All pages render |

## Visual system

- **Tokens** `src/app/tokens.css`, defined on `.app` only. It reuses the existing variable names, so all four class scopes follow one palette without touching `:root`.
- **Colour** neutral graphite / near-white, one blue accent; green, amber and red only for state, always with a word.
- **Type** Inter; JetBrains Mono for paths, symbols and commits. 24 page title, 16 section, 14 body, 16 reading, 12 minimum.
- **Structure** hairlines and space, not boxes. Radius 6 px (controls) and 8 px (dialogs). Shadows only on overlays.
- **Motion** 120 ms colour changes and a pulse on a running stage; none with `prefers-reduced-motion`.
