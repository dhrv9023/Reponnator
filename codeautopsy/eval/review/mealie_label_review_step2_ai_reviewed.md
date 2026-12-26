# Label review: mealie-recipes/mealie v3.33.0

Dataset `mealie-3.33.0-v1`, commit `43922816a2b8a06c232a7c290e3f9bf58caa831b`. Status: **pending human review**.

Questions and labels written by the assistant that implemented the tokenizer, from source reading, after the tokenizer was written and before any retrieval was run on them. Not independently verified.

## How to review

Judge each label against the source, not against search results: do not open `eval/results` first. Excerpts are below; open the files at the pinned commit for anything more, including to look for references that are missing.

Write one of these after `Verdict:`, and anything to change after `Notes:`.

| Verdict | Meaning |
|---|---|
| Approved | Question, answer, references and grades are right and complete enough. |
| Correct with edits | The question is usable once the answer, references or grades are changed as noted. |
| Incorrect | The label is wrong. |
| Ambiguous | The question has no single fair answer. |
| Unanswerable | The repository cannot answer it. |

Only `Approved`, or `Unanswerable` on a question that has no references, clears a label. After other verdicts, edit the dataset JSON (or remove the question) and build a new package with `--previous this_file`: verdicts on unchanged questions carry over.

Grades: 2 answers the question, 1 supports it. Flags marked *label author* come from the assistant that wrote the labels; they are leads to check, not findings of a reviewer.

```
python -m eval.label_review record --dataset <dataset.json> --review <this file> --reviewer "Your name" --independent
```

`--independent` states that you did not write these labels.

# AI second-pass assessment — Mealie v3.33.0 label review

**Reviewer type:** AI second-pass review (GPT-6), not a human sign-off.  
**Dataset:** `mealie-3.33.0-v1` at commit `43922816a2b8a06c232a7c290e3f9bf58caa831b`.  
**Review status:** Human review is still pending. These verdicts are recommendations from a separate AI reviewer; the dataset's `review` metadata was not changed and no CLI recording or held-out run was performed.

| Verdict | Count |
|---|---:|
| Approved | 29 |
| Correct with edits | 15 |
| Ambiguous | 1 |
| Unanswerable (no references) | 4 |
| **Total** | **49** |

## Important findings before recording the review

1. **m38 is a substantive source-security finding.** The startup settings dump excludes `SECRET`, `SESSION_SECRET`, `DB_URL` and `DB_PROVIDER`; several other fields are masked by `MaskedNoneString`. However, `REVERSE_PROXY_AUTH_SECRET` is a plain string and `SCRAPER_PROXY_URL` is a plain string that may contain URL credentials. Both are included by the `model_dump_json()` call unless separately excluded. If configured, they appear to be logged in plaintext. See the source links in m38.
2. **m16 and m23 have invalid anchors.** m16's grade-1 line belongs to `BodyTooLargeError`, not `_reject`; m23's grade-2 line belongs to the single-URL route, not the bulk route.
3. **m20, m21, m36, m44 and m45 need more complete evidence.** The individual notes specify the missing registration, dispatch/listener/publisher, configuration or registry links.
4. **Cross-split evidence overlap is broader than the two exact-reference examples.** An independent set comparison found 21 dev/held-out question pairs that cite at least one common source file. Two pairs share an exact reference point: m17 (dev) ↔ m04 (held-out), and m23 (dev) ↔ m08 (held-out). Same-file overlap does not prove same-chunk leakage; the chunk manifest is needed to determine that. Keep any evidence-disjoint score separate from the primary held-out score.
5. The four unanswerable labels have no references, consistent with the review guide's clearing rule. They still need human confirmation before the official review is recorded.

The verdicts below are filled into the original review packet. For every `Correct with edits` item, update the dataset labels/references and regenerate the review package using the project's `--previous` workflow before recording. Do not run the held-out evaluation until those edits and the review gate are complete.

---

## m01 — exact_symbol (dev)

Label hash: 1f40b25ce0301838

**Question:** Where is verify_password defined?

**Proposed as answerable:** yes

**Proposed answer:** CredentialsProvider.verify_password, delegating to the configured hasher.

**Possible ambiguity (label author):** BcryptHasher is the production hasher; get_hasher returns FakeHasher under TESTING. Is grade 1 right for BcryptHasher.verify?

**Grade 2** — `mealie/core/security/providers/credentials_provider.py`

- Symbol: `CredentialsProvider.verify_password`, lines 66–69
- Anchor, line 67: `def verify_password(plain_password`
- Reason: the definition

```python
   66      @staticmethod
   67>     def verify_password(plain_password: str, hashed_password: str) -> bool:
   68          """Compares a plain string to a hashed password"""
   69          return get_hasher().verify(plain_password, hashed_password)
```

**Grade 1** — `mealie/core/security/hasher.py`

- Symbol: `BcryptHasher.verify`, lines 32–35
- Anchor, line 35: `return bcrypt.checkpw`
- Reason: what it delegates to in production

```python
   32      def verify(self, password: str, hashed: str) -> bool:
   33          password_bytes = self._get_password_bytes(password)
   34          hashed_bytes = hashed.encode("utf-8")
   35>         return bcrypt.checkpw(password_bytes, hashed_bytes)
```

Verdict: Approved

Notes: Approved. The definition is `CredentialsProvider.verify_password`; the grade-1 `BcryptHasher.verify` reference is valid as the production implementation reached through `get_hasher()`. The note that tests use `FakeHasher` is a useful caveat, not a label defect.

## m02 — exact_symbol (heldout)

Label hash: 42e58b4389a5e2b4

**Question:** Show me has_recursive_recipe_link

**Proposed as answerable:** yes

**Proposed answer:** RecipeService method that detects cycles through sub-recipe ingredients.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/recipe/recipe_service.py`

- Symbol: `RecipeService.has_recursive_recipe_link`, lines 599–628
- Anchor, line 599: `def has_recursive_recipe_link`
- Reason: the definition

```python
  599>     def has_recursive_recipe_link(self, recipe: RecipeOut | RecipeDraft, path: set[str] | None = None):
  600          """Recursively checks if a recipe links to itself through its ingredients."""
  601          if path is None:
  602              path = set()
  603  
  604          recipe_id = str(getattr(recipe, "id", None))
  605  
  606          # Check if this recipe is already in the current path (cycle detected)
  607          if recipe_id in path:
  608              return True
  609  
  610          # Add to the current path
  611          path.add(recipe_id)
  612  
  613          try:
  614              ingredients = getattr(recipe, "recipe_ingredient", [])
  615              for ing in ingredients:
  616                  try:
  617                      sub_recipe = self.get_one(ing.referenced_recipe.id)
  618                  except AttributeError, exceptions.NoEntryFound:
  619                      continue
  620  
  621                  # Recursively check - path is modified in place and cleaned up via backtracking
  622                  if self.has_recursive_recipe_link(sub_recipe, path):
  623                      return True
  624          finally:
  625              # Backtrack: remove this recipe from the path when done exploring this branch
  626              path.discard(recipe_id)
  627  
  628          return False
```

Verdict: Approved

Notes: Approved. The method recursively follows referenced sub-recipes and detects a repeated recipe ID in the active traversal path.

## m03 — exact_symbol (dev)

Label hash: 958196dc73b3e49d

**Question:** What does is_blocked_ip do?

**Proposed as answerable:** yes

**Proposed answer:** Rejects private, loopback, link-local, multicast, reserved, unspecified and CGNAT addresses.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `is_blocked_ip`, lines 43–48
- Anchor, line 43: `def is_blocked_ip`
- Reason: the definition

```python
   43> def is_blocked_ip(ip: IPAddress) -> bool:
   44      """Return True if connecting to this address should never be allowed by default."""
   45      ip = _normalize(ip)
   46      if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
   47          return True
   48      return isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_NETWORK
```

Verdict: Approved

Notes: Approved. The answer matches the checks for private, loopback, link-local, multicast, reserved, unspecified and CGNAT addresses.

## m04 — exact_symbol (heldout)

Label hash: 68a9263b1ff38c60

**Question:** Explain ShoppingListService.can_merge

**Proposed as answerable:** yes

**Proposed answer:** Items merge only if unchecked, same food, and units equal or convertible; otherwise notes must match.

**Possible ambiguity (label author):** The proposed answer says 'otherwise notes must match'. In the code notes are compared only when the items have no food_id. Likely needs an edit.

**Grade 2** — `mealie/services/household_services/shopping_lists.py`

- Symbol: `ShoppingListService.can_merge`, lines 56–82
- Anchor, line 56: `def can_merge`
- Reason: the definition

```python
   56>     def can_merge(self, item1: ShoppingListItemBase, item2: ShoppingListItemBase) -> bool:
   57          """Check to see if this item can be merged with another item"""
   58  
   59          if any(
   60              [
   61                  item1.checked,
   62                  item2.checked,
   63                  item1.food_id != item2.food_id,
   64              ]
   65          ):
   66              return False
   67  
   68          # check if units match or if they're compatable
   69          if item1.unit_id != item2.unit_id:
   70              item1_unit = self._unit_of(item1)
   71              item2_unit = self._unit_of(item2)
   72              if not (item1_unit and item1_unit.standard_unit):
   73                  return False
   74              if not (item2_unit and item2_unit.standard_unit):
   75                  return False
   76  
   77              uc = UnitConverter()
   78              if not uc.can_convert(item1_unit.standard_unit, item2_unit.standard_unit):
   79                  return False
   80  
   81          # if foods match, we can merge, otherwise compare the notes
   82          return bool(item1.food_id) or item1.note == item2.note
```

Verdict: Correct with edits

Notes: Correct with edits. Replace the answer with: “Unchecked items with the same `food_id` can merge when their units are equal or convertible. If there is no `food_id`, the notes must also match.” The code compares notes only in the no-food case; it does not require note equality when a matching food ID exists.

## m05 — exact_symbol (dev)

Label hash: d9bd05983045ca9d

**Question:** What is AsyncSafeTransport?

**Proposed as answerable:** yes

**Proposed answer:** Curl transport that validates the target and pins the IP to block SSRF.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `AsyncSafeTransport`, lines 205–211
- Anchor, line 205: `class AsyncSafeTransport`
- Reason: the class

```python
  205> class AsyncSafeTransport(_SafeTransportMixin, AsyncCurlTransport):
  206      """Async curl transport that blocks SSRF and pins the connection to a validated IP."""
  207  
  208      async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
  209          resolve = self._validate(request)
  210          self._apply_pin(resolve)
  211          return await super().handle_async_request(request)
