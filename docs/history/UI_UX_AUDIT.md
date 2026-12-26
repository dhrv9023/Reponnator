# UI/UX audit

State of the interface **before** the revamp, taken from the running application (Chrome, 1440 / 1280 / 1024 / 768 / 390 / 375 px, dark and light) and from the source. What was done about each issue is recorded in [UI_UX_IMPLEMENTATION_REPORT.md](UI_UX_IMPLEMENTATION_REPORT.md); the plan is in [UI_UX_BLUEPRINT.md](UI_UX_BLUEPRINT.md).

## 1. Routes and components

There is no router library. `App.tsx` reads `?view=` and `&repo=owner__name`; every change goes through `navigate()` in `components/product/nav.ts`.

| Route | Component | Purpose | Reached from | Main actions | Data | States present | Risk of change |
|---|---|---|---|---|---|---|---|
| `hero` (default) | `HeroSection`, `VideoBackground`, `RecentRepositories` | Public homepage | Address, logo | Submit an address, open one of 5 recent repositories | `GET /repos` | offline, none, list | **Protected** |
| `ingestion&source=` | `IngestionConsole` inside `HeroSection` | Run and follow the analysis | Homepage form, "Run the analysis" links | See the architecture early, retry, leave | `POST /repos/ingest`, `/parse`, `/chunk`, `/story`, `GET /jobs` | waiting, running, done, limited, failed | High: owns the job sequence |
| `overview` | `product/OverviewPage` | Entry point of one repository | Analysis end, navigation, palette | Open architecture, story, Q&A | `GET /repos/{key}`, 3 architecture views, `/story/{key}` | loading, missing, offline, partial, not indexed, unpinned | Medium |
| `architecture&arch=overview` | `architecture/Overview` | How the repository is built | Navigation, tabs | Open files, evidence, ask | `GET /architecture/{key}/overview` | loading, error, partial | Medium |
| `arch=flow` | `ArchitectureApp`, `Rail`, `Canvas`, `DetailsPanel` | What one entry point reaches | Tabs, overview entry points | Choose entry, expand, select, filter | `GET /architecture/{key}?view=flow` | loading, rebuild, offline, empty, partial | High: graph behaviour |
| `arch=files&file=&role=` | `architecture/KeyFiles` | Which files matter and why | Tabs, core files | Filter, sort, inspect, ask | `/key-files`, `/file` | loading, error, none, no match | Medium |
| `arch=components\|context\|deployment` | as flow | Detailed dependency structure | Tabs, story links | as flow | `GET /architecture/{key}?view=` | as flow | High |
| `story` | `Story/StoryPage`, `ClaimCard`, `ParticleField` | Evidence-backed report | Navigation, overview | Generate, open evidence, open architecture | `/story/{key}`, `POST /story` | loading, none, facts only, unverified, partial, stale, fixture | Medium: classifications must survive |
| `workspace&q=` | `product/AskPage` | Questions with citations | Navigation, "Ask about this" | Ask, show code, open GitHub | `POST /qa` | not analysed, not indexed, pending, evidence only, insufficient, error | Medium |
| `academy&page=` | `academy/AcademyApp` | Engineering documentation | Navigation | Search, page, copy, reveal answers | none (static) | no match | Low |

Overlays: `CommandPalette` (Ctrl/Cmd+K), `HelpChat` (floating button on every screen), the mobile menu inside `Navbar`, `ErrorBoundary`.

**Absent, not to be implied by the UI:** a list of all repositories, repository deletion, accounts, job cancellation, learning progress, saved conversations after a reload, notifications.

Not imported by any screen: `components/Workspace.tsx`, `components/Diagram/*`, `components/ui/*`, `App.css`.

## 2. Journeys

- **A. First exploration.** Homepage → analysis → overview happens automatically when all four stages finish. Breaks: the analysis runs on the animated homepage background; the overview puts what is usable last.
- **B. Architecture.** Overview → tab → selection → evidence works and deep links hold. Breaks: three of four tabs have no page title; a tab says "Overview" directly under a navigation item also called "Overview".
- **C. Repponator.** Opens in one click. Breaks: the reader scrolls past five number boxes, a banner, a legend and pill navigation before the first sentence.
- **D. Q&A.** "Ask about this" keeps its question. Breaks: answers show raw Markdown marks; the commit being questioned is not shown.
- **E. Academy.** Search and deep links work. Breaks: 16 pages in one ungrouped list.
- **F. Returning user.** Homepage or Ctrl+K. Breaks: only the 5 newest repositories are visible, no status, and a running or failed analysis cannot be found again except by its address.

## 3. Existing conventions

Inter and JetBrains Mono; colours as CSS variables on `:root` / `:root.dark`; one blue accent plus violet, green and orange; four class scopes (`pd-` product, `ar-/bp-/kf-` Architecture, `st-` story, `ac-` Academy) each with its own radii (3–16 px), button, heading and list styles. The Architecture screens (hairlines, mono paths, no cards) are the strongest part and set the direction for the rest.

## 4. Homepage protection boundary

Protected: everything rendered at `?view=hero` — `HeroSection`, `VideoBackground`, `RecentRepositories`, the existing `Navbar`, the `HelpChat` button, `ThemeToggle`, `index.css`, `index.html`, and the four `product.css` rules the homepage uses (`pd-list`, `pd-row`, `pd-muted`, `pd-mono`).

