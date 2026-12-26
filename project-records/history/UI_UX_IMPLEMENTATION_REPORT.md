# UI/UX implementation report

What changed in the application interface, how it was checked, and what is still open. The starting state is in [UI_UX_AUDIT.md](UI_UX_AUDIT.md) (issue numbers below refer to it) and the plan in [UI_UX_BLUEPRINT.md](UI_UX_BLUEPRINT.md). Only the frontend, its two browser scripts and documentation changed; no backend file did.

## 1. What changed, by page

| Page | Change |
|---|---|
| All except the homepage | One header: repository switcher, commit, the four repository pages, then Repositories, Academy, search, help and theme. A menu replaces the links on narrow screens; the repository name stays visible. |
| Repositories (new, `?view=repos`) | Every analysed repository with a status taken from finished stages and jobs, a filter, and a field to add one. Also shown when a page needs a repository and none is chosen. |
| Analysis | Its own page instead of a panel over the homepage scene. Queued and running are different states. A failure says what it means for the reader; the raw message is folded below. |
| Overview | What is ready comes first, with one main action. Repeated findings are grouped. Entry points are now correct (issue 25). |
| Architecture | Every tab has a title and one line of explanation, with the rest under "How to read this". On phones a graph opens at a readable size; "Fit" shows all of it. |
| Repponator | A report: contents beside one reading column, classification as text, evidence under each statement. Particles, gradient title, number boxes and the stage percentage are gone. |
| Q&A | Names the commit being questioned. Answers show lists, code and emphasis instead of Markdown marks. |
| Academy | Pages grouped as Start here, How it was built, Further topics and Planned. The project progress bar, which read like learning progress, is gone. |
| Search (Ctrl/Cmd+K) | A real dialog, operable by keyboard, that lists every page and says when the backend is not answering. |
| Help | Opens from the header. The floating button remains on the homepage only. |

## 2. Components and styles

- **Tokens:** `src/app/tokens.css`, defined on `.app`. They reuse the existing variable names, so `:root` and the homepage keep their values.
- **New:** `app/AppHeader.tsx`, `app/app.css`, `app/useRepoContext.ts`, `app/repoStatus.ts`, `product/RepositoriesPage.tsx`, `product/AnswerText.tsx`, `HelpChat/openHelp.ts`.
- **Loading:** Architecture and Academy load on demand. The main script went from 640 kB to 272 kB. No dependency was added.

## 3. Homepage protection

`HeroSection`, `Navbar`, `VideoBackground`, `RecentRepositories`, `ThemeToggle`, `index.css` and `index.html` are unchanged. Position, size, text and computed style of the homepage elements were recorded before and after at 1440 and 390 px in both themes: the final comparison found no differences. Two earlier runs differed only in the opacity of one blinking line, depending on the moment of capture.

## 4. Features preserved

Routes and deep links, browser history, the analysis sequence and re-attaching to a running job, optional stages, evidence and source lines, links pinned to the analysed commit, graph expansion, filters and entry points, claim classifications, rejected statements, citations, Academy text and search, themes, and the help chat. For four repositories, the number of statements per classification on the page was compared with the stored report and matched.

## 5. UX problems resolved

Issues 1–23, 25 and 26. Issue 24 (emoji as icons) is resolved in search; `ErrorBoundary` was left alone because it also wraps the homepage.

## 6. Responsive and accessibility

- Checked at 1440, 1280, 1024, 768, 390 and 375 px: no horizontal page overflow, and one `h1` and one `main` on every page.
- Skip link, page titles, focus moved to the content after navigation, focus returned when a dialog closes, Escape closes menus and dialogs, closed panels cannot be focused.
- Text contrast is at least 4.5:1 on the eight pages measured, in both themes. Disabled controls and graph drawings were not measured.
- With `prefers-reduced-motion` the running-stage pulse and the header transitions are off.
- Not done: no screen reader was used, and only Chrome was tested. In Academy, the group headings of the side navigation come before the `h1`.

## 7. Screenshots

Taken during the work and kept outside the repository, because they show locally analysed repositories. They cover each page before and after at the six widths, a side-by-side sheet for 1440 and one for 390 px, and the full journey. Regenerate them with `scripts/journey-check.mjs` and `scripts/browser-check.mjs`; both take an output folder.

## 8. Tests and build

| Check | Result |
|---|---|
| `npx tsc --noEmit -p tsconfig.app.json` | No errors |
| `npm run build` | Passes, no size warning |
| `npx eslint .` | Fails with 8 errors and 3 warnings, all older than this work (it was 9 and 3) |
| `scripts/browser-check.mjs`, production build, fixture backend | 51 checks passed |
| `scripts/journey-check.mjs`, real local model, from submission to cited answer | All passed. Run just before the last edit, which only changed heading levels in the Architecture side panel |
| Interaction checks (keyboard, states, analysis failures, answers, all pages) with intercepted writes | All passed |
| Backend tests | Not rerun; no backend file changed |

There is no frontend unit-test runner. The interaction checks were temporary scripts and are not in the repository.

## 9. Known limitations

- The frontend expects the backend at `localhost:8000` unless it is built with `VITE_API_BASE`.
- Leaving the analysis page does not stop the running stage, but later stages start only when the page is opened again.
- "Retry unfinished stages" repeats every stage when the address contains `fresh=1`.
- "Analysed" can include a report that has facts only, because the stored state does not distinguish it.
- A job cannot be cancelled and a repository cannot be deleted; the backend offers neither, so the interface does not suggest it.
- Graph labels are below 12 px, and a wide graph on a phone needs panning.
- The inside of the help panel keeps its earlier look.

## 10. Left unchanged, and why

- **Homepage and `ErrorBoundary`:** protected, or shared with the homepage.
- **Graph layout, job sequence, evidence rendering, all API contracts:** behaviour that works and carries risk.
- **Unused files** (`Workspace.tsx`, `Diagram/*`, `ui/*`, `App.css`, `Story/ParticleField.tsx`): removing them does not change the interface, and some had uncommitted edits.
- **Root README:** protected. It still mentions the particle effect.