```

**Grade 1** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `_SafeTransportMixin._validate`, lines 189–193
- Anchor, line 189: `def _validate(self, request`
- Reason: validation it inherits

```python
  189>     def _validate(self, request: httpx.Request) -> list[str] | None:
  190          """Validate the request target. Returns the curl RESOLVE pins, or None for an IP literal."""
  191          # Force our timeout onto every request.
  192          request.extensions["timeout"] = httpx.Timeout(self.timeout, pool=self.timeout).as_dict()
  193          return _check_target(request.url, self._allow, self._deny, self._log)
```

Verdict: Approved

Notes: Approved. `AsyncSafeTransport` combines the safe-transport mixin with the async curl transport; it validates the target and pins the connection to the validated IP.

## m06 — exact_symbol (heldout)

Label hash: be23fbe5f77afc87

**Question:** Where is create_from_html?

**Proposed as answerable:** yes

**Proposed answer:** Entry point in services/scraper/scraper.py that turns a URL or HTML into a recipe draft.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/scraper/scraper.py`

- Symbol: `create_from_html`, lines 27–67
- Anchor, line 36: `Main entry point for generating a recipe from a URL`
- Reason: the definition

```python
   27  async def create_from_html(
   28      url: str,
   29      repos: AllRepositories,
   30      translator: Translator,
   31      html: str | None = None,
   32      on_progress: Callable[[str], Awaitable[None]] | None = None,
   33      include_tags: bool = False,
   34      include_categories: bool = False,
   35  ) -> tuple[RecipeDraft, ScrapedExtras | None]:
   36>     """Main entry point for generating a recipe from a URL. Pass in a URL and
   37      a RecipeDraft object will be returned if successful. Optionally pass in the HTML to skip fetching it.
   38  
   39      Args:
   40          url (str): a valid string representing a URL
   41          html (str | None): optional HTML string to skip network request. Defaults to None.
   42          on_progress: optional async callable invoked with a status message at each stage.
   43  
   44      Returns:
   45          RecipeDraft: RecipeDraft Object
   46      """
   47      scraper = RecipeScraper(repos, translator)
   48  
   49      if not html:
   50          extracted_url = regex_search(r"(https?://|www\.)[^\s]+", url)
   51          if not extracted_url:
   52              raise HTTPException(status.HTTP_400_BAD_REQUEST, {"details": ParserErrors.BAD_RECIPE_DATA.value})
   53          url = extracted_url.group(0)
   54  
   55      new_recipe, extras = await scraper.scrape(
   56          url,
   57          html,
   58          on_progress=on_progress,
   59          include_tags=include_tags,
   60          include_categories=include_categories,
   61      )
   62  
   63      if not new_recipe:
   64          raise HTTPException(status.HTTP_400_BAD_REQUEST, {"details": ParserErrors.BAD_RECIPE_DATA.value})
   65  
   66      new_recipe = await finalize_scraped_recipe(new_recipe, translator, on_progress=on_progress)
   67      return new_recipe, extras
```

Verdict: Approved

Notes: Approved. `create_from_html` is the entry point described and can accept supplied HTML to skip fetching the URL.

## m07 — partial_identifier (dev)

Label hash: f9a65789c1707d8b

**Question:** apprise publisher

**Proposed as answerable:** yes

**Proposed answer:** ApprisePublisher sends notifications to Apprise URLs.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/event_bus_service/publisher.py`

- Symbol: `ApprisePublisher.publish`, lines 23–48
- Anchor, line 24: `Publishses a list of notification URLs`
- Reason: the send method

```python
   23      def publish(self, event: Event, notification_urls: list[str]):
   24>         """Publishses a list of notification URLs"""
   25          from mealie.core.config import get_app_settings
   26          from mealie.core.root_logger import get_logger
   27  
   28          settings = get_app_settings()
   29          tags = []
   30          for dest in notification_urls:
   31              # Notifiers saved before an admin narrowed APPRISE_ALLOWED_SCHEMAS are still in the
   32              # database, so the check runs on every send, not only when a notifier is saved.
   33              if not settings.is_apprise_url_allowed(dest):
   34                  get_logger().warning("Skipped a notifier whose schema is not in APPRISE_ALLOWED_SCHEMAS")
   35                  if self.hard_fail:
   36                      raise Exception("Apprise URL schema not allowed")
   37                  continue
   38  
   39              # we tag the url so it only sends each notification once
   40              tag = str(event.event_id)
   41              tags.append(tag)
   42  
   43              status = self.apprise.add(dest, tag=tag)
   44  
   45              if not status and self.hard_fail:
   46                  raise Exception("Apprise URL Add Failed")
   47  
   48          self.apprise.notify(title=event.message.title, body=event.message.body, tag=tags)
```

**Grade 1** — `mealie/services/event_bus_service/publisher.py`

- Symbol: `ApprisePublisher.__init__`, lines 13–21
- Anchor, line 16: `asset = apprise.AppriseAsset`
- Reason: its setup

```python
   13      def __init__(self, hard_fail=False) -> None:
   14          import apprise
   15  
   16>         asset = apprise.AppriseAsset(
   17              async_mode=True,
   18              image_url_mask="https://raw.githubusercontent.com/mealie-recipes/mealie/9571816ac4eed5beacfc0abf6c03eff1427fd0eb/frontend/static/icons/android-chrome-maskable-512x512.png",
   19          )
   20          self.apprise = apprise.Apprise(asset=asset)
   21          self.hard_fail = hard_fail
```

Verdict: Approved

Notes: Approved. `ApprisePublisher.publish` applies the configured Apprise URL-schema policy and sends the event notification to its URLs.

## m08 — partial_identifier (heldout)

Label hash: cba6b7e19989396e

**Question:** bulk scraper service

**Proposed as answerable:** yes

**Proposed answer:** RecipeBulkScraperService imports many URLs with bounded concurrency.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/scraper/recipe_bulk_scraper.py`

- Symbol: `RecipeBulkScraperService.scrape`, lines 82–130
- Anchor, line 83: `sem = asyncio.Semaphore(3)`
- Reason: the bulk import

```python
   82      async def scrape(self, urls: RecipeUrlBulkCreate) -> None:
   83>         sem = asyncio.Semaphore(3)
   84  
   85          async def _do(url: str) -> RecipeDraft | None:
   86              async with sem:
   87                  try:
   88                      recipe, extras = await create_from_html(url, self.repos, self.translator)
   89                      if extras:
   90                          ctx = ScraperContext(self.repos)
   91                          recipe.tools = [ToolDraft.model_validate(tool) for tool in extras.use_tools(ctx)]
   92                      return recipe
   93                  except Exception as e:
   94                      self.service.logger.error(f"failed to scrape url during bulk url import {url}")
   95                      self.service.logger.exception(e)
   96                      self._add_error_entry(f"failed to scrape url {url}", str(e))
   97                      return None
   98  
   99          if self.report is None:
  100              self.get_report_id()
  101          tasks = [_do(b.url) for b in urls.imports]
  102          results = await asyncio.gather(*tasks, return_exceptions=True)
  103          for b, recipe in zip(urls.imports, results, strict=True):
  104              if not recipe or isinstance(recipe, BaseException):
  105                  continue
  106  
  107              if b.tags:
  108                  recipe.tags = b.tags
  109  
  110              if b.categories:
  111                  recipe.recipe_category = b.categories
  112  
  113              try:
  114                  self.service.create_one(recipe)
  115              except Exception as e:
  116                  self.service.logger.error(f"Failed to save recipe to database during bulk url import {b.url}")
  117                  self.service.logger.exception(e)
  118                  self._add_error_entry(f"Failed to save recipe to database during bulk url import {b.url}", str(e))
  119                  continue
  120  
  121              self.report_entries.append(
  122                  ReportEntryCreate(
  123                      report_id=self.report.id,
  124                      success=True,
  125                      message=f"Successfully imported recipe {recipe.name}",
  126                      exception="",
  127                  )
  128              )
  129  
  130          self._save_all_entries()
```

**Grade 1** — `mealie/services/scraper/recipe_bulk_scraper.py`

- Symbol: `RecipeBulkScraperService`, lines 23–130
- Anchor, line 23: `class RecipeBulkScraperService`
- Reason: the class

```python
   23> class RecipeBulkScraperService(BaseService):
   24      report_entries: list[ReportEntryCreate]
   25  
   26      def __init__(self, service: RecipeService, repos: AllRepositories, group: GroupOut, translator: Translator) -> None:
   27          self.service = service
   28          self.repos = repos
   29          self.group = group
   30          self.report_entries = []
   31          self.translator = translator
   32  
   33          super().__init__()
   34  
   35      def get_report_id(self) -> UUID4:
   36          import_report = ReportCreate(
   37              name="Bulk Import",
   38              category=ReportCategory.bulk_import,
   39              status=ReportSummaryStatus.in_progress,
   40              group_id=self.group.id,
   41          )
   42  
   43          self.report = self.repos.group_reports.create(import_report)
   44          return self.report.id
   45  
   46      def _add_error_entry(self, message: str, exception: str = "") -> None:
   47          self.report_entries.append(
   48              ReportEntryCreate(
   49                  report_id=self.report.id,
   50                  success=False,
   51                  message=message,
   52                  exception=exception,
   53              )
   54          )
   55  
   56      def _save_all_entries(self) -> None:
   57          is_success = True
   58          is_failure = True
   59  
   60          new_entries: list[ReportEntryOut] = []
   61          for entry in self.report_entries:
   62              if is_failure and entry.success:
   63                  is_failure = False
   64  
   65              if is_success and not entry.success:
   66                  is_success = False
   67  
   68              new_entries.append(self.repos.group_report_entries.create(entry))
   69  
   70          if is_success:
   71              self.report.status = ReportSummaryStatus.success
   72  
   73          if is_failure:
```

Verdict: Approved

Notes: Approved. `RecipeBulkScraperService.scrape` processes URL imports behind an `asyncio.Semaphore(3)`, so concurrency is bounded.

## m09 — partial_identifier (dev)

Label hash: a907e40e05c67055

**Question:** postgres provider url

**Proposed as answerable:** yes

**Proposed answer:** PostgresProvider.db_url builds the psycopg2 connection URL.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/core/settings/db_providers.py`

- Symbol: `PostgresProvider.db_url`, lines 60–73
- Anchor, line 62: `if self.POSTGRES_URL_OVERRIDE:`
- Reason: builds the URL

```python
   60      @property
   61      def db_url(self) -> str:
   62>         if self.POSTGRES_URL_OVERRIDE:
   63              return self._parse_override_url(self.POSTGRES_URL_OVERRIDE)
   64  
   65          return str(
   66              PostgresDsn.build(
   67                  scheme="postgresql+psycopg2",
   68                  username=self.POSTGRES_USER,
   69                  password=urlparse.quote(self.POSTGRES_PASSWORD),
   70                  host=f"{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}",
   71                  path=f"{self.POSTGRES_DB or ''}",
   72              )
   73          )
```

**Grade 1** — `mealie/core/settings/db_providers.py`

- Symbol: `PostgresProvider._parse_override_url`, lines 46–58
- Anchor, line 46: `def _parse_override_url`
- Reason: override handling

```python
   46>     def _parse_override_url(self, url: str) -> str:
   47          if not url.startswith("postgresql://"):
   48              raise ValueError("POSTGRES_URL_OVERRIDE scheme must be postgresql")
   49  
   50          # SQLAlchemy resolves a bare postgresql:// to psycopg 3, so the installed driver is named explicitly
   51          url = "postgresql+psycopg2://" + url.removeprefix("postgresql://")
   52          scheme, remainder = url.split("://", 1)
   53          if "@" in remainder and ":" in remainder.split("@")[0]:
   54              credentials, host_part = remainder.rsplit("@", 1)
   55              user, password = credentials.split(":", 1)
   56              return f"{scheme}://{user}:{urlparse.quote(password, safe='')}@{host_part}"
   57  
   58          return url
```

Verdict: Approved

Notes: Approved. `PostgresProvider.db_url` either normalizes the override URL or builds a `postgresql+psycopg2` DSN from the provider settings.

## m10 — partial_identifier (heldout)

Label hash: c4ba9793ab666b0d

**Question:** reset locked users task

**Proposed as answerable:** yes

**Proposed answer:** The hourly locked_user_reset task calls UserService.reset_locked_users.

**Possible ambiguity (label author):** The wording 'reset locked users task' is close to both the task and the service method; both are graded 2.

**Grade 2** — `mealie/services/scheduler/tasks/reset_locked_users.py`

- Symbol: `locked_user_reset`, lines 7–18
- Anchor, line 7: `def locked_user_reset`
- Reason: the task

```python
    7> def locked_user_reset():
    8      logger = root_logger.get_logger()
    9      logger.debug("resetting locked users")
   10  
   11      with session_context() as session:
   12          repos = AllRepositories(session, group_id=None, household_id=None)
   13          user_service = UserService(repos)
   14  
   15          unlocked = user_service.reset_locked_users()
   16          logger.debug(f"scheduled task unlocked {unlocked} users in the database")
   17          logger.info("locked users reset")
   18          return unlocked
```

**Grade 2** — `mealie/services/user_services/user_service.py`

- Symbol: `UserService.reset_locked_users`, lines 16–30
- Anchor, line 16: `def reset_locked_users`
- Reason: the logic

```python
   16>     def reset_locked_users(self, force: bool = False) -> int:
   17          """
   18          Queriers that database for all locked users and resets their locked_at field to None
   19          if more than the set time has passed since the user was locked
   20          """
   21          locked_users = self.get_locked_users()
   22  
   23          unlocked = 0
   24  
   25          for user in locked_users:
   26              if force or not user.is_locked and user.locked_at is not None:
   27                  self.unlock_user(user)
   28                  unlocked += 1
   29  
   30          return unlocked
```

Verdict: Correct with edits

Notes: Correct with edits. The two references identify the task and the service method, but the word “hourly” is not established by either. Reword to: “Which hourly scheduled callback resets locked users, and which service method does it call?” Add `mealie/app.py` at the `SchedulerRegistry.register_hourly(tasks.locked_user_reset)` registration (around lines 148–149). Keep the task and service-method references.

## m11 — partial_identifier (dev)

Label hash: 0151e8f924d6ca1e

**Question:** session cookie attrs

**Proposed as answerable:** yes

**Proposed answer:** session_cookie_attrs decides Secure/SameSite attributes; set_session_cookie uses it.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/routes/auth/auth.py`

- Symbol: `session_cookie_attrs`, lines 140–155
- Anchor, line 140: `def session_cookie_attrs`
- Reason: the definition

```python
  140> def session_cookie_attrs(request: Request) -> dict:
  141      """Cookie attributes that have to match between setting and clearing the session cookie.
  142  
  143      Mealie is sometimes embedded in another site, which needs `SameSite=None` and a partitioned
  144      cookie. The server can't detect embedding, so the client flags it — and we only honour the flag
  145      over HTTPS, since browsers reject `SameSite=None` without `Secure`.
  146      """
  147      secure = request_is_https(request)
  148      embedded = secure and request.headers.get("x-mealie-embedded", "").lower() == "true"
  149  
  150      return {
  151          "path": "/",
  152          "secure": secure,
  153          "samesite": "none" if embedded else "lax",
  154          "partitioned": embedded,
  155      }
```

**Grade 1** — `mealie/routes/auth/auth.py`

- Symbol: `set_session_cookie`, lines 158–174
- Anchor, line 158: `def set_session_cookie`
- Reason: its main user

```python
  158> def set_session_cookie(response: Response, request: Request, token: str, expires_in: timedelta, remember_me: bool):
  159      """Sends the session cookie from the server instead of letting the client write it.
  160  
  161      Safari caps any cookie created through `document.cookie` at seven days, whatever max-age it asks
  162      for, which silently truncated every iOS session regardless of TOKEN_TIME. Cookies that arrive on
  163      a Set-Cookie header aren't subject to that cap.
  164      """
  165      response.set_cookie(
  166          SESSION_COOKIE_NAME,
  167          token,
  168          # Remember-me decides whether the cookie outlives the browser session. Omitting max-age makes
  169          # it a session cookie; the token is valid for TOKEN_TIME either way.
  170          max_age=int(expires_in.total_seconds()) if remember_me else None,
  171          # The SPA reads this to set its Authorization header, so it can't be HttpOnly yet.
  172          httponly=False,
  173          **session_cookie_attrs(request),
  174      )
```

Verdict: Approved

Notes: Approved. `session_cookie_attrs` derives Secure/SameSite/partitioned attributes, and `set_session_cookie` uses the returned mapping.

## m12 — partial_identifier (heldout)

Label hash: 4ee69947d3d922ea

**Question:** smtp validation settings

**Proposed as answerable:** yes

**Proposed answer:** AppSettings.validate_smtp checks the SMTP fields and reports whether email is enabled.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/core/settings/settings.py`

- Symbol: `AppSettings.validate_smtp`, lines 361–388
- Anchor, line 362: `def validate_smtp(`
- Reason: the validator

```python
  361      @staticmethod
  362>     def validate_smtp(
  363          host: str | None = None,
  364          port: str | None = None,
  365          from_name: str | None = None,
  366          from_email: str | None = None,
  367          strategy: str | None = None,
  368          user: str | None = None,
  369          password: str | None = None,
  370      ) -> FeatureDetails:
  371          """Validates all SMTP variables are set"""
  372          description = None
  373          required = {
  374              "SMTP_HOST": host,
  375              "SMTP_PORT": port,
  376              "SMTP_FROM_NAME": from_name,
  377              "SMTP_FROM_EMAIL": from_email,
  378              "SMTP_AUTH_STRATEGY": strategy,
  379          }
  380          if user or password:
  381              required["SMTP_USER"] = user
  382              required["SMTP_PASSWORD"] = password
  383  
  384          missing_values = [key for (key, value) in required.items() if value is None or value == ""]
  385          if missing_values:
  386              description = f"Missing required values for {missing_values}"
  387  
  388          return FeatureDetails(enabled=not missing_values, description=description)
```

**Grade 1** — `mealie/core/settings/settings.py`

- Symbol: `AppSettings.SMTP_FEATURE`, lines 349–359
- Anchor, line 351: `return AppSettings.validate_smtp(`
- Reason: the caller

```python
  349      @property
  350      def SMTP_FEATURE(self) -> FeatureDetails:
  351>         return AppSettings.validate_smtp(
  352              self.SMTP_HOST,
  353              self.SMTP_PORT,
  354              self.SMTP_FROM_NAME,
  355              self.SMTP_FROM_EMAIL,
  356              self.SMTP_AUTH_STRATEGY,
  357              self.SMTP_USER,
  358              self.SMTP_PASSWORD,
  359          )
```

Verdict: Approved

Notes: Approved. `validate_smtp` checks the required SMTP fields and returns `FeatureDetails`; `SMTP_FEATURE` is the property that calls it.

## m13 — function_behavior (dev)

Label hash: efa72f985fff26ed

**Question:** What happens when someone enters a wrong password too many times?

**Proposed as answerable:** yes

**Proposed answer:** The attempt counter is incremented; at SECURITY_MAX_LOGIN_ATTEMPTS the user is locked and UserLockedOut is raised afterwards.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/core/security/providers/credentials_provider.py`

- Symbol: `CredentialsProvider.authenticate`, lines 24–56
- Anchor, line 45: `user.login_attemps += 1`
- Reason: counts and locks

```python
   24      def authenticate(self) -> tuple[str, timedelta] | None:
   25          """Attempt to authenticate a user given a username and password"""
   26          settings = get_app_settings()
   27          db = get_repositories(self.session, group_id=None, household_id=None)
   28          user = self.try_get_user(self.data.username)
   29  
   30          if not user:
   31              self.verify_fake_password()
   32              return None
   33  
   34          if user.auth_method != AuthMethod.MEALIE:
   35              self.verify_fake_password()
   36              self._logger.warning(
   37                  "Found user but their auth method is not 'Mealie'. Unable to continue with credentials login"
   38              )
   39              return None
   40  
   41          if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS or user.is_locked:
   42              raise UserLockedOut()
   43  
   44          if not CredentialsProvider.verify_password(self.data.password, user.password):
   45>             user.login_attemps += 1
   46              db.users.update(user.id, user)
   47  
   48              if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS:
   49                  user_service = UserService(db)
   50                  user_service.lock_user(user)
   51  
   52              return None
   53  
   54          user.login_attemps = 0
   55          user = db.users.update(user.id, user)
   56          return self.get_access_token(user, self.data.remember_me)  # type: ignore
```

**Grade 1** — `mealie/services/user_services/user_service.py`

- Symbol: `UserService.lock_user`, lines 32–34
- Anchor, line 32: `def lock_user`
- Reason: what locking does

```python
   32>     def lock_user(self, user: PrivateUser) -> PrivateUser:
   33          user.locked_at = datetime.now(UTC)
   34          return self.repos.users.update(user.id, user)
```

Verdict: Correct with edits

Notes: Correct with edits. Clarify the timing: the failed attempt increments `login_attemps`; when the threshold is reached it calls `lock_user` and this attempt returns `None`. A subsequent login attempt hits the lock/threshold guard and raises `UserLockedOut`. The current word “afterwards” is too easy to read as raising during the same attempt.

## m14 — function_behavior (heldout)

Label hash: 4dd2fa7b7bcbe42f

**Question:** How does login avoid revealing whether a username exists through response timing?

**Proposed as answerable:** yes

**Proposed answer:** A fake bcrypt verification runs when the user is missing or uses another auth method.

**Possible ambiguity (label author):** Shares CredentialsProvider.authenticate with dev question m13 (and m19).

**Grade 2** — `mealie/core/security/providers/credentials_provider.py`

- Symbol: `CredentialsProvider.verify_fake_password`, lines 58–64
- Anchor, line 59: `To prevent user enumeration`
- Reason: the mechanism

```python
   58      def verify_fake_password(self):
   59>         # To prevent user enumeration we perform the verify_password computation to ensure
   60          # server side time is relatively constant and not vulnerable to timing attacks.
   61          CredentialsProvider.verify_password(
   62              "abc123cba321",
   63              "$2b$12$JdHtJOlkPFwyxdjdygEzPOtYmdQF5/R5tHxw5Tq8pxjubyLqdIX5i",
   64          )
```

**Grade 1** — `mealie/core/security/providers/credentials_provider.py`

- Symbol: `CredentialsProvider.authenticate`, lines 24–56
- Anchor, line 31: `self.verify_fake_password()`
- Reason: where it is used

```python
   24      def authenticate(self) -> tuple[str, timedelta] | None:
   25          """Attempt to authenticate a user given a username and password"""
   26          settings = get_app_settings()
   27          db = get_repositories(self.session, group_id=None, household_id=None)
   28          user = self.try_get_user(self.data.username)
   29  
   30          if not user:
   31>             self.verify_fake_password()
   32              return None
   33  
   34          if user.auth_method != AuthMethod.MEALIE:
   35              self.verify_fake_password()
   36              self._logger.warning(
   37                  "Found user but their auth method is not 'Mealie'. Unable to continue with credentials login"
   38              )
   39              return None
   40  
   41          if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS or user.is_locked:
   42              raise UserLockedOut()
   43  
   44          if not CredentialsProvider.verify_password(self.data.password, user.password):
   45              user.login_attemps += 1
   46              db.users.update(user.id, user)
   47  
   48              if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS:
   49                  user_service = UserService(db)
   50                  user_service.lock_user(user)
   51  
   52              return None
   53  
   54          user.login_attemps = 0
   55          user = db.users.update(user.id, user)
   56          return self.get_access_token(user, self.data.remember_me)  # type: ignore
```

Verdict: Approved

Notes: Approved. Missing users and users authenticated by a non-Mealie auth method trigger the timing-equalizing fake-password verification. The shared `authenticate` evidence with m13/m19 should remain disclosed as a dataset-overlap limitation.

## m15 — function_behavior (dev)

Label hash: fd6c42f963fefae0

**Question:** When do the daily background jobs first run after startup?

**Proposed as answerable:** yes

**Proposed answer:** schedule_daily sleeps until DAILY_SCHEDULE_TIME_UTC, then run_daily repeats.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/scheduler/scheduler_service.py`

- Symbol: `schedule_daily`, lines 30–53
- Anchor, line 32: `daily_schedule_time = get_app_settings().DAILY_SCHEDULE_TIME_UTC`
- Reason: computes the wait

```python
   30  async def schedule_daily():
   31      now = datetime.now(UTC)
   32>     daily_schedule_time = get_app_settings().DAILY_SCHEDULE_TIME_UTC
   33      logger.debug(f"Current time is {now} and DAILY_SCHEDULE_TIME (in UTC) is {daily_schedule_time}")
   34  
   35      next_schedule = now.replace(
   36          hour=daily_schedule_time.hour, minute=daily_schedule_time.minute, second=0, microsecond=0
   37      )
   38      delta = next_schedule - now
   39      if delta < timedelta(0):
   40          next_schedule = next_schedule + timedelta(days=1)
   41          delta = next_schedule - now
   42  
   43      hours_until, seconds_reminder = divmod(delta.total_seconds(), 3600)
   44      minutes_until, seconds_reminder = divmod(seconds_reminder, 60)
   45      seconds_until = round(seconds_reminder)
   46      logger.debug("Time left: %02d:%02d:%02d", hours_until, minutes_until, seconds_until)
   47  
   48      target_time = next_schedule.replace(microsecond=0, second=0)
   49      logger.info("Daily tasks scheduled for %s", str(target_time))
   50  
   51      wait_seconds = delta.total_seconds()
   52      await asyncio.sleep(wait_seconds)
   53      await run_daily()
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py`

- Symbol: `SchedulerService.start`, lines 21–27
- Anchor, line 27: `asyncio.create_task(schedule_daily())`
- Reason: starts it

```python
   21      @staticmethod
   22      async def start():
   23          await run_minutely()
   24          await run_hourly()
   25  
   26          # Wait to trigger our daily run until our given "daily time", so having asyncio handle it.
   27>         asyncio.create_task(schedule_daily())
```

Verdict: Approved

Notes: Approved. `schedule_daily` computes the next configured UTC schedule time, sleeps until it, and then starts `run_daily`; `SchedulerService.start` launches that scheduling coroutine.

## m16 — function_behavior (heldout)

Label hash: 5b5e7d1570dded3a

**Question:** How are uploads that are too large rejected?

**Proposed as answerable:** yes

**Proposed answer:** BodySizeLimitMiddleware checks Content-Length and also counts streamed bytes, answering 413.

**Possible ambiguity (label author):** WRONG LINE: the anchor 'Request body is too large' first occurs at line 9, in BodyTooLargeError, not in BodySizeLimitMiddleware._reject (lines 63-65). Correct with edits: anchor on a line inside _reject. 

**Grade 2** — `mealie/middleware/body_size_limit.py`

- Symbol: `BodySizeLimitMiddleware.__call__`, lines 26–61
- Anchor, line 43: `received += len(message.get`
- Reason: the check

```python
   26      async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
   27          if scope["type"] != "http":
   28              await self.app(scope, receive, send)
   29              return
   30  
   31          for name, value in scope["headers"]:
   32              if name == b"content-length" and value.isdigit() and int(value) > self.max_body_size:
   33                  await self._reject(scope, receive, send)
   34                  return
   35  
   36          received = 0
   37          response_started = False
   38  
   39          async def limited_receive() -> Message:
   40              nonlocal received
   41              message = await receive()
   42              if message["type"] == "http.request":
   43>                 received += len(message.get("body", b""))
   44                  if received > self.max_body_size:
   45                      raise BodyTooLargeError()
   46              return message
   47  
   48          async def tracking_send(message: Message) -> None:
   49              nonlocal response_started
   50              if message["type"] == "http.response.start":
   51                  response_started = True
   52              await send(message)
   53  
   54          try:
   55              await self.app(scope, limited_receive, tracking_send)
   56          except BodyTooLargeError:
   57              # Routes that read the body themselves, rather than through FastAPI's parsing, let the
   58              # error escape the app's exception handlers.
   59              if response_started:
   60                  raise
   61              await self._reject(scope, receive, send)
```

**Grade 1** — `mealie/middleware/body_size_limit.py`

- Symbol: `BodySizeLimitMiddleware._reject`, lines 63–65
- Anchor, line 9: `Request body is too large`
- Reason: the 413 response
- **WARNING: the anchor line is outside this symbol, so the recorded line is wrong.**

```python
   63      async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
   64          response = JSONResponse({"detail": "Request body is too large"}, status_code=HTTP_413_CONTENT_TOO_LARGE)
   65          await response(scope, receive, send)
```

Verdict: Correct with edits

Notes: Correct with edits. The grade-2 reference to `BodySizeLimitMiddleware.__call__` is appropriate. The grade-1 anchor is invalid: line 9 belongs to `BodyTooLargeError`, not `_reject`. Replace it with a line inside `_reject`, e.g. line 64 (`response = JSONResponse(...)`) or line 65 (`await response(...)`). See [the pinned source](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/middleware/body_size_limit.py#L63-L65).

## m17 — function_behavior (dev)

Label hash: 1e7e0aab8c08cea9

**Question:** How are two shopping list entries combined into one?

**Proposed as answerable:** yes

**Proposed answer:** merge_items converts units, sums quantities, joins notes and merges recipe references.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/household_services/shopping_lists.py`

- Symbol: `ShoppingListService.merge_items`, lines 103–160
- Anchor, line 109: `Takes an item and merges it into an already-existing item`
- Reason: the merge

```python
  103      def merge_items(
  104          self,
  105          from_item: ShoppingListItemCreate | ShoppingListItemUpdateBulk,
  106          to_item: ShoppingListItemCreate | ShoppingListItemUpdateBulk | ShoppingListItemOut,
  107      ) -> ShoppingListItemUpdate:
  108          """
  109>         Takes an item and merges it into an already-existing item, then returns a copy
  110  
  111          Attributes of the `to_item` take priority over the `from_item`, except extras with overlapping keys
  112          """
  113  
  114          to_item_unit = self._unit_of(to_item)
  115          from_item_unit = self._unit_of(from_item)
  116          if to_item_unit and to_item_unit.standard_unit and from_item_unit and from_item_unit.standard_unit:
  117              merged_qty, merged_unit = merge_quantity_and_unit(
  118                  from_item.quantity or 0, from_item_unit, to_item.quantity or 0, to_item_unit
  119              )
  120              self._convert_recipe_quantities(from_item, from_item_unit, merged_unit)
  121              self._convert_recipe_quantities(to_item, to_item_unit, merged_unit)
  122              to_item.quantity = merged_qty
  123              to_item.unit_id = merged_unit.id
  124              to_item.unit = merged_unit
  125  
  126          else:
  127              # No conversion needed, just sum the quantities
  128              to_item.quantity += from_item.quantity
  129  
  130          if to_item.note != from_item.note:
  131              to_item.note = " | ".join([note for note in [to_item.note, from_item.note] if note])
  132  
  133          if from_item.note and to_item.note != from_item.note:
  134              notes: set[str] = set(to_item.note.split(" | ")) if to_item.note else set()
  135              notes.add(from_item.note)
  136              to_item.note = " | ".join([note for note in notes if note])
  137  
  138          if to_item.extras and from_item.extras:
  139              to_item.extras.update(from_item.extras)
  140  
  141          updated_refs = {ref.recipe_id: ref for ref in from_item.recipe_references}
  142          for to_ref in to_item.recipe_references:
  143              if to_ref.recipe_id not in updated_refs:
  144                  updated_refs[to_ref.recipe_id] = to_ref
  145                  continue
  146  
  147              # merge recipe scales
  148              base_ref = updated_refs[to_ref.recipe_id]
  149  
  150              # if the scale is missing we assume it's 1 for backwards compatibility
  151              # if the scale is 0 we leave it alone
  152              if base_ref.recipe_scale is None:
  153                  base_ref.recipe_scale = 1
  154  
  155              if to_ref.recipe_scale is None:
  156                  to_ref.recipe_scale = 1
  157  
  158              base_ref.recipe_scale += to_ref.recipe_scale
  159  
  160          return to_item.cast(ShoppingListItemUpdate, recipe_references=list(updated_refs.values()))
```

**Grade 1** — `mealie/services/household_services/shopping_lists.py`

- Symbol: `ShoppingListService.can_merge`, lines 56–82
- Anchor, line 56: `def can_merge`
- Reason: the precondition

```python
   56>     def can_merge(self, item1: ShoppingListItemBase, item2: ShoppingListItemBase) -> bool:
   57          """Check to see if this item can be merged with another item"""
   58  
   59          if any(
   60              [
   61                  item1.checked,
   62                  item2.checked,
   63                  item1.food_id != item2.food_id,
   64              ]
   65          ):
   66              return False
   67  
   68          # check if units match or if they're compatable
   69          if item1.unit_id != item2.unit_id:
   70              item1_unit = self._unit_of(item1)
   71              item2_unit = self._unit_of(item2)
   72              if not (item1_unit and item1_unit.standard_unit):
   73                  return False
   74              if not (item2_unit and item2_unit.standard_unit):
   75                  return False
   76  
   77              uc = UnitConverter()
   78              if not uc.can_convert(item1_unit.standard_unit, item2_unit.standard_unit):
   79                  return False
   80  
   81          # if foods match, we can merge, otherwise compare the notes
   82          return bool(item1.food_id) or item1.note == item2.note
```

Verdict: Approved

Notes: Approved. `merge_items` implements the merge and `can_merge` supplies the precondition. Its exact grade-1 reference overlaps m04's held-out grade-2 reference; retain that overlap disclosure.

## m18 — function_behavior (heldout)

Label hash: 16a3193d4f321268

**Question:** What happens to a password reset link after its lifetime is over?

**Proposed as answerable:** yes

**Proposed answer:** _get_valid_token rejects it and an hourly or daily task purges old rows.

**Possible ambiguity (label author):** The proposed answer says 'hourly or daily'. start_scheduler registers purge_password_reset_tokens as a DAILY job, and that registration is not referenced. Likely needs an edit.

**Grade 2** — `mealie/services/user_services/password_reset_service.py`

- Symbol: `PasswordResetService._get_valid_token`, lines 46–55
- Anchor, line 51: `lifetime = timedelta(hours=self.settings.PASSWORD_RESET_TOKEN_TIME)`
- Reason: rejects expired tokens

```python
   46      def _get_valid_token(self, token: str) -> PasswordResetModel | None:
   47          token_row = self.db.session.scalars(
   48              select(PasswordResetModel).where(PasswordResetModel.token == token)
   49          ).one_or_none()
   50  
   51>         lifetime = timedelta(hours=self.settings.PASSWORD_RESET_TOKEN_TIME)
   52          if token_row is None or datetime.now(UTC) - token_row.created_at > lifetime:
   53              return None
   54  
   55          return token_row
```

**Grade 1** — `mealie/services/scheduler/tasks/purge_password_reset.py`

- Symbol: `purge_password_reset_tokens`, lines 13–23
- Anchor, line 14: `Purges tokens older than`
- Reason: deletes them

```python
   13  def purge_password_reset_tokens():
   14>     """Purges tokens older than the password reset token lifetime"""
   15      logger.debug("purging password reset tokens")
   16      limit = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=get_app_settings().PASSWORD_RESET_TOKEN_TIME)
   17  
   18      with session_context() as session:
   19          stmt = delete(PasswordResetModel).filter(PasswordResetModel.created_at <= limit)
   20          session.execute(stmt)
   21          session.commit()
   22          session.close()
   23          logger.info("password reset tokens purged")
```

Verdict: Correct with edits

Notes: Correct with edits. `_get_valid_token` rejects expired tokens, but the cleanup task is registered as a DAILY job, not “hourly or daily”. Change the answer to say the token is rejected on use and old rows are purged by the daily `purge_password_reset_tokens` job. Add `mealie/app.py` around line 135 as evidence of daily registration. See [the pinned scheduler registration](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/app.py#L135-L142).

## m19 — cross_file (dev)

Label hash: 823089ad61a8f0bc

**Question:** Trace a username and password login from the HTTP endpoint to the issued token

**Proposed as answerable:** yes

**Proposed answer:** get_token -> get_auth_provider -> CredentialsProvider.authenticate -> get_access_token.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/routes/auth/auth.py`

- Symbol: `get_token`, lines 246–276
- Anchor, line 262: `auth_provider = get_auth_provider(session, data)`
- Reason: the endpoint

```python
  246  @public_router.post("/token")
  247  def get_token(
  248      request: Request,
  249      response: Response,
  250      data: CredentialsRequestForm = Depends(),
  251      session: Session = Depends(generate_session),
  252  ):
  253      if "x-forwarded-for" in request.headers:
  254          ip = request.headers["x-forwarded-for"]
  255          if "," in ip:  # if there are multiple IPs, the first one is canonically the true client
  256              ip = str(ip.split(",")[0])
  257      else:
  258          # request.client should never be null, except sometimes during testing
  259          ip = request.client.host if request.client else "unknown"
  260  
  261      try:
  262>         auth_provider = get_auth_provider(session, data)
  263          auth = auth_provider.authenticate()
  264      except UserLockedOut as e:
  265          logger.error(f"User is locked out from {ip}")
  266          raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="User is locked out") from e
  267  
  268      if not auth:
  269          logger.error(f"Incorrect username or password from {ip}")
  270          raise HTTPException(
  271              status_code=status.HTTP_401_UNAUTHORIZED,
  272          )
  273  
  274      access_token, duration = auth
  275      set_session_cookie(response, request, access_token, duration, data.remember_me)
  276      return MealieAuthToken.respond(access_token, duration)
```

**Grade 1** — `mealie/core/security/security.py`

- Symbol: `get_auth_provider`, lines 29–36
- Anchor, line 29: `def get_auth_provider`
- Reason: chooses the provider

```python
   29> def get_auth_provider(session: Session, data: CredentialsRequestForm) -> AuthProvider:
   30      settings = get_app_settings()
   31  
   32      credentials_request = CredentialsRequest(**data.__dict__)
   33      if settings.LDAP_ENABLED:
   34          return LDAPProvider(session, credentials_request)
   35  
   36      return CredentialsProvider(session, credentials_request)
```

**Grade 2** — `mealie/core/security/providers/credentials_provider.py`

- Symbol: `CredentialsProvider.authenticate`, lines 24–56
- Anchor, line 25: `Attempt to authenticate a user given a username and password`
- Reason: checks the password

```python
   24      def authenticate(self) -> tuple[str, timedelta] | None:
   25>         """Attempt to authenticate a user given a username and password"""
   26          settings = get_app_settings()
   27          db = get_repositories(self.session, group_id=None, household_id=None)
   28          user = self.try_get_user(self.data.username)
   29  
   30          if not user:
   31              self.verify_fake_password()
   32              return None
   33  
   34          if user.auth_method != AuthMethod.MEALIE:
   35              self.verify_fake_password()
   36              self._logger.warning(
   37                  "Found user but their auth method is not 'Mealie'. Unable to continue with credentials login"
   38              )
   39              return None
   40  
   41          if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS or user.is_locked:
   42              raise UserLockedOut()
   43  
   44          if not CredentialsProvider.verify_password(self.data.password, user.password):
   45              user.login_attemps += 1
   46              db.users.update(user.id, user)
   47  
   48              if user.login_attemps >= settings.SECURITY_MAX_LOGIN_ATTEMPTS:
   49                  user_service = UserService(db)
   50                  user_service.lock_user(user)
   51  
   52              return None
   53  
   54          user.login_attemps = 0
   55          user = db.users.update(user.id, user)
   56          return self.get_access_token(user, self.data.remember_me)  # type: ignore
```

**Grade 1** — `mealie/core/security/providers/auth_provider.py`

- Symbol: `AuthProvider.get_access_token`, lines 24–31
- Anchor, line 24: `def get_access_token`
- Reason: mints the token

```python
   24>     def get_access_token(self, user: PrivateUser, remember_me: bool = False) -> tuple[str, timedelta]:
   25          """Mints a session token for a user who has just been authenticated.
   26  
   27          Every session lasts `TOKEN_TIME`. Remember-me decides whether the client keeps the token past
   28          the end of the browser session, not how long it is valid for, so it travels on the token as
   29          the `rme` claim for the client to act on — and survives refreshes intact.
   30          """
   31          return create_access_token({"sub": str(user.id), "rme": remember_me})
```

Verdict: Approved

Notes: Approved. The route selects an auth provider, the credentials provider authenticates, and successful authentication calls `get_access_token`.

## m20 — cross_file (heldout)

Label hash: 1c5d72abbfbf4ffe

**Question:** Which maintenance jobs are registered at startup and what runs them?

**Proposed as answerable:** yes

**Proposed answer:** start_scheduler registers daily/minutely/hourly callbacks; SchedulerService runs them.

**Possible ambiguity (label author):** run_hourly and run_minutely are not referenced; decide whether 'which maintenance jobs' needs them.

**Grade 2** — `mealie/app.py`

- Symbol: `start_scheduler`, lines 134–154
- Anchor, line 135: `SchedulerRegistry.register_daily(`
- Reason: registration

```python
  134  async def start_scheduler():
  135>     SchedulerRegistry.register_daily(
  136          tasks.purge_expired_tokens,
  137          tasks.purge_group_registration,
  138          tasks.purge_password_reset_tokens,
  139          tasks.purge_group_data_exports,
  140          tasks.create_mealplan_timeline_events,
  141          tasks.delete_old_checked_list_items,
  142      )
  143  
  144      SchedulerRegistry.register_minutely(
  145          tasks.post_group_webhooks,
  146      )
  147  
  148      SchedulerRegistry.register_hourly(
  149          tasks.locked_user_reset,
  150      )
  151  
  152      SchedulerRegistry.print_jobs()
  153  
  154      await SchedulerService.start()
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py`

- Symbol: `SchedulerService.start`, lines 21–27
- Anchor, line 22: `async def start():`
- Reason: starts the loops

```python
   21      @staticmethod
   22>     async def start():
   23          await run_minutely()
   24          await run_hourly()
   25  
   26          # Wait to trigger our daily run until our given "daily time", so having asyncio handle it.
   27          asyncio.create_task(schedule_daily())
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py`

- Symbol: `run_daily`, lines 63–67
- Anchor, line 66: `for func in SchedulerRegistry._daily:`
- Reason: runs callbacks

```python
   63  @repeat_every(minutes=MINUTES_DAY, wait_first=False, logger=logger)
   64  def run_daily():
   65      logger.debug("Running daily callbacks")
   66>     for func in SchedulerRegistry._daily:
   67          _scheduled_task_wrapper(func)
```

Verdict: Correct with edits

Notes: Correct with edits. The current expected answer says only that daily/minutely/hourly callbacks are registered; the question asks which maintenance jobs are registered and how they run. Either narrow the question to “How are the maintenance callback groups registered and started?” or list the actual daily jobs (`purge_expired_tokens`, `purge_group_registration`, `purge_password_reset_tokens`, `purge_group_data_exports`, `create_mealplan_timeline_events`, `delete_old_checked_list_items`), minutely job (`post_group_webhooks`) and hourly job (`locked_user_reset`). Add references for `run_hourly` and `run_minutely` as well as `run_daily`. See [app.py](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/app.py#L135-L150) and [scheduler_service.py](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/services/scheduler/scheduler_service.py#L20-L27).

## m21 — cross_file (dev)

Label hash: e69148b518ddd9c9

**Question:** How does a mealplan webhook get from the scheduler to the outgoing HTTP request?

**Proposed as answerable:** yes

**Proposed answer:** post_group_webhooks dispatches on the event bus; listeners publish through WebhookPublisher.

**Possible ambiguity (label author):** WebhookEventListener.publish_to_subscribers, the link between dispatch and publisher, is not referenced. Likely a missing reference.

**Grade 2** — `mealie/services/scheduler/tasks/post_webhooks.py`

- Symbol: `post_group_webhooks`, lines 24–79
- Anchor, line 27: `Post webhook events to specified group`
- Reason: the scheduled task

```python
   24  def post_group_webhooks(
   25      start_dt: datetime | None = None, group_id: UUID4 | None = None, household_id: UUID4 | None = None
   26  ) -> None:
   27>     """Post webhook events to specified group, or all groups"""
   28  
   29      global last_ran
   30  
   31      # if not specified, start the query at the last time the service ran
   32      start_dt = start_dt or last_ran
   33  
   34      # end the query at the current time
   35      last_ran = end_dt = datetime.now(UTC)
   36  
   37      if group_id is None:
   38          # publish the webhook event to each group's event bus
   39  
   40          with session_context() as session:
   41              repos = get_repositories(session)
   42              groups_data = repos.groups.page_all(PaginationQuery(page=1, per_page=-1))
   43              group_ids = [group.id for group in groups_data.items]
   44  
   45      else:
   46          group_ids = [group_id]
   47  
   48      """
   49      At this time only mealplan webhooks are supported. To add support for more types,
   50      add a dispatch event for that type here (e.g. EventDocumentType.recipe_bulk_report) and
   51      handle the webhook data in the webhook event bus listener
   52      """
   53  
   54      event_type = EventTypes.webhook_task
   55      event_document_data = EventWebhookData(
   56          document_type=EventDocumentType.mealplan,
   57          operation=EventOperation.info,
   58          webhook_start_dt=start_dt,
   59          webhook_end_dt=end_dt,
   60      )
   61  
   62      for group_id in group_ids:
   63          if household_id is None:
   64              with session_context() as session:
   65                  household_repos = get_repositories(session, group_id=group_id)
   66                  households_data = household_repos.households.page_all(PaginationQuery(page=1, per_page=-1))
   67                  household_ids = [household.id for household in households_data.items]
   68          else:
   69              household_ids = [household_id]
   70  
   71          for household_id in household_ids:
   72              event_bus = EventBusService()
   73              event_bus.dispatch(
   74                  integration_id=INTERNAL_INTEGRATION_ID,
   75                  group_id=group_id,
   76                  household_id=household_id,
   77                  event_type=event_type,
   78                  document_data=event_document_data,
   79              )
```

**Grade 1** — `mealie/services/event_bus_service/event_bus_service.py`

- Symbol: `EventBusService._publish_event`, lines 63–67
- Anchor, line 64: `Publishes the event to all listeners`
- Reason: fan-out

```python
   63      def _publish_event(self, event: Event, group_id: UUID4, household_id: UUID4) -> None:
   64>         """Publishes the event to all listeners"""
   65          for listener in self._get_listeners(group_id, household_id):
   66              if subscribers := listener.get_subscribers(event):
   67                  listener.publish_to_subscribers(event, subscribers)
```

**Grade 2** — `mealie/services/event_bus_service/publisher.py`

- Symbol: `WebhookPublisher.publish`, lines 55–70
- Anchor, line 62: `r = safehttp.post(`
- Reason: the request

```python
   55      def publish(self, event: Event, notification_urls: list[str]):
   56          from mealie.core.config import get_app_settings
   57          from mealie.pkgs import safehttp
   58  
   59          event_payload = jsonable_encoder(event)
   60          settings = get_app_settings()
   61          for url in notification_urls:
   62>             r = safehttp.post(
   63                  url,
   64                  json=event_payload,
   65                  timeout=15,
   66                  allow_hosts=settings.http_allow_list,
   67                  deny_hosts=settings.http_disallow_list,
   68              )
   69              if self.hard_fail:
   70                  r.raise_for_status()
```

Verdict: Correct with edits

Notes: Correct with edits. The references skip the listener that connects event-bus fan-out to the webhook publisher, and the task reference is anchored to its docstring rather than its dispatch call. Add the `EventBusService.dispatch` call in `post_webhooks.py` (around lines 72–73) and `WebhookEventListener.publish_to_subscribers` in `event_bus_listeners.py` (lines 151 onward), which handles mealplan data and calls its `WebhookPublisher`. The existing publisher reference supports the final HTTP POST. See [the pinned listener source](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/services/event_bus_service/event_bus_listeners.py#L137-L175).

## m22 — cross_file (heldout)

Label hash: 4e369166f71ef5f9

**Question:** How is a password reset email produced and delivered?

**Proposed as answerable:** yes

**Proposed answer:** PasswordResetService.send_reset_email builds the link; EmailService renders; DefaultEmailSender sends over SMTP.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/user_services/password_reset_service.py`

- Symbol: `PasswordResetService.send_reset_email`, lines 57–68
- Anchor, line 58: `Never raises: callers run this in the background`
- Reason: builds the link

```python
   57      def send_reset_email(self, email: str, accept_language: str | None = None) -> None:
   58>         """Never raises: callers run this in the background and must not leak account existence."""
   59          try:
   60              token_entry = self.generate_reset_token(email)
   61              if token_entry is None:
   62                  return
   63  
   64              email_service = EmailService(locale=accept_language)
   65              reset_url = f"{self.settings.BASE_URL}/reset-password/?token={token_entry.token}"
   66              email_service.send_forgot_password(email, reset_url)
   67          except Exception:
   68              self.logger.exception("failed to send password reset email")
```

**Grade 2** — `mealie/services/email/email_service.py`

- Symbol: `EmailService.send_forgot_password`, lines 47–56
- Anchor, line 47: `def send_forgot_password`
- Reason: composes the message

```python
   47>     def send_forgot_password(self, address: str, reset_password_url: str) -> bool:
   48          forgot_password = EmailTemplate(
   49              subject=self.translator.t("emails.password.subject"),
   50              header_text=self.translator.t("emails.password.header_text"),
   51              message_top=self.translator.t("emails.password.message_top"),
   52              message_bottom=self.translator.t("emails.password.message_bottom"),
   53              button_link=reset_password_url,
   54              button_text=self.translator.t("emails.password.button_text"),
   55          )
   56          return self.send_email(address, forgot_password)
```

**Grade 1** — `mealie/services/email/email_senders.py`

- Symbol: `DefaultEmailSender.send`, lines 133–165
- Anchor, line 137: `message = Message(`
- Reason: sends it

```python
  133      def send(self, email_to: str, subject: str, html: str) -> bool:
  134          if self.settings.SMTP_FROM_EMAIL is None or self.settings.SMTP_FROM_NAME is None:
  135              raise ValueError("SMTP_FROM_EMAIL and SMTP_FROM_NAME must be set in the config file.")
  136  
  137>         message = Message(
  138              subject=subject,
  139              html=html,
  140              mail_from_name=self.settings.SMTP_FROM_NAME,
  141              mail_from_address=self.settings.SMTP_FROM_EMAIL,
  142          )
  143  
  144          if self.settings.SMTP_HOST is None or self.settings.SMTP_PORT is None:
  145              raise ValueError("SMTP_HOST, SMTP_PORT must be set in the config file.")
  146  
  147          smtp_options = EmailOptions(
  148              self.settings.SMTP_HOST,
  149              int(self.settings.SMTP_PORT),
  150              tls=self.settings.SMTP_AUTH_STRATEGY.upper() == "TLS" if self.settings.SMTP_AUTH_STRATEGY else False,
  151              ssl=self.settings.SMTP_AUTH_STRATEGY.upper() == "SSL" if self.settings.SMTP_AUTH_STRATEGY else False,
  152          )
  153  
  154          if self.settings.SMTP_USER:
  155              smtp_options.username = self.settings.SMTP_USER
  156          if self.settings.SMTP_PASSWORD:
  157              smtp_options.password = self.settings.SMTP_PASSWORD
  158  
  159          response = message.send(to=email_to, smtp=smtp_options)
  160          self.logger.debug(f"send email result: {response}")
  161  
  162          if not response.success:
  163              self.logger.error(f"send email error: {response}")
  164  
  165          return response.success
```

Verdict: Approved

Notes: Approved. The reset service builds the reset URL, `EmailService` constructs and sends the template, and `DefaultEmailSender` constructs the SMTP message.

## m23 — api_routing (dev)

Label hash: 7119a8d9856279a8

**Question:** Which endpoint imports many recipe URLs at once?

**Proposed as answerable:** yes

**Proposed answer:** POST /create/url/bulk, returning 202 and a report id.

**Possible ambiguity (label author):** WRONG LINE: the anchor first occurs at line 248, in parse_recipe_url, not in parse_recipe_url_bulk (lines 524-538). The docstring is copied between the two routes. Correct with edits: anchor on a line unique to the bulk route.

**Grade 2** — `mealie/routes/recipe/recipe_crud_routes.py`

- Symbol: `RecipeController.parse_recipe_url_bulk`, lines 524–538
- Anchor, line 248: `Takes in a URL and attempts to scrape data`
- Reason: the route
- **WARNING: the anchor line is outside this symbol, so the recorded line is wrong.**

```python
  524      @router.post("/create/url/bulk", status_code=202)
  525      def parse_recipe_url_bulk(self, bulk: RecipeUrlBulkCreate, bg_tasks: BackgroundTasks):
  526          """Takes in a URL and attempts to scrape data and load it into the database"""
  527          bulk_scraper = RecipeBulkScraperService(self.service, self.repos, self.group, self.translator)
  528          report_id = bulk_scraper.get_report_id()
  529          bg_tasks.add_task(bulk_scraper.scrape, bulk)
  530  
  531          self.publish_event(
  532              event_type=EventTypes.recipe_created,
  533              document_data=EventRecipeBulkReportData(operation=EventOperation.create, report_id=report_id),
  534              group_id=self.group_id,
  535              household_id=self.household_id,
  536          )
  537  
  538          return {"reportId": report_id}
```

**Grade 1** — `mealie/services/scraper/recipe_bulk_scraper.py`

- Symbol: `RecipeBulkScraperService.scrape`, lines 82–130
- Anchor, line 83: `sem = asyncio.Semaphore(3)`
- Reason: the background work

```python
   82      async def scrape(self, urls: RecipeUrlBulkCreate) -> None:
   83>         sem = asyncio.Semaphore(3)
   84  
   85          async def _do(url: str) -> RecipeDraft | None:
   86              async with sem:
   87                  try:
   88                      recipe, extras = await create_from_html(url, self.repos, self.translator)
   89                      if extras:
   90                          ctx = ScraperContext(self.repos)
   91                          recipe.tools = [ToolDraft.model_validate(tool) for tool in extras.use_tools(ctx)]
   92                      return recipe
   93                  except Exception as e:
   94                      self.service.logger.error(f"failed to scrape url during bulk url import {url}")
   95                      self.service.logger.exception(e)
   96                      self._add_error_entry(f"failed to scrape url {url}", str(e))
   97                      return None
   98  
   99          if self.report is None:
  100              self.get_report_id()
  101          tasks = [_do(b.url) for b in urls.imports]
  102          results = await asyncio.gather(*tasks, return_exceptions=True)
  103          for b, recipe in zip(urls.imports, results, strict=True):
  104              if not recipe or isinstance(recipe, BaseException):
  105                  continue
  106  
  107              if b.tags:
  108                  recipe.tags = b.tags
  109  
  110              if b.categories:
  111                  recipe.recipe_category = b.categories
  112  
  113              try:
  114                  self.service.create_one(recipe)
  115              except Exception as e:
  116                  self.service.logger.error(f"Failed to save recipe to database during bulk url import {b.url}")
  117                  self.service.logger.exception(e)
  118                  self._add_error_entry(f"Failed to save recipe to database during bulk url import {b.url}", str(e))
  119                  continue
  120  
  121              self.report_entries.append(
  122                  ReportEntryCreate(
  123                      report_id=self.report.id,
  124                      success=True,
  125                      message=f"Successfully imported recipe {recipe.name}",
  126                      exception="",
  127                  )
  128              )
  129  
  130          self._save_all_entries()
```

Verdict: Correct with edits

Notes: Correct with edits. The current anchor at line 248 first occurs in `parse_recipe_url`, not `parse_recipe_url_bulk`, because the docstring is duplicated. Anchor the grade-2 reference on the unique bulk-route decorator at line 524 (`@router.post("/create/url/bulk", status_code=202)`) or the `parse_recipe_url_bulk` signature at line 525. The service reference at line 83 is appropriate. See [the pinned bulk route](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/routes/recipe/recipe_crud_routes.py#L524-L535).

## m24 — api_routing (heldout)

Label hash: 9b1fc67a1ba8a849

**Question:** Which route lets a client exchange a still valid session token for a new one?

**Proposed as answerable:** yes

**Proposed answer:** The refresh route in routes/auth/auth.py; long-lived API tokens are refused.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/routes/auth/auth.py`

- Symbol: `refresh_token`, lines 449–479
- Anchor, line 456: `Exchange a valid session token for a fresh one`
- Reason: the route

```python
  449  @user_router.post("/refresh")
  450  async def refresh_token(
  451      request: Request,
  452      response: Response,
  453      current_user: PrivateUser = Depends(get_current_user),
  454      token: str = Depends(get_auth_token),
  455  ):
  456>     """Exchange a valid session token for a fresh one.
  457  
  458      The new token carries over the remember-me choice recorded on the old one, so refreshing doesn't
  459      downgrade a remembered session to one that dies with the browser.
  460      """
  461      try:
  462          payload = jwt.decode(token, settings.SECRET, algorithms=[security.ALGORITHM])
  463      except PyJWTError as e:
  464          raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED) from e
  465  
  466      if payload.get("long_token"):
  467          # A long-lived API token is revocable by its owner; exchanging one for a session token would
  468          # produce a credential that survives that revocation.
  469          raise HTTPException(
  470              status_code=status.HTTP_400_BAD_REQUEST,
  471              detail="API tokens cannot be exchanged for a session token",
  472          )
  473  
  474      remember_me = bool(payload.get("rme", False))
  475      access_token, duration = security.create_access_token({"sub": str(current_user.id), "rme": remember_me})
  476      set_session_cookie(response, request, access_token, duration, remember_me)
  477      if id_token := request.cookies.get(OIDC_ID_TOKEN_COOKIE_NAME):
  478          set_oidc_id_token_cookie(response, request, id_token, duration, remember_me)
  479      return MealieAuthToken.respond(access_token, duration)
```

Verdict: Approved

Notes: Approved. The refresh endpoint exchanges a valid session token and explicitly refuses long-lived API tokens.

## m25 — api_routing (dev)

Label hash: b837d097e8817df4

**Question:** What happens when the client logs out?

**Proposed as answerable:** yes

**Proposed answer:** Session and OIDC cookies are cleared and the identity provider end-session URL is returned.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/routes/auth/auth.py`

- Symbol: `logout`, lines 482–497
- Anchor, line 488: `end_session_url = await oidc_end_session_url(request)`
- Reason: the route

```python
  482  @user_router.post("/logout")
  483  async def logout(
  484      request: Request,
  485      response: Response,
  486      accept_language: Annotated[str | None, Header()] = None,
  487  ):
  488>     end_session_url = await oidc_end_session_url(request)
  489  
  490      # Clearing a cookie only works when the attributes match the ones it was set with, which the old
  491      # bare delete_cookie() call didn't manage for embedded (partitioned, SameSite=None) deployments.
  492      response.set_cookie(SESSION_COOKIE_NAME, "", max_age=0, expires=0, **session_cookie_attrs(request))
  493      response.set_cookie(OIDC_ID_TOKEN_COOKIE_NAME, "", max_age=0, expires=0, **oidc_id_token_cookie_attrs(request))
  494  
  495      translator = get_locale_provider(accept_language)
  496      # The frontend sends the browser here when it's set, so the IdP ends its session too
  497      return {"message": translator.t("notifications.logged-out"), "redirect_url": end_session_url}
```

**Grade 1** — `mealie/routes/auth/auth.py`

- Symbol: `oidc_end_session_url`, lines 198–228
- Anchor, line 198: `async def oidc_end_session_url`
- Reason: the IdP URL

```python
  198> async def oidc_end_session_url(request: Request) -> str | None:
  199      """Where to send the browser so the IdP ends its session too (OpenID Connect RP-Initiated Logout).
  200  
  201      Only sessions that signed in through OIDC have the ID token cookie, so it marks which ones to end.
  202      """
  203      id_token = request.cookies.get(OIDC_ID_TOKEN_COOKIE_NAME)
  204      if not (settings.OIDC_SIGNOUT_ENABLED and oauth and id_token):
  205          return None
  206  
  207      client = oauth.create_client("oidc")
  208      try:
  209          metadata = await client.load_server_metadata()
  210      except (httpx.HTTPError, ValueError) as e:
  211          # Mealie's own logout still has to succeed when the IdP is unreachable or sends invalid metadata
  212          logger.warning("[OIDC] Could not load the IdP's metadata to end its session: %s", e)
  213          return None
  214  
  215      if not metadata.get("end_session_endpoint"):
  216          # The IdP doesn't support RP-Initiated Logout
  217          return None
  218  
  219      # The login page: with OIDC_AUTO_REDIRECT it goes on to the IdP's login page, which now asks for credentials
  220      # because the IdP's session has ended; otherwise it shows Mealie's login form with the OIDC button
  221      post_logout_redirect_uri = oidc_login_redirect_url(request)
  222      # Authlib also adds a `state`, which the IdP passes back to the login page, where it's ignored
  223      logout = await client.create_logout_url(
  224          post_logout_redirect_uri=post_logout_redirect_uri,
  225          id_token_hint=id_token,
  226          client_id=client.client_id,
  227      )
  228      return logout["url"]
```

Verdict: Approved

Notes: Approved. Logout clears the session and OIDC cookies and returns the optional IdP end-session redirect URL.

## m26 — api_routing (heldout)

Label hash: f4d8c393218787ef

**Question:** Where are all the API route groups assembled into the application?

**Proposed as answerable:** yes

**Proposed answer:** routes/__init__.py includes each router; app.api_routers mounts them.

**Possible ambiguity (label author):** The grade 2 reference in routes/__init__.py is module-level code, so it is matched to that file's summary chunks, not to a symbol.

**Grade 2** — `mealie/routes/__init__.py`

- Symbol: `(module level)`
- Anchor, line 23: `router.include_router(auth.router)`
- Reason: includes the groups

```python
   18  )
   19  
   20  router = APIRouter(prefix="/api")
   21  
   22  router.include_router(app.router)
   23> router.include_router(auth.router)
   24  router.include_router(users.router)
   25  router.include_router(households.router)
   26  router.include_router(groups.router)
   27  router.include_router(recipe.router)
   28  router.include_router(organizers.router)
   29  router.include_router(shared.router)
   30  router.include_router(comments.router)
   31  router.include_router(parser.router)
   32  router.include_router(unit_and_foods.router)
   33  router.include_router(admin.router)
   34  router.include_router(validators.router)
   35  router.include_router(explore.router)
```

**Grade 2** — `mealie/app.py`

- Symbol: `api_routers`, lines 157–163
- Anchor, line 157: `def api_routers`
- Reason: mounts them

```python
  157> def api_routers():
  158      app.include_router(router)
  159      app.include_router(media_router)
  160      app.include_router(utility_routes.router)
  161  
  162      if settings.PRODUCTION and not settings.TESTING:
  163          spa.mount_spa(app)
```

Verdict: Approved

Notes: Approved. The module-level `router.include_router(...)` calls are valid evidence even though the reference has no symbol name; `app.api_routers` then mounts the aggregate router and utility routes.

## m27 — database (dev)

Label hash: 7c022f6aa83fa350

**Question:** How is paging applied to list queries?

**Proposed as answerable:** yes

**Proposed answer:** add_pagination_to_query applies the filter, counts distinct keys, orders, limits and offsets.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/repos/repository_generic.py`

- Symbol: `RepositoryGeneric.add_pagination_to_query`, lines 378–440
- Anchor, line 380: `Adds pagination data to an existing query`
- Reason: the implementation

```python
  378      def add_pagination_to_query(self, query: Select, pagination: PaginationQuery) -> tuple[Select, int, int]:
  379          """
  380>         Adds pagination data to an existing query.
  381  
  382          :returns:
  383              - query - modified query with pagination data
  384              - count - total number of records (without pagination)
  385              - total_pages - the total number of pages in the query
  386          """
  387  
  388          if pagination.query_filter:
  389              try:
  390                  query_filter_builder = QueryFilterBuilder(pagination.query_filter)
  391                  query = query_filter_builder.filter_query(query, model=self.model, column_aliases=self.column_aliases)
  392  
  393              except ValueError as e:
  394                  self.logger.error(e)
  395                  raise HTTPException(status_code=400, detail=str(e)) from e
  396  
  397          # Only a join can repeat a row, so a query on the model's table alone needs no DISTINCT. With a
  398          # join, distinct on the primary key counts the same rows as distinct on the whole row, without
  399          # comparing every column (long text fields included) of every matching row.
  400          primary_key = inspect(self.model).primary_key
  401          rows = query.order_by(None).with_only_columns(*primary_key)
  402          if rows.get_final_froms() != [self.model.__table__]:
  403              rows = rows.distinct()
  404          count_query = select(func.count()).select_from(rows.subquery())
  405          count = self.session.scalar(count_query)
  406          if not count:
  407              count = 0
  408  
  409          # interpret -1 as "get_all"
  410          limit: int | None = pagination.per_page
  411          if pagination.per_page == -1:
  412              pagination.per_page = count
  413              limit = None
  414  
  415          try:
  416              total_pages = ceil(count / pagination.per_page)
  417          except ZeroDivisionError:
  418              total_pages = 0
  419  
  420          # interpret -1 as "last page"
  421          if pagination.page == -1:
  422              pagination.page = total_pages
  423  
  424          # failsafe for user input error
  425          if pagination.page < 1:
  426              pagination.page = 1
  427  
  428          offset = (pagination.page - 1) * pagination.per_page
  429          # A query that is already ordered (e.g. by search relevance) keeps random as a tiebreaker only,
  430          # so it has to go through the full ORDER BY.
```

**Grade 1** — `mealie/repos/repository_generic.py`

- Symbol: `RepositoryGeneric.page_all`, lines 328–376
- Anchor, line 328: `def page_all(`
- Reason: the caller

```python
  328>     def page_all(
  329          self,
  330          pagination: PaginationQuery,
  331          override=None,
  332          search: str | None = None,
  333          extra_filter: ColumnElement[bool] | None = None,
  334      ) -> PaginationBase[Schema]:
  335          """
  336          pagination is a method to interact with the filtered database table and return a paginated result
  337          using the PaginationBase that provides several data points that are needed to manage pagination
  338          on the client side. This method does utilize the _filter_build method to ensure that the results
  339          are filtered by the group id when applicable.
  340  
  341          NOTE: When you provide an override you'll need to manually type the result of this method
  342          as the override, as the type system is not able to infer the result of this method.
  343          """
  344          eff_schema = override or self.schema
  345          # Copy this, because calling methods (e.g. tests) might rely on it not getting mutated
  346          pagination_result = pagination.model_copy()
  347          q = self._query(override_schema=eff_schema, with_options=False)
  348  
  349          fltr = self._filter_builder()
  350          q = q.filter_by(**fltr)
  351          if extra_filter is not None:
  352              q = q.filter(extra_filter)
  353          if search:
  354              q = self.add_search_to_query(q, eff_schema, search)
  355  
  356          if not pagination_result.order_by and not search:
  357              # default ordering if not searching
  358              pagination_result.order_by = "created_at"
  359  
  360          q, count, total_pages = self.add_pagination_to_query(q, pagination_result)
  361  
  362          # Apply options late, so they do not get used for counting
  363          q = q.options(*eff_schema.loader_options())
  364          try:
  365              data = self.session.execute(q).unique().scalars().all()
  366          except Exception as e:
  367              self._log_exception(e)
  368              self.session.rollback()
  369              raise e
  370          return PaginationBase(
  371              page=pagination_result.page,
  372              per_page=pagination_result.per_page,
  373              total=count,
  374              total_pages=total_pages,
  375              items=[eff_schema.model_validate(s) for s in data],
  376          )
```

Verdict: Approved

Notes: Approved. `page_all` applies the scope/search filters and calls `add_pagination_to_query`; that method applies query filters, calculates the count (distinct primary keys where joins require it), and applies pagination.

## m28 — database (heldout)

Label hash: 27defb5f1ce87d73

**Question:** How is the SQLAlchemy engine and session factory created?

**Proposed as answerable:** yes

**Proposed answer:** sql_global_init builds the engine; session_context yields managed sessions.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/db/db_setup.py`

- Symbol: `sql_global_init`, lines 48–57
- Anchor, line 48: `def sql_global_init`
- Reason: creates them

```python
   48> def sql_global_init(db_url: str):
   49      connect_args = {}
   50      if "sqlite" in db_url:
   51          connect_args["check_same_thread"] = False
   52  
   53      engine = sa.create_engine(db_url, echo=False, connect_args=connect_args, pool_pre_ping=True, future=True)
   54  
   55      SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
   56  
   57      return SessionLocal, engine
```

**Grade 1** — `mealie/db/db_setup.py`

- Symbol: `session_context`, lines 63–77
- Anchor, line 66: `provides a managed session`
- Reason: uses them

```python
   63  @contextmanager
   64  def session_context() -> Generator[Session]:
   65      """
   66>     session_context() provides a managed session to the database that is automatically
   67      closed when the context is exited. This is the preferred method of accessing the
   68      database.
   69  
   70      Note: use `generate_session` when using the `Depends` function from FastAPI
   71      """
   72      global SessionLocal
   73      sess = SessionLocal()
   74      try:
   75          yield sess
   76      finally:
   77          sess.close()
```

Verdict: Approved

Notes: Approved. `sql_global_init` creates the SQLAlchemy engine and `SessionLocal` factory; `session_context` yields a managed session and closes it.

## m29 — database (dev)

Label hash: 87924160df599b01

**Question:** How can SQLite be switched to write-ahead logging?

**Proposed as answerable:** yes

**Proposed answer:** SQLITE_MIGRATE_JOURNAL_WAL makes a connect listener set PRAGMA journal_mode=WAL.

**Possible ambiguity (label author):** The SQLITE_MIGRATE_JOURNAL_WAL setting in core/settings/settings.py is not referenced.

**Grade 2** — `mealie/db/db_setup.py`

- Symbol: `set_sqlite_pragma_journal_wal`, lines 15–30
- Anchor, line 29: `PRAGMA journal_mode=WAL`
- Reason: sets it

```python
   15  @listens_for(Engine, "connect")
   16  def set_sqlite_pragma_journal_wal(dbapi_connection, connection_record):
   17      """
   18      Automatically enables SQLite's WAL journal mode if the setting is activated.
   19  
   20      This is a persistent setting, so turning it off down the line doesn't revert back to the original journal mode.
   21  
   22      Write-Ahead-Log enables sqlite to be used concurrently by multiple readers and writers (writes still happen
   23      sequentially).
   24      """
   25      global settings
   26      if settings.DB_ENGINE != "sqlite" or not settings.SQLITE_MIGRATE_JOURNAL_WAL:
   27          return
   28      cursor = dbapi_connection.cursor()
   29>     cursor.execute("PRAGMA journal_mode=WAL")
   30      cursor.close()
```

Verdict: Correct with edits

Notes: Correct with edits. The `db_setup.py` reference shows the connect listener and `PRAGMA journal_mode=WAL`, but the label also needs the configuration field that controls it. Add `mealie/core/settings/settings.py` line 310 for `SQLITE_MIGRATE_JOURNAL_WAL` (and optionally the `DB_ENGINE` guard).

## m30 — database (heldout)

Label hash: 6382c79d41492ef9

**Question:** How does a repository make sure queries only see the current household's rows?

**Proposed as answerable:** yes

**Proposed answer:** Household/group repositories require ids; _filter_builder adds them to queries.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/repos/repository_generic.py`

- Symbol: `RepositoryGeneric._filter_builder`, lines 88–96
- Anchor, line 88: `def _filter_builder`
- Reason: adds the filter

```python
   88>     def _filter_builder(self, **kwargs) -> dict[str, Any]:
   89          dct = {}
   90          if self.group_id:
   91              dct["group_id"] = self.group_id
   92  
   93          if self.household_id:
   94              dct["household_id"] = self.household_id
   95  
   96          return {**dct, **kwargs}
```

**Grade 2** — `mealie/repos/repository_generic.py`

- Symbol: `HouseholdRepositoryGeneric.__init__`, lines 560–577
- Anchor, line 576: `household_id must be set`
- Reason: requires the scope

```python
  560      def __init__(
  561          self,
  562          session: Session,
  563          primary_key: str,
  564          sql_model: type[Model],
  565          schema: type[Schema],
  566          *,
  567          group_id: UUID4 | None | NotSet,
  568          household_id: UUID4 | None | NotSet,
  569      ) -> None:
  570          super().__init__(session, primary_key, sql_model, schema)
  571          if isinstance(group_id, NotSet):
  572              raise ValueError("group_id must be set")
  573          self._group_id = group_id or None
  574  
  575          if isinstance(household_id, NotSet):
  576>             raise ValueError("household_id must be set")
  577          self._household_id = household_id or None
```

Verdict: Approved

Notes: Approved. `HouseholdRepositoryGeneric` requires group/household scope values, and `_filter_builder` injects those IDs into repository queries.

## m31 — external_integration (dev)

Label hash: 17642e111a48361c

**Question:** How are user supplied URLs stopped from reaching internal network addresses?

**Proposed as answerable:** yes

**Proposed answer:** The safe transport resolves, validates and pins addresses.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `_check_target`, lines 77–131
- Anchor, line 77: `def _check_target`
- Reason: the validation

```python
   77> def _check_target(
   78      url: httpx.URL,
   79      allow: tuple[set[str], list[IPNetwork]],
   80      deny: tuple[set[str], list[IPNetwork]],
   81      log: logging.Logger | None = None,
   82  ) -> list[str] | None:
   83      """Resolve and validate a target URL. Returns the curl RESOLVE pins, or None for an IP literal."""
   84      host = url.host
   85      port = url.port or (443 if url.scheme == "https" else 80)
   86  
   87      try:
   88          literal: IPAddress | None = ipaddress.ip_address(host)
   89      except ValueError:
   90          literal = None
   91  
   92      if literal is not None:
   93          ips: list[IPAddress] = [literal]
   94      else:
   95          try:
   96              infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
   97          except (socket.gaierror, UnicodeError) as e:
   98              # An unencodable hostname (e.g. an over-long label) raises UnicodeError, not
   99              # gaierror. Either way the host is unusable, so it fails as an invalid domain.
  100              raise InvalidDomainError(f"could not resolve host: {host}") from e
  101  
  102          ips = []
  103          seen: set[str] = set()
  104          for info in infos:
  105              addr = str(info[4][0]).split("%")[0]  # drop any IPv6 scope id
  106              if addr not in seen:
  107                  seen.add(addr)
  108                  ips.append(ipaddress.ip_address(addr))
  109  
  110      deny_hosts, deny_networks = deny
  111      if _matches(host, ips, deny_hosts, deny_networks):
  112          _warn(log, url, "target is on the disallow list")
  113          raise InvalidDomainError(f"request blocked by disallow list: {url}")
  114  
  115      allow_hosts, allow_networks = allow
  116      if not _matches(host, ips, allow_hosts, allow_networks):
  117          for ip in ips:
  118              if is_blocked_ip(ip):
  119                  _warn(log, url, f"resolves to non-public address {ip}")
  120                  raise InvalidDomainError(f"invalid request on local resource: {url} -> {ip}")
  121  
  122      if literal is not None:
  123          # curl connects straight to the literal address; nothing to pin.
  124          return None
  125      # Every address goes in one entry: curl keeps a single cached entry per host:port
  126      # ("old addresses discarded"), so separate entries would leave only the last address
  127      # and strand hosts whose first-choice family isn't routable here (e.g. AAAA records
  128      # on a host without IPv6). One comma-joined entry lets curl try them all in order.
  129      # IPv6 addresses are bracketed so their colons can't be read as field separators.
  130      addresses = ",".join(f"[{ip}]" if ip.version == 6 else str(ip) for ip in ips)
  131      return [f"{host}:{port}:{addresses}"]
```

**Grade 2** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `is_blocked_ip`, lines 43–48
- Anchor, line 43: `def is_blocked_ip`
- Reason: which addresses

```python
   43> def is_blocked_ip(ip: IPAddress) -> bool:
   44      """Return True if connecting to this address should never be allowed by default."""
   45      ip = _normalize(ip)
   46      if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
   47          return True
   48      return isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_NETWORK
```

**Grade 1** — `mealie/pkgs/safehttp/transport.py`

- Symbol: `_SafeTransportMixin`, lines 155–202
- Anchor, line 157: `Shared SSRF protection`
- Reason: where applied

```python
  155  class _SafeTransportMixin:
  156      """
  157>     Shared SSRF protection for the sync and async curl transports.
  158  
  159      On each request it resolves the host once, validates every resolved address,
  160      and pins the connection to the validated address(es) via curl's RESOLVE option
  161      so curl cannot re-resolve to a different (e.g. rebound) IP.
  162  
  163      Not safe for concurrent requests on a single transport instance: the pin is
  164      applied through the shared session. Mealie uses a fresh transport per scrape
  165      and per outbound POST, and redirects are followed sequentially.
  166      """
  167  
  168      timeout: int = 15
  169      # set by the curl transport base class this mixin is combined with
  170      _session: Any
  171  
  172      def __init__(
  173          self,
  174          *,
  175          log: logging.Logger | None = None,
  176          allow_hosts: Sequence[str] = (),
  177          deny_hosts: Sequence[str] = (),
  178          timeout: int | None = None,
  179          **kwargs,
  180      ) -> None:
  181          self._log = log
  182          self._allow = _parse_host_list(allow_hosts)
  183          self._deny = _parse_host_list(deny_hosts)
  184          if timeout is not None:
  185              self.timeout = timeout
  186  
  187          super().__init__(**kwargs)
  188  
  189      def _validate(self, request: httpx.Request) -> list[str] | None:
  190          """Validate the request target. Returns the curl RESOLVE pins, or None for an IP literal."""
  191          # Force our timeout onto every request.
  192          request.extensions["timeout"] = httpx.Timeout(self.timeout, pool=self.timeout).as_dict()
  193          return _check_target(request.url, self._allow, self._deny, self._log)
  194  
  195      def _apply_pin(self, resolve: list[str] | None) -> None:
  196          # curl_cffi applies the session's curl_options to each request, so setting
  197          # RESOLVE here pins this request to the address we just validated.
  198          options = self._session.curl_options
  199          if resolve:
  200              options[CurlOpt.RESOLVE] = resolve
  201          else:
  202              options.pop(CurlOpt.RESOLVE, None)
```

Verdict: Approved

Notes: Approved. The safe transport resolves the hostname, checks all resolved addresses against the block rules, and pins the connection to the validated IPs to prevent a re-resolution/rebinding gap.

## m32 — external_integration (heldout)

Label hash: 1b9b9a5f96ca2c66

**Question:** What does the scraper do when a site blocks it as a bot?

**Proposed as answerable:** yes

**Proposed answer:** Rotates browser TLS impersonations, optionally a proxy, then FlareSolverr.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/pkgs/safehttp/fetch.py`

- Symbol: `resilient_fetch`, lines 290–356
- Anchor, line 299: `Fetches a URL while cycling through browser TLS impersonations`
- Reason: the strategy

```python
  290  async def resilient_fetch(
  291      url: str,
  292      *,
  293      method: str = "GET",
  294      timeout: int = SCRAPER_TIMEOUT,
  295      allow_flaresolverr: bool = True,
  296      max_bytes: int | None = None,
  297  ) -> FetchResult | None:
  298      """
  299>     Fetches a URL while cycling through browser TLS impersonations (via httpx-curl-cffi) to
  300      bypass bot-detection systems that fingerprint the TLS handshake (JA3/JA4), such as Cloudflare.
  301  
  302      Impersonations are tried in a randomized order. On a detected challenge/block (a challenge
  303      status code, a ``cf-mitigated`` header, or challenge markers in an otherwise-200 body) the
  304      next fingerprint is tried, with a short jittered backoff for rate-limit statuses. A genuine
  305      error status (e.g. 404) stops the rotation immediately, since a new fingerprint won't help.
  306  
  307      When ``SCRAPER_PROXY_URL`` is configured, requests egress through it: in ``always`` mode every
  308      request uses the proxy; in ``fallback`` mode a direct attempt is made first and the proxy is
  309      only used to retry when every direct impersonation was blocked.
  310  
  311      As a last resort, if the fetch is still blocked and ``SCRAPER_FLARESOLVERR_URL`` is configured,
  312      the request is escalated to FlareSolverr (a headless browser). This only applies to HTML fetches
  313      (``allow_flaresolverr`` and a body-returning method), since FlareSolverr returns HTML, not the
  314      binary content an image download needs.
  315  
  316      The whole operation is bounded by ``SCRAPER_TOTAL_TIMEOUT``, and each attempt's body read is
  317      bounded by ``timeout`` seconds, to mitigate abuse from URLs that serve arbitrarily large content.
  318      Callers that persist what they download should also pass ``max_bytes``, which rejects a body
  319      over that size (raising ``ResponseTooLargeError``) rather than letting time alone bound it.
  320  
  321      Returns a ``FetchResult`` for the first successful response, or ``None`` if every impersonation
  322      was blocked, the server returned a hard error, or the budget was exhausted.
  323      """
  324      logger.debug(f"Fetching URL: {url}")
  325  
  326      read_body = method.upper() != "HEAD"
  327      deadline = time.monotonic() + SCRAPER_TOTAL_TIMEOUT
  328  
  329      settings = get_app_settings()
  330      proxy = settings.SCRAPER_PROXY_URL or None
  331      proxy_first = bool(proxy) and settings.SCRAPER_PROXY_MODE == ScraperProxyMode.always
  332  
  333      result, blocked = await _rotate(
  334          url, method, timeout, read_body, proxy if proxy_first else None, deadline, max_bytes
  335      )
  336      if result is not None:
  337          return result
  338  
  339      # In `fallback` mode, escalate to the proxy only when a direct attempt was blocked (not on a
  340      # hard error, and not if we already used the proxy above).
  341      if blocked and proxy and not proxy_first:
  342          logger.debug("Direct fetch blocked; retrying through configured proxy")
  343          result, blocked = await _rotate(url, method, timeout, read_body, proxy, deadline, max_bytes)
  344          if result is not None:
  345              return result
  346  
  347      # Final escalation: a real browser via FlareSolverr. HTML-only, and only when still blocked.
  348      # Note: the impersonation rotation above always runs first, so its SSRF guard (which rejects
  349      # private target IPs) has already vetted `url` before we hand it to FlareSolverr.
```

**Grade 1** — `mealie/pkgs/safehttp/fetch.py`

- Symbol: `fetch_via_flaresolverr`, lines 274–287
- Anchor, line 274: `async def fetch_via_flaresolverr`
- Reason: last resort

```python
  274> async def fetch_via_flaresolverr(url: str) -> FetchResult | None:
  275      """
  276      Fetches a URL through the configured FlareSolverr instance (a headless browser).
  277  
  278      Returns ``None`` when FlareSolverr is not configured or fails to solve the page.
  279      """
  280      settings = get_app_settings()
  281      if not settings.SCRAPER_FLARESOLVERR_URL:
  282          return None
  283  
  284      solution = await flaresolverr.solve(settings.SCRAPER_FLARESOLVERR_URL, url, settings.SCRAPER_FLARESOLVERR_TIMEOUT)
  285      if solution is None:
  286          return None
  287      return _solution_to_result(solution)
```

Verdict: Approved

Notes: Approved. `resilient_fetch` rotates browser TLS impersonations, uses the configured proxy according to its mode, and can escalate to FlareSolverr for blocked HTML fetches.

## m33 — external_integration (dev)

Label hash: 43e9378fdbedd109

**Question:** How is the AI provider chosen when a request includes an image or audio?

**Proposed as answerable:** yes

**Proposed answer:** _get_provider picks image, audio or default provider.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/openai/openai.py`

- Symbol: `OpenAIService._get_provider`, lines 290–311
- Anchor, line 291: `Select the appropriate provider based on attachment types`
- Reason: the choice

```python
  290      def _get_provider(self, attachments: Sequence[OpenAIAttachment] | None = None) -> AIProviderOut:
  291>         """Select the appropriate provider based on attachment types, falling back to the default."""
  292          has_image = any(isinstance(a, OpenAIImageBase) for a in (attachments or []))
  293          has_audio = any(isinstance(a, OpenAILocalAudio) for a in (attachments or []))
  294  
  295          if has_image and has_audio:
  296              raise ValueError("Cannot process both images and audio in one request")
  297  
  298          if has_image:
  299              if not self.image_provider:
  300                  raise OpenAINotEnabledException("No image provider set")
  301              return self.image_provider
  302  
  303          if has_audio:
  304              if not self.audio_provider:
  305                  raise OpenAINotEnabledException("No audio provider set")
  306              return self.audio_provider
  307  
  308          else:
  309              if not self.default_provider:
  310                  raise OpenAINotEnabledException("No default provider set")
  311              return self.default_provider
```

Verdict: Approved

Notes: Approved. `_get_provider` selects image, audio or default providers and refuses a request containing both image and audio attachments.

## m34 — external_integration (heldout)

Label hash: 799c6e5ae4e12041

**Question:** How is a response from the language model API requested and parsed?

**Proposed as answerable:** yes

**Proposed answer:** _get_raw_response calls chat completions, checks finish reasons and parses the schema.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/openai/openai.py`

- Symbol: `OpenAIService._get_raw_response`, lines 479–522
- Anchor, line 500: `async with client.chat.completions.with_streaming_response.parse(`
- Reason: the call

```python
  479      async def _get_raw_response(
  480          self,
  481          prompt: str,
  482          content: list[dict],
  483          response_schema: type[T],
  484          provider: AIProviderOut,
  485          *,
  486          use_system_message: bool = True,
  487      ) -> T | None:
  488          import openai
  489          from openai.types.chat import ChatCompletion
  490  
  491          client = self.get_client(provider)
  492          messages: list[dict] = []
  493          if use_system_message:
  494              messages.append({"role": "system", "content": prompt})
  495          messages.append({"role": "user", "content": content})
  496          # parse() builds the same response_format payload create() would send, but its
  497          # client-side validation runs as a post_parser that the raw-response path never
  498          # triggers, so we read the body ourselves and let parse_openai_response() below
  499          # do the parsing (e.g. of markdown-fenced JSON the SDK would otherwise discard).
  500>         async with client.chat.completions.with_streaming_response.parse(
  501              messages=messages,
  502              model=provider.model,
  503              response_format=response_schema,
  504          ) as response:
  505              data = json.loads(await response.text())
  506  
  507          # Mealie doesn't use service_tier, and some OpenAI-compatible providers send values
  508          # the SDK model rejects (e.g. Groq's "on_demand"), which would fail the whole response.
  509          if isinstance(data, dict):
  510              data.pop("service_tier", None)
  511          completion = ChatCompletion.model_validate(data)
  512  
  513          for choice in completion.choices:
  514              if choice.finish_reason == "length":
  515                  raise openai.LengthFinishReasonError(completion=completion)
  516              if choice.finish_reason == "content_filter":
  517                  raise openai.ContentFilterFinishReasonError()
  518  
  519          if not completion.choices:
  520              return None
  521  
  522          return response_schema.parse_openai_response(completion.choices[0].message.content)
```

**Grade 1** — `mealie/services/openai/openai.py`

- Symbol: `OpenAIService.get_response`, lines 524–551
- Anchor, line 534: `Send data to OpenAI and return the response`
- Reason: the public wrapper

```python
  524      async def get_response(
  525          self,
  526          prompt: str,
  527          message: str,
  528          *,
  529          response_schema: type[T],
  530          attachments: Sequence[OpenAIAttachment] | None = None,
  531          provider: AIProviderOut | None = None,
  532          use_system_message: bool = True,
  533      ) -> T | None:
  534>         """Send data to OpenAI and return the response message content"""
  535          import openai
  536  
  537          try:
  538              provider = provider or self._get_provider(attachments)
  539              if not use_system_message:
  540                  message = f"{prompt}\n\n{message}"
  541              user_messages: list[dict] = [{"type": "text", "text": message}]
  542              for attachment in attachments or []:
  543                  user_messages.append(attachment.build_message())
  544  
  545              return await self._get_raw_response(
  546                  prompt, user_messages, response_schema, provider, use_system_message=use_system_message
  547              )
  548          except openai.RateLimitError as e:
  549              raise exceptions.RateLimitError(str(e)) from e
  550          except Exception as e:
  551              raise Exception(f"OpenAI Request Failed. {e.__class__.__name__}: {e}") from e
```

Verdict: Approved

Notes: Approved. `_get_raw_response` calls the chat-completions parsing path, validates the returned completion, checks finish reasons and parses the requested response schema; `get_response` is the caller.

## m35 — configuration (dev)

Label hash: ea1c995a431286bf

**Question:** How long does a login token stay valid and can it be changed?

**Proposed as answerable:** yes

**Proposed answer:** TOKEN_TIME, 48 hours by default, minimum 1, capped at 400 days.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/core/settings/settings.py`

- Symbol: `AppSettings.validate_token_time`, lines 167–173
- Anchor, line 171: `TOKEN_TIME must be at least 1 hour`
- Reason: the bounds

```python
  167      @field_validator("TOKEN_TIME")
  168      @classmethod
  169      def validate_token_time(cls, v: int) -> int:
  170          if v < 1:
  171>             raise ValueError("TOKEN_TIME must be at least 1 hour")
  172          # Certain browsers (webkit) have issues with very long-lived cookies, so we limit to 400 days
  173          return min(v, 400 * 24)
```

**Grade 1** — `mealie/core/security/providers/auth_provider.py`

- Symbol: `AuthProvider.get_access_token`, lines 24–31
- Anchor, line 27: `Every session lasts `TOKEN_TIME``
- Reason: how it applies

```python
   24      def get_access_token(self, user: PrivateUser, remember_me: bool = False) -> tuple[str, timedelta]:
   25          """Mints a session token for a user who has just been authenticated.
   26  
   27>         Every session lasts `TOKEN_TIME`. Remember-me decides whether the client keeps the token past
   28          the end of the browser session, not how long it is valid for, so it travels on the token as
   29          the `rme` claim for the client to act on — and survives refreshes intact.
   30          """
   31          return create_access_token({"sub": str(user.id), "rme": remember_me})
```

Verdict: Approved

Notes: Approved. `TOKEN_TIME` defaults to 48 hours, has a 1-hour minimum and is capped at 400 days; token creation uses the configured duration.

## m36 — configuration (heldout)

Label hash: a0051688f61fe802

**Question:** What decides whether SQLite or Postgres is used?

**Proposed as answerable:** yes

**Proposed answer:** DB_ENGINE, via db_provider_factory, which rejects other values.

**Possible ambiguity (label author):** The DB_ENGINE setting and the call to db_provider_factory in settings.py are not referenced.

**Grade 2** — `mealie/core/settings/db_providers.py`

- Symbol: `db_provider_factory`, lines 83–91
- Anchor, line 83: `def db_provider_factory`
- Reason: the decision

```python
   83> def db_provider_factory(provider_name: str, data_dir: Path, env_file: Path, env_encoding="utf-8") -> AbstractDBProvider:
   84      # Documented engines are only sqlite and postgres. Anything else used to
   85      # fall through to SQLite, so a typo such as "postgress" started a Postgres
   86      # deployment on a local file and reported success.
   87      if provider_name == "postgres":
   88          return PostgresProvider(_env_file=env_file, _env_file_encoding=env_encoding)
   89      if provider_name == "sqlite":
   90          return SQLiteProvider(data_dir=data_dir)
   91      raise ValueError(f"DB_ENGINE must be 'sqlite' or 'postgres', got {provider_name!r}")
```

Verdict: Correct with edits

Notes: Correct with edits. The factory implementation is referenced, but the two missing links are the `AppSettings.DB_ENGINE` field and the call that passes it into `db_provider_factory`. Add `settings.py` line 307 and the factory call around lines 618–619; retain `db_providers.py` around line 83.

## m37 — configuration (dev)

Label hash: 5326587e52455623

**Question:** How is LDAP authentication switched on?

**Proposed as answerable:** yes

**Proposed answer:** LDAP_ENABLED is derived from complete LDAP settings; get_auth_provider then uses LDAPProvider.

**Possible ambiguity (label author):** LDAPProvider itself is not referenced.

**Grade 2** — `mealie/core/security/security.py`

- Symbol: `get_auth_provider`, lines 29–36
- Anchor, line 33: `if settings.LDAP_ENABLED:`
- Reason: uses the flag

```python
   29  def get_auth_provider(session: Session, data: CredentialsRequestForm) -> AuthProvider:
   30      settings = get_app_settings()
   31  
   32      credentials_request = CredentialsRequest(**data.__dict__)
   33>     if settings.LDAP_ENABLED:
   34          return LDAPProvider(session, credentials_request)
   35  
   36      return CredentialsProvider(session, credentials_request)
```

**Grade 2** — `mealie/core/settings/settings.py`

- Symbol: `AppSettings.LDAP_ENABLED`, lines 427–430
- Anchor, line 429: `Validates LDAP settings are all set`
- Reason: derives it

```python
  427      @property
  428      def LDAP_ENABLED(self) -> bool:
  429>         """Validates LDAP settings are all set"""
  430          return self.LDAP_FEATURE.enabled
```

Verdict: Approved

Notes: Approved. `LDAP_ENABLED` is derived from `LDAP_FEATURE`, which requires the feature flag and required LDAP settings; `get_auth_provider` selects `LDAPProvider` when it is enabled. The provider implementation itself is not necessary to answer this configuration-selection question.

## m38 — configuration (heldout)

Label hash: eaef91c0e75b6591

**Question:** Are the application secrets written to the startup log?

**Proposed as answerable:** yes

**Proposed answer:** No: SECRET, SESSION_SECRET, DB_URL and DB_PROVIDER are excluded.

**Possible ambiguity (label author):** 'Application secrets' is broad: SMTP, LDAP and OIDC passwords are typed MaskedNoneString and masked rather than excluded. The answer and references do not cover that.

**Grade 2** — `mealie/app.py`

- Symbol: `lifespan_fn`, lines 56–103
- Anchor, line 80: `"SESSION_SECRET",`
- Reason: the exclusion list

```python
   56  @asynccontextmanager
   57  async def lifespan_fn(_: FastAPI) -> AsyncGenerator[None]:
   58      """
   59      lifespan_fn controls the startup and shutdown of the FastAPI Application.
   60      This function is called when the FastAPI application starts and stops.
   61  
   62      See FastAPI documentation for more information:
   63        - https://fastapi.tiangolo.com/advanced/events/
   64      """
   65      logger.info("start: database initialization")
   66      import mealie.db.init_db as init_db
   67  
   68      init_db.main()
   69      logger.info("end: database initialization")
   70  
   71      await start_scheduler()
   72  
   73      logger.info("-----SYSTEM STARTUP-----")
   74      logger.info("------APP SETTINGS------")
   75      logger.info(
   76          settings.model_dump_json(
   77              indent=4,
   78              exclude={
   79                  "SECRET",
   80>                 "SESSION_SECRET",
   81                  "DB_URL",  # replace by DB_URL_PUBLIC for logs
   82                  "DB_PROVIDER",
   83              },
   84          )
   85      )
   86      logger.info("------APP FEATURES------")
   87      logger.info("--------==SMTP==--------")
   88      logger.info(settings.SMTP_FEATURE)
   89      logger.info("--------==LDAP==--------")
   90      logger.info(settings.LDAP_FEATURE)
   91      logger.info("--------==OIDC==--------")
   92      logger.info(settings.OIDC_FEATURE)
   93      logger.info("------------------------")
   94  
   95      if settings.branding.logo_path and not settings.branding.logo_file:
   96          logger.warning(
   97              f'BRANDING_LOGO_PATH="{settings.branding.logo_path}" is not a readable image file '
   98              f"({', '.join(sorted(branding.ALLOWED_IMAGE_SUFFIXES))}); falling back to the default logo"
   99          )
  100  
  101      yield
  102  
  103      logger.info("-----SYSTEM SHUTDOWN----- \n")
```

Verdict: Correct with edits

Notes: Correct with edits — substantive security finding. The proposed “No” answer is false/incomplete. Startup logs `settings.model_dump_json()` while excluding only `SECRET`, `SESSION_SECRET`, `DB_URL` and `DB_PROVIDER` ([app.py](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/app.py#L76-L82)). Some settings use `MaskedNoneString` and serialize as `*****` ([settings.py](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/core/settings/settings.py#L63-L70)), but `REVERSE_PROXY_AUTH_SECRET` is a plain `str | None` ([line 504](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/core/settings/settings.py#L504-L511)) and `SCRAPER_PROXY_URL` is a plain string that may contain `user:pass` ([line 536](https://github.com/mealie-recipes/mealie/blob/43922816a2b8a06c232a7c290e3f9bf58caa831b/mealie/core/settings/settings.py#L536-L538)). If configured, these values appear to be included in the startup dump in plaintext. Correct the answer and add references for the logger, masking serializer and both unmasked fields. Treat this as a separate upstream security issue to report; this dataset review does not fix it.

## m39 — error_handling (dev)

Label hash: 457a6d846a0baa30

**Question:** What happens if one scraping strategy throws an exception?

**Proposed as answerable:** yes

**Proposed answer:** It is logged and the next strategy is tried; a failed enrichment keeps the scraped recipe.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/scraper/recipe_scraper.py`

- Symbol: `RecipeScraper._scrape_with_strategies`, lines 117–169
- Anchor, line 144: `Failed to scrape HTML with`
- Reason: the fallback

```python
  117      async def _scrape_with_strategies(
  118          self,
  119          strategies: list[type[ABCScraperStrategy]],
  120          url: str,
  121          html: str,
  122          resolved_url: str | None,
  123          on_progress: Callable[[str], Awaitable[None]] | None = None,
  124          include_tags: bool = False,
  125          include_categories: bool = False,
  126      ) -> tuple[RecipeDraft, ScrapedExtras] | tuple[None, None]:
  127          for ScraperClass in strategies:
  128              scraper = ScraperClass(
  129                  url,
  130                  self.translator,
  131                  self.repos,
  132                  raw_html=html,
  133                  include_tags=include_tags,
  134                  include_categories=include_categories,
  135                  resolved_url=resolved_url,
  136              )
  137              if not scraper.can_scrape():
  138                  self.logger.debug(f"Skipping {scraper.__class__.__name__}")
  139                  continue
  140  
  141              try:
  142                  result = await scraper.parse(on_progress=on_progress)
  143              except Exception:
  144>                 self.logger.exception(f"Failed to scrape HTML with {scraper.__class__.__name__}")
  145                  result = None
  146  
  147              if result is None or result[0] is None:
  148                  continue
  149  
  150              recipe_result, extras = result
  151              try:
  152                  recipe = cleaner.clean(recipe_result, self.translator)
  153              except Exception:
  154                  self.logger.exception(f"Failed to clean recipe data from {scraper.__class__.__name__}")
  155                  continue
  156  
  157              if not ScraperClass.uses_ai and self._should_enrich():
  158                  await self._enrich(
  159                      recipe,
  160                      extras,
  161                      url,
  162                      resolved_url,
  163                      on_progress=on_progress,
  164                      resolve_organizers=include_tags or include_categories,
  165                  )
  166  
  167              return recipe, extras
  168  
  169          return None, None
```

**Grade 1** — `mealie/services/scraper/recipe_scraper.py`

- Symbol: `RecipeScraper._enrich`, lines 176–216
- Anchor, line 207: `keeping it as scraped`
- Reason: enrichment failures

```python
  176      async def _enrich(
  177          self,
  178          recipe: RecipeDraft,
  179          extras: ScrapedExtras,
  180          url: str,
  181          resolved_url: str | None,
  182          on_progress: Callable[[str], Awaitable[None]] | None = None,
  183          resolve_organizers: bool = False,
  184      ) -> None:
  185          """
  186          Runs the import workflow's enrichment steps over a recipe that was scraped without AI.
  187  
  188          The recipe is refined in place. Organizers are reported back through `extras`, replacing
  189          any the page declared, so the caller applies them the same way as with every other strategy.
  190          """
  191  
  192          ctx = WorkflowContext(
  193              input=WorkflowInput(url=url),
  194              resolved_url=resolved_url,
  195              options=WorkflowOptions(resolve_organizers=resolve_organizers, attach_organizers=False),
  196              repos=self.repos,
  197              translator=self.translator,
  198              ai=OpenAIService(self.repos),
  199              on_progress=on_progress,
  200              draft_recipe=recipe,
  201          )
  202  
  203          try:
  204              await RecipeImportWorkflow(ENRICHMENT_WORKFLOW_STEPS).run(ctx)
  205          except Exception:
  206              # an unenriched recipe is still a successful import
  207>             self.logger.exception("Failed to enrich scraped recipe, keeping it as scraped")
  208              return
  209  
  210          if not ctx.organizer_names:
  211              return
  212  
  213          if tags := cleaner.clean_tags(ctx.organizer_names.tags):
  214              extras.set_tags(tags)
  215          if categories := cleaner.clean_categories(ctx.organizer_names.categories):
  216              extras.set_categories(categories)
```

Verdict: Correct with edits

Notes: Correct with edits. For a scraper-strategy exception, `_scrape_with_strategies` logs the exception, sets the result to `None`, and continues to the next strategy. The `_enrich` failure reference at line 207 describes a separate post-scrape enrichment path, not a strategy throwing. Remove that reference and the enrichment clause from the answer; say that the loop tries the next strategy and returns no recipe if none succeeds.

## m40 — error_handling (heldout)

Label hash: 164f488af63d233d

**Question:** Which custom exceptions get translated error messages for API clients?

**Proposed as answerable:** yes

**Proposed answer:** PermissionDenied, NoEntryFound, IntegrityError, RecursiveRecipe.

**Possible ambiguity (label author):** Incomplete and partly wrong: IntegrityError is SQLAlchemy's, not custom, and RecipeController._error_message also translates RateLimitError, VideoDownloadError, OpenAIServiceError and others. Ambiguous question.

**Grade 2** — `mealie/core/exceptions.py`

- Symbol: `mealie_registered_exceptions`, lines 90–100
- Anchor, line 90: `def mealie_registered_exceptions`
- Reason: the mapping

```python
   90> def mealie_registered_exceptions(t: Translator) -> dict:
   91      """
   92      This function returns a dictionary of all the globally registered exceptions in the Mealie application.
   93      """
   94  
   95      return {
   96          PermissionDenied: t.t("exceptions.permission-denied"),
   97          NoEntryFound: t.t("exceptions.no-entry-found"),
   98          IntegrityError: t.t("exceptions.integrity-error"),
   99          RecursiveRecipe: t.t("exceptions.recursive-recipe-link"),
  100      }
```

Verdict: Ambiguous

Notes: Ambiguous. `mealie_registered_exceptions()` is a global mapping of four types, including SQLAlchemy's `IntegrityError` (not a custom Mealie exception). Separately, `RecipeController.handle_exceptions()` maps other exception types, and `_error_message()` for recipe import maps still others (`RateLimitError`, `VideoDownloadError`, `OpenAIServiceError`, etc.). “Which custom exceptions get translated error messages for API clients?” therefore has no single complete answer. Rewrite it to scope explicitly to `mealie_registered_exceptions()`, for example: “Which exception types are included in Mealie's global registered-exceptions mapping?” and state that `IntegrityError` is SQLAlchemy's exception.

## m41 — error_handling (dev)

Label hash: 0ae26d95120163f4

**Question:** What happens when a scheduled task raises an error?

**Proposed as answerable:** yes

**Proposed answer:** The wrapper logs it so the other tasks still run.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/scheduler/scheduler_service.py`

- Symbol: `_scheduled_task_wrapper`, lines 56–60
- Anchor, line 60: `Error in scheduled task func`
- Reason: the handling

```python
   56  def _scheduled_task_wrapper(callable):
   57      try:
   58          callable()
   59      except Exception as e:
   60>         logger.error("Error in scheduled task func='%s': exception='%s'", callable.__name__, e)
```

Verdict: Approved

Notes: Approved. `_scheduled_task_wrapper` catches and logs a callback exception instead of propagating it; the caller's loop can proceed to later registered callbacks.

## m42 — error_handling (heldout)

Label hash: e9fea43d11a40d55

**Question:** How are request validation errors reported while developing?

**Proposed as answerable:** yes

**Proposed answer:** register_debug_handler returns 422 with the message and logs it; not installed in production.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/routes/handlers.py`

- Symbol: `register_debug_handler`, lines 18–31
- Anchor, line 18: `def register_debug_handler`
- Reason: the handler

```python
   18> def register_debug_handler(app: FastAPI):
   19      settings = get_app_settings()
   20  
   21      if settings.PRODUCTION and not settings.TESTING:
   22          return
   23  
   24      @app.exception_handler(RequestValidationError)
   25      async def validation_exception_handler(request: Request, exc: RequestValidationError):
   26          exc_str = f"{exc}".replace("\n", " ").replace("   ", " ")
   27          log_wrapper(request, exc)
   28          content = {"status_code": status.HTTP_422_UNPROCESSABLE_CONTENT, "message": exc_str, "data": None}
   29          return JSONResponse(content=content, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)
   30  
   31      return validation_exception_handler
```

Verdict: Approved

Notes: Approved. In non-production mode, the debug handler catches `RequestValidationError`, logs it and returns a 422 response containing the validation message.

## m43 — architecture (dev)

Label hash: fd40e080a2ce618a

**Question:** What order are the HTTP middlewares added in?

**Proposed as answerable:** yes

**Proposed answer:** GZip, session, locale context, body size limit, and CORS outside production.

**Possible ambiguity (label author):** 'Added in' means source order; Starlette runs middleware in the reverse order. Check the wording.

**Grade 2** — `mealie/app.py`

- Symbol: `(module level)`
- Anchor, line 115: `app.add_middleware(GZipMiddleware`
- Reason: module level setup

```python
  110      docs_url=settings.DOCS_URL,
  111      lifespan=lifespan_fn,
  112  )
  113  
  114  # Level 9 (Starlette's default) took ~2.5x the CPU of level 6 on recipe list pages for ~4% smaller output
  115> app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
  116  app.add_middleware(SessionMiddleware, secret_key=settings.SESSION_SECRET)
  117  app.add_middleware(LocaleContextMiddleware)
  118  app.add_middleware(BodySizeLimitMiddleware, max_body_size=settings.MAX_UPLOAD_SIZE_MB * 1024**2)
  119  
  120  if not settings.PRODUCTION:
  121      allowed_origins = ["http://localhost:3000"]
  122  
  123      app.add_middleware(
  124          CORSMiddleware,
  125          allow_origins=allowed_origins,
  126          allow_credentials=True,
  127          allow_methods=["*"],
  128          allow_headers=["*"],
  129      )
  130  
```

Verdict: Correct with edits

Notes: Correct with edits. The expected answer is the source-code registration order: GZip, Session, LocaleContext, BodySizeLimit, then conditional CORS. Starlette's middleware wrapping means request execution order is the reverse of the registration sequence. Reword the question to explicitly ask for registration order, or include both orders in the expected answer so the benchmark does not penalize a correct runtime-order explanation.

## m44 — architecture (heldout)

Label hash: bb4d64412e2ab7a0

**Question:** How do domain events reach different notification channels?

**Proposed as answerable:** yes

**Proposed answer:** EventBusService dispatches to Apprise and webhook listeners, each with its own publisher.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/event_bus_service/event_bus_service.py`

- Symbol: `EventBusService._get_listeners`, lines 57–61
- Anchor, line 57: `def _get_listeners`
- Reason: the channels

```python
   57>     def _get_listeners(self, group_id: UUID4, household_id: UUID4) -> list[EventListenerBase]:
   58          return [
   59              AppriseEventListener(group_id, household_id),
   60              WebhookEventListener(group_id, household_id),
   61          ]
```

**Grade 2** — `mealie/services/event_bus_service/event_bus_service.py`

- Symbol: `EventBusService.dispatch`, lines 69–99
- Anchor, line 69: `def dispatch(`
- Reason: builds and sends the event

```python
   69>     def dispatch(
   70          self,
   71          integration_id: str,
   72          group_id: UUID4,
   73          household_id: UUID4 | None,
   74          event_type: EventTypes,
   75          document_data: EventDocumentDataBase | None,
   76          message: str = "",
   77      ) -> None:
   78          event = Event(
   79              message=EventBusMessage.from_type(event_type, body=message, translator=self.translator),
   80              event_type=event_type,
   81              integration_id=integration_id,
   82              document_data=document_data,
   83          )
   84  
   85          if not household_id:
   86              if not self.session:
   87                  raise ValueError("Session is required if household_id is not provided")
   88  
   89              repos = get_repositories(self.session, group_id=group_id)
   90              households = repos.households.page_all(PaginationQuery(page=1, per_page=-1)).items
   91              household_ids = [household.id for household in households]
   92          else:
   93              household_ids = [household_id]
   94  
   95          for household_id in household_ids:
   96              if self.bg:
   97                  self.bg.add_task(self._publish_event, event=event, group_id=group_id, household_id=household_id)
   98              else:
   99                  self._publish_event(event, group_id, household_id)
```

Verdict: Correct with edits

Notes: Correct with edits. `_get_listeners` and `dispatch` show event-bus fan-out, but the refs do not show that the two listeners are paired with different publishers. Add `event_bus_listeners.py`: `AppriseEventListener` construction/publish (`ApprisePublisher`, around lines 74–90) and `WebhookEventListener` construction/publish (`WebhookPublisher`, lines 137–175). Keep `event_bus_service.py` for the dispatch/fan-out step.

## m45 — architecture (dev)

Label hash: 128bf6e55a6330dc

**Question:** How can a different ingredient parsing engine be selected?

**Proposed as answerable:** yes

**Proposed answer:** get_parser returns the OpenAI, NLP or brute force parser.

**Possible ambiguity (label author):** none noticed

**Grade 2** — `mealie/services/parser_services/ingredient_parser.py`

- Symbol: `get_parser`, lines 323–334
- Anchor, line 327: `returns an ingredient parser based on the string enum value`
- Reason: the factory

```python
  323  def get_parser(
  324      parser: RegisteredParser, group_id: UUID4, session: Session, translator: Translator
  325  ) -> ABCIngredientParser:
  326      """
  327>     get_parser returns an ingredient parser based on the string enum value
  328      passed in.
  329      """
  330      if parser == RegisteredParser.openai:
  331          from .openai import OpenAIParser
  332  
  333          return OpenAIParser(group_id, session, translator)
  334      return __registrar.get(parser, NLPParser)(group_id, session, translator)
```

Verdict: Correct with edits

Notes: Correct with edits. `get_parser` has the special OpenAI branch and the registry lookup, but the current reference anchored at line 327 does not show the registry mapping. Add `ingredient_parser.py` lines 317–320, which map `RegisteredParser.nlp` to `NLPParser` and `RegisteredParser.brute` to `BruteForceParser`; retain `get_parser` for the OpenAI special case and fallback.

## m46 — unanswerable (dev)

Label hash: ff8262b82c671712

**Question:** How does Mealie process credit card payments for premium plans?

**Proposed as answerable:** no

**Proposed answer:** Not in this repository.

**Proposed reason it is unanswerable:** Mealie has no billing or payment code.

**Possible ambiguity (label author):** Searched all indexed files for payment, billing, stripe, credit card, premium: nothing.

Verdict: Unanswerable

Notes: Unanswerable. No references are provided, and the indexed snapshot search reported no payment, billing, Stripe, credit-card or premium-plan implementation. This is a reasonable negative control for this repository snapshot.

## m47 — unanswerable (heldout)

Label hash: 5292f7835dde4697

**Question:** Where is the Redis message broker configured for Celery workers?

**Proposed as answerable:** no

**Proposed answer:** Not in this repository.

**Proposed reason it is unanswerable:** There is no Celery or Redis broker; jobs run on an in-process asyncio scheduler.

**Possible ambiguity (label author):** Searched all indexed files for celery, redis, broker: only 'celery' as a vegetable in a locale test.

Verdict: Unanswerable

Notes: Unanswerable. No references are provided, and the indexed snapshot search found no Celery/Redis broker configuration. The repository's visible scheduling mechanism is its own scheduler, not evidence of Celery.

## m48 — unanswerable (dev)

Label hash: 8da45989609725a4

**Question:** What GraphQL schema does the API expose?

**Proposed as answerable:** no

**Proposed answer:** Not in this repository.

**Proposed reason it is unanswerable:** The API is REST only (FastAPI routers).

**Possible ambiguity (label author):** Searched all indexed files for graphql, graphene, strawberry: nothing.

Verdict: Unanswerable

Notes: Unanswerable. No references are provided, and the indexed snapshot search found no GraphQL implementation or schema. This is a reasonable negative control for this repository snapshot.

## m49 — unanswerable (heldout)

Label hash: 2c707f7abf61c8e7

**Question:** How is two factor authentication with TOTP codes verified?

**Proposed as answerable:** no

**Proposed answer:** Not in this repository.

**Proposed reason it is unanswerable:** No TOTP or 2FA implementation was found in the Python sources.

**Possible ambiguity (label author):** Searched all indexed files for totp, two factor, 2fa, mfa, one time pass: nothing. The frontend is not in this snapshot.

Verdict: Unanswerable

Notes: Unanswerable. No references are provided, and the indexed snapshot search found no TOTP/2FA/MFA verification implementation in this snapshot. The fact that the frontend is outside the snapshot should remain disclosed.