Rule: application styles live under an `.app` class that the homepage never has. Checked by comparing position, size, text and 13 computed styles of all 146 homepage elements at 1440 and 390 px in both themes.

## 5–7. Issues

Baseline screenshot names are `<page>-<width>-<theme>`.

| # | P | Where | Issue |
|---|---|---|---|
| 1 | P0 | `CommandPalette` | Rows are clickable `div`s: arrows and Enter do nothing, no dialog role, focus is not kept or returned. The only route to older repositories is mouse-only. |
| 2 | P0 | No route | No list of repositories or their status. A failed or running analysis cannot be found again. |
| 3 | P1 | `Navbar`, 390 px | The repository name is hidden on phones, so no screen except a page title says which repository is open. |
| 4 | P1 | `Navbar` | Repository name is plain text: no link to its overview, no switching, no commit. Academy looks like a page of the repository. |
| 5 | P1 | `Navbar` menu | Closed mobile menu stays focusable (only `opacity` changes); no `aria-expanded`, no Escape; offers "Try it free" inside the product. Logo has `role=button` but no key handler. |
| 6 | P1 | `overview-*` | "What is ready" is the last block of a 1,405 px page (1,951 px on a phone). Three header buttons compete; long lists repeat Architecture. |
| 7 | P1 | `overview-*` | "Not established" repeats one kind of finding row after row ("A call fits several definitions"). |
| 8 | P1 | `story-*` | Animated particles, gradient title, five number boxes, pills on every claim, a card per claim, outlined numerals. Decoration outweighs the text; the first claim starts about 800 px down. |
| 9 | P1 | `story-1440-*` | Section navigation is a horizontal strip with a visible scrollbar and the last sections cut off. |
| 10 | P1 | `ask-*` | Answers print Markdown marks (`**`, backticks, lists) literally. |
| 11 | P1 | `HelpChat` on every page | Glowing 56 px button covers list values, the details panel and "Reset" on phones (`overview-390`, `explorer-390`). |
| 12 | P1 | `ingestion` | A working screen placed over the animated homepage scene; no page title; queued is shown as running; raw errors without a consequence. |
| 13 | P1 | `flow/files/explorer` | No `h1` (measured 0). |
| 14 | P1 | `story`, `academy` | Two `<main>` landmarks (measured 2). |
| 15 | P2 | All but Academy | Browser tab title never names the page; after leaving Academy it keeps the Academy title. |
| 16 | P2 | `explorer-*` | Up to 180 px of navigation, sub-navigation and explanation above the graph; on phones the explanation is a 44 px scrolling box. |
| 17 | P2 | `flow-390` | The graph is fitted to the screen at about a third of its size and cannot be read without zooming. |
| 18 | P2 | `academy-*` | 16 pages in one list with status dots, a progress bar for the *project* that reads like learning progress, boxed answers and roadmap cards. |
| 19 | P2 | `StoryPage` | The generate button shows a percentage derived from stage positions, not measured work. |
| 20 | P2 | Palette | Lists only 2 of 5 destinations, ignores the query for them, and says "No analysed repository matches" when the backend is down. |
| 21 | P2 | "Choose a repository first" | Sends the user to the homepage instead of offering the repositories that exist. |
| 22 | P3 | `Navbar` | Shows ⌘K on Windows. |
| 23 | P3 | Various | Text below 11.5 px (story 7, Academy 21, Architecture overview 12 elements). |
| 24 | P3 | `ErrorBoundary`, palette | Emoji as icons. |
| 25 | P1 | `overview` | Found during implementation: "No entry point was established" was shown for repositories that have them. The page read entry points from the components view, but only the flow view lists them. |
| 26 | P3 | Build | Found during implementation: one 640 kB script held every page, including the Academy text. |

## 8. Responsive

No horizontal page overflow at any tested size. The problems are priority and coverage: 3, 11, 16 and 17 above. Technology tables already collapse to stacked rows.

## 9. Accessibility

Working: visible focus ring, named controls, 44 px touch targets, live regions during analysis. Missing: 1, 5, 13, 14, 15; no skip link; the particle animation ignores `prefers-reduced-motion`; focus stays on the removed element after changing screens.

## 10. Technical risks — do not rewrite

`Canvas`/`layout.ts` (graph behaviour), `IngestionConsole`'s job sequence (409 re-attach, optional stages), `useJobPoller`, `ArchitectureApp` URL handling, the claim classification and evidence rendering, `navigate()`. `product.css` is shared with the homepage.

## 11. Recommendations

- **P0** Keyboard-operable command palette; a repositories page with real status.
- **P1** Application header with repository context at every width; readiness first on the overview; story as a report; formatted answers; help launcher in the header; analysis as its own page; one `h1` and one `main` per page.
- **P2** Page titles, compact explanations above graphs, readable graphs on phones, grouped Academy navigation, no stage percentages, repository choice where one is missing.
- **P3** Platform shortcut label, minimum text size, plain symbols.

## 12. Outcome

Issues 1–23, 25 and 26 are resolved. 24 is resolved in the palette; `ErrorBoundary` is unchanged because it also wraps the homepage. Details, checks and limits: [UI_UX_IMPLEMENTATION_REPORT.md](UI_UX_IMPLEMENTATION_REPORT.md).
