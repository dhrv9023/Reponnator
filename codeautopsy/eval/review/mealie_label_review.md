# Label review: mealie-recipes/mealie v3.33.0

Dataset `mealie-3.33.0-v1`, commit `43922816a2b8a06c232a7c290e3f9bf58caa831b`. Status: **pending human review**.

Questions and labels written by the assistant that implemented the tokenizer, from source reading, after the tokenizer was written and before any retrieval was run on them. Not independently verified.

## How to review

For each question check that the expected answer is right, that each listed location really is evidence for it, that the grade fits (2 answers the question, 1 supports it) and that nothing essential is missing. For an unanswerable question, check that the repository really cannot answer it.

Replace the blank after `Verdict:` with `approve` or `correct`. For `correct`, say what is wrong under it, fix the dataset JSON, then generate this file again. When every verdict is `approve`, run:

```
python -m eval.label_review sign --dataset <dataset.json> --review <this file> --reviewer "Your name"
```

## m01 — exact_symbol (dev)

**Question:** Where is verify_password defined?

**Expected answer:** CredentialsProvider.verify_password, delegating to the configured hasher.

**Grade 2** — `mealie/core/security/providers/credentials_provider.py:67`, symbol `CredentialsProvider.verify_password`: the definition

```python
   64          )
   65  
   66      @staticmethod
   67>     def verify_password(plain_password: str, hashed_password: str) -> bool:
   68          """Compares a plain string to a hashed password"""
   69          return get_hasher().verify(plain_password, hashed_password)
```

**Grade 1** — `mealie/core/security/hasher.py:35`, symbol `BcryptHasher.verify`: what it delegates to in production

```python
   32      def verify(self, password: str, hashed: str) -> bool:
   33          password_bytes = self._get_password_bytes(password)
   34          hashed_bytes = hashed.encode("utf-8")
   35>         return bcrypt.checkpw(password_bytes, hashed_bytes)
   36  
   37  
   38  @lru_cache(maxsize=1)
   39  def get_hasher() -> Hasher:
   40      settings = get_app_settings()
   41  
   42      if settings.TESTING:
   43          return FakeHasher()
   44  
   45      return BcryptHasher()
```

Verdict: ____

## m02 — exact_symbol (heldout)

**Question:** Show me has_recursive_recipe_link

**Expected answer:** RecipeService method that detects cycles through sub-recipe ingredients.

**Grade 2** — `mealie/services/recipe/recipe_service.py:599`, symbol `RecipeService.has_recursive_recipe_link`: the definition

```python
  596  
  597          return new_recipe
  598  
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
```

Verdict: ____

## m03 — exact_symbol (dev)

**Question:** What does is_blocked_ip do?

**Expected answer:** Rejects private, loopback, link-local, multicast, reserved, unspecified and CGNAT addresses.

**Grade 2** — `mealie/pkgs/safehttp/transport.py:43`, symbol `is_blocked_ip`: the definition

```python
   40      return ip
   41  
   42  
   43> def is_blocked_ip(ip: IPAddress) -> bool:
   44      """Return True if connecting to this address should never be allowed by default."""
   45      ip = _normalize(ip)
   46      if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
   47          return True
   48      return isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_NETWORK
   49  
   50  
   51  def _parse_host_list(entries: Sequence[str]) -> tuple[set[str], list[IPNetwork]]:
   52      """Split configured entries into exact hostnames and IP networks (CIDRs)."""
   53      hosts: set[str] = set()
   54      networks: list[IPNetwork] = []
   55      for entry in entries:
   56          cleaned = entry.strip().lower()
   57          if not cleaned:
   58              continue
   59          try:
   60              networks.append(ipaddress.ip_network(cleaned, strict=False))
   61          except ValueError:
```

Verdict: ____

## m04 — exact_symbol (heldout)

**Question:** Explain ShoppingListService.can_merge

**Expected answer:** Items merge only if unchecked, same food, and units equal or convertible; otherwise notes must match.

**Grade 2** — `mealie/services/household_services/shopping_lists.py:56`, symbol `ShoppingListService.can_merge`: the definition

```python
   53              return item.unit
   54          return self.data_matcher.units_by_id.get(item.unit_id) if item.unit_id else None
   55  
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
```

Verdict: ____

## m05 — exact_symbol (dev)

**Question:** What is AsyncSafeTransport?

**Expected answer:** Curl transport that validates the target and pins the IP to block SSRF.

**Grade 2** — `mealie/pkgs/safehttp/transport.py:205`, symbol `AsyncSafeTransport`: the class

```python
  202              options.pop(CurlOpt.RESOLVE, None)
  203  
  204  
  205> class AsyncSafeTransport(_SafeTransportMixin, AsyncCurlTransport):
  206      """Async curl transport that blocks SSRF and pins the connection to a validated IP."""
  207  
  208      async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
  209          resolve = self._validate(request)
  210          self._apply_pin(resolve)
  211          return await super().handle_async_request(request)
  212  
  213  
  214  class SafeTransport(_SafeTransportMixin, CurlTransport):
  215      """Sync counterpart of AsyncSafeTransport for server-initiated POSTs (webhooks, recipe actions)."""
  216  
  217      def handle_request(self, request: httpx.Request) -> httpx.Response:
  218          resolve = self._validate(request)
  219          self._apply_pin(resolve)
  220          return super().handle_request(request)
  221  
  222  
  223  def post(
```

**Grade 1** — `mealie/pkgs/safehttp/transport.py:189`, symbol `_SafeTransportMixin._validate`: validation it inherits

```python
  186  
  187          super().__init__(**kwargs)
  188  
  189>     def _validate(self, request: httpx.Request) -> list[str] | None:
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
  203  
  204  
  205  class AsyncSafeTransport(_SafeTransportMixin, AsyncCurlTransport):
  206      """Async curl transport that blocks SSRF and pins the connection to a validated IP."""
  207  
```

Verdict: ____

## m06 — exact_symbol (heldout)

**Question:** Where is create_from_html?

**Expected answer:** Entry point in services/scraper/scraper.py that turns a URL or HTML into a recipe draft.

**Grade 2** — `mealie/services/scraper/scraper.py:36`, symbol `create_from_html`: the definition

```python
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
```

Verdict: ____

## m07 — partial_identifier (dev)

**Question:** apprise publisher

**Expected answer:** ApprisePublisher sends notifications to Apprise URLs.

**Grade 2** — `mealie/services/event_bus_service/publisher.py:24`, symbol `ApprisePublisher.publish`: the send method

```python
   21          self.hard_fail = hard_fail
   22  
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
```

**Grade 1** — `mealie/services/event_bus_service/publisher.py:16`, symbol `ApprisePublisher.__init__`: its setup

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
   22  
   23      def publish(self, event: Event, notification_urls: list[str]):
   24          """Publishses a list of notification URLs"""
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
```

Verdict: ____

## m08 — partial_identifier (heldout)

**Question:** bulk scraper service

**Expected answer:** RecipeBulkScraperService imports many URLs with bounded concurrency.

**Grade 2** — `mealie/services/scraper/recipe_bulk_scraper.py:83`, symbol `RecipeBulkScraperService.scrape`: the bulk import

```python
   80          self.repos.group_reports.update(self.report.id, self.report)
   81  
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
```

**Grade 1** — `mealie/services/scraper/recipe_bulk_scraper.py:23`, symbol `RecipeBulkScraperService`: the class

```python
   20  from mealie.services.scraper.scraper import create_from_html
   21  
   22  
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
```

Verdict: ____

## m09 — partial_identifier (dev)

**Question:** postgres provider url

**Expected answer:** PostgresProvider.db_url builds the psycopg2 connection URL.

**Grade 2** — `mealie/core/settings/db_providers.py:62`, symbol `PostgresProvider.db_url`: builds the URL

```python
   59  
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
   74  
   75      @property
   76      def db_url_public(self) -> str:
   77          if self.POSTGRES_URL_OVERRIDE:
   78              return "Postgres Url Overridden"
   79  
   80          return f"postgresql://******:******@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB or ''}"
```

**Grade 1** — `mealie/core/settings/db_providers.py:46`, symbol `PostgresProvider._parse_override_url`: override handling

```python
   43  
   44      model_config = SettingsConfigDict(arbitrary_types_allowed=True, extra="allow")
   45  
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
   59  
   60      @property
   61      def db_url(self) -> str:
   62          if self.POSTGRES_URL_OVERRIDE:
   63              return self._parse_override_url(self.POSTGRES_URL_OVERRIDE)
   64  
```

Verdict: ____

## m10 — partial_identifier (heldout)

**Question:** reset locked users task

**Expected answer:** The hourly locked_user_reset task calls UserService.reset_locked_users.

**Grade 2** — `mealie/services/scheduler/tasks/reset_locked_users.py:7`, symbol `locked_user_reset`: the task

```python
    4  from mealie.services.user_services.user_service import UserService
    5  
    6  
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

**Grade 2** — `mealie/services/user_services/user_service.py:16`, symbol `UserService.reset_locked_users`: the logic

```python
   13      def get_locked_users(self) -> list[PrivateUser]:
   14          return self.repos.users.get_locked_users()
   15  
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
   31  
   32      def lock_user(self, user: PrivateUser) -> PrivateUser:
   33          user.locked_at = datetime.now(UTC)
   34          return self.repos.users.update(user.id, user)
```

Verdict: ____

## m11 — partial_identifier (dev)

**Question:** session cookie attrs

**Expected answer:** session_cookie_attrs decides Secure/SameSite attributes; set_session_cookie uses it.

**Grade 2** — `mealie/routes/auth/auth.py:140`, symbol `session_cookie_attrs`: the definition

```python
  137      return forwarded_proto.split(",")[0].strip().lower() == "https"
  138  
  139  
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
  156  
  157  
  158  def set_session_cookie(response: Response, request: Request, token: str, expires_in: timedelta, remember_me: bool):
```

**Grade 1** — `mealie/routes/auth/auth.py:158`, symbol `set_session_cookie`: its main user

```python
  155      }
  156  
  157  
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
  175  
  176  
```

Verdict: ____

## m12 — partial_identifier (heldout)

**Question:** smtp validation settings

**Expected answer:** AppSettings.validate_smtp checks the SMTP fields and reports whether email is enabled.

**Grade 2** — `mealie/core/settings/settings.py:362`, symbol `AppSettings.validate_smtp`: the validator

```python
  359          )
  360  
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
```

**Grade 1** — `mealie/core/settings/settings.py:351`, symbol `AppSettings.SMTP_FEATURE`: the caller

```python
  348  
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
  360  
  361      @staticmethod
  362      def validate_smtp(
  363          host: str | None = None,
  364          port: str | None = None,
  365          from_name: str | None = None,
  366          from_email: str | None = None,
  367          strategy: str | None = None,
  368          user: str | None = None,
  369          password: str | None = None,
```

Verdict: ____

## m13 — function_behavior (dev)

**Question:** What happens when someone enters a wrong password too many times?

**Expected answer:** The attempt counter is incremented; at SECURITY_MAX_LOGIN_ATTEMPTS the user is locked and UserLockedOut is raised afterwards.

**Grade 2** — `mealie/core/security/providers/credentials_provider.py:45`, symbol `CredentialsProvider.authenticate`: counts and locks

```python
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
   57  
   58      def verify_fake_password(self):
   59          # To prevent user enumeration we perform the verify_password computation to ensure
   60          # server side time is relatively constant and not vulnerable to timing attacks.
   61          CredentialsProvider.verify_password(
   62              "abc123cba321",
   63              "$2b$12$JdHtJOlkPFwyxdjdygEzPOtYmdQF5/R5tHxw5Tq8pxjubyLqdIX5i",
```

**Grade 1** — `mealie/services/user_services/user_service.py:32`, symbol `UserService.lock_user`: what locking does

```python
   29  
   30          return unlocked
   31  
   32>     def lock_user(self, user: PrivateUser) -> PrivateUser:
   33          user.locked_at = datetime.now(UTC)
   34          return self.repos.users.update(user.id, user)
   35  
   36      def unlock_user(self, user: PrivateUser) -> PrivateUser:
   37          user.locked_at = None
   38          user.login_attemps = 0
   39          return self.repos.users.update(user.id, user)
```

Verdict: ____

## m14 — function_behavior (heldout)

**Question:** How does login avoid revealing whether a username exists through response timing?

**Expected answer:** A fake bcrypt verification runs when the user is missing or uses another auth method.

**Grade 2** — `mealie/core/security/providers/credentials_provider.py:59`, symbol `CredentialsProvider.verify_fake_password`: the mechanism

```python
   56          return self.get_access_token(user, self.data.remember_me)  # type: ignore
   57  
   58      def verify_fake_password(self):
   59>         # To prevent user enumeration we perform the verify_password computation to ensure
   60          # server side time is relatively constant and not vulnerable to timing attacks.
   61          CredentialsProvider.verify_password(
   62              "abc123cba321",
   63              "$2b$12$JdHtJOlkPFwyxdjdygEzPOtYmdQF5/R5tHxw5Tq8pxjubyLqdIX5i",
   64          )
   65  
   66      @staticmethod
   67      def verify_password(plain_password: str, hashed_password: str) -> bool:
   68          """Compares a plain string to a hashed password"""
   69          return get_hasher().verify(plain_password, hashed_password)
```

**Grade 1** — `mealie/core/security/providers/credentials_provider.py:31`, symbol `CredentialsProvider.authenticate`: where it is used

```python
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
```

Verdict: ____

## m15 — function_behavior (dev)

**Question:** When do the daily background jobs first run after startup?

**Expected answer:** schedule_daily sleeps until DAILY_SCHEDULE_TIME_UTC, then run_daily repeats.

**Grade 2** — `mealie/services/scheduler/scheduler_service.py:32`, symbol `schedule_daily`: computes the wait

```python
   29  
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
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py:27`, symbol `SchedulerService.start`: starts it

```python
   24          await run_hourly()
   25  
   26          # Wait to trigger our daily run until our given "daily time", so having asyncio handle it.
   27>         asyncio.create_task(schedule_daily())
   28  
   29  
   30  async def schedule_daily():
   31      now = datetime.now(UTC)
   32      daily_schedule_time = get_app_settings().DAILY_SCHEDULE_TIME_UTC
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
```

Verdict: ____

## m16 — function_behavior (heldout)

**Question:** How are uploads that are too large rejected?

**Expected answer:** BodySizeLimitMiddleware checks Content-Length and also counts streamed bytes, answering 413.

**Grade 2** — `mealie/middleware/body_size_limit.py:43`, symbol `BodySizeLimitMiddleware.__call__`: the check

```python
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

**Grade 1** — `mealie/middleware/body_size_limit.py:9`, symbol `BodySizeLimitMiddleware._reject`: the 413 response

```python
    6  
    7  class BodyTooLargeError(HTTPException):
    8      def __init__(self) -> None:
    9>         super().__init__(status_code=HTTP_413_CONTENT_TOO_LARGE, detail="Request body is too large")
   10  
   11  
   12  class BodySizeLimitMiddleware:
   13      """
   14      Rejects requests whose body is larger than `max_body_size` bytes with a 413.
   15  
   16      FastAPI reads the body before it resolves dependencies, auth included, so without this an
   17      anonymous client can stream an unbounded upload to disk before getting its 401. The declared
   18      Content-Length is checked up front, and the bytes actually received are counted as well, since
   19      a chunked request declares no length.
   20      """
   21  
   22      def __init__(self, app: ASGIApp, max_body_size: int) -> None:
   23          self.app = app
   24          self.max_body_size = max_body_size
   25  
   26      async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
   27          if scope["type"] != "http":
```

Verdict: ____

## m17 — function_behavior (dev)

**Question:** How are two shopping list entries combined into one?

**Expected answer:** merge_items converts units, sums quantities, joins notes and merges recipe references.

**Grade 2** — `mealie/services/household_services/shopping_lists.py:109`, symbol `ShoppingListService.merge_items`: the merge

```python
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
```

**Grade 1** — `mealie/services/household_services/shopping_lists.py:56`, symbol `ShoppingListService.can_merge`: the precondition

```python
   53              return item.unit
   54          return self.data_matcher.units_by_id.get(item.unit_id) if item.unit_id else None
   55  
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
```

Verdict: ____

## m18 — function_behavior (heldout)

**Question:** What happens to a password reset link after its lifetime is over?

**Expected answer:** _get_valid_token rejects it and an hourly or daily task purges old rows.

**Grade 2** — `mealie/services/user_services/password_reset_service.py:51`, symbol `PasswordResetService._get_valid_token`: rejects expired tokens

```python
   48              select(PasswordResetModel).where(PasswordResetModel.token == token)
   49          ).one_or_none()
   50  
   51>         lifetime = timedelta(hours=self.settings.PASSWORD_RESET_TOKEN_TIME)
   52          if token_row is None or datetime.now(UTC) - token_row.created_at > lifetime:
   53              return None
   54  
   55          return token_row
   56  
   57      def send_reset_email(self, email: str, accept_language: str | None = None) -> None:
   58          """Never raises: callers run this in the background and must not leak account existence."""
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
   69  
```

**Grade 1** — `mealie/services/scheduler/tasks/purge_password_reset.py:14`, symbol `purge_password_reset_tokens`: deletes them

```python
   11  
   12  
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

Verdict: ____

## m19 — cross_file (dev)

**Question:** Trace a username and password login from the HTTP endpoint to the issued token

**Expected answer:** get_token -> get_auth_provider -> CredentialsProvider.authenticate -> get_access_token.

**Grade 2** — `mealie/routes/auth/auth.py:262`, symbol `get_token`: the endpoint

```python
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
  277  
  278  
  279  def oidc_login_redirect_url(request: Request) -> str:
  280      if not settings.PRODUCTION:
```

**Grade 1** — `mealie/core/security/security.py:29`, symbol `get_auth_provider`: chooses the provider

```python
   26  logger = root_logger.get_logger("security")
   27  
   28  
   29> def get_auth_provider(session: Session, data: CredentialsRequestForm) -> AuthProvider:
   30      settings = get_app_settings()
   31  
   32      credentials_request = CredentialsRequest(**data.__dict__)
   33      if settings.LDAP_ENABLED:
   34          return LDAPProvider(session, credentials_request)
   35  
   36      return CredentialsProvider(session, credentials_request)
   37  
   38  
   39  def create_file_token(file_path: Path) -> str:
   40      token, _ = create_access_token({"file": str(file_path)}, timedelta(minutes=30))
   41      return token
   42  
   43  
   44  def hash_password(password: str) -> str:
   45      """Takes in a raw password and hashes it. Used prior to saving a new password to the database."""
   46      return get_hasher().hash(password)
   47  
```

**Grade 2** — `mealie/core/security/providers/credentials_provider.py:25`, symbol `CredentialsProvider.authenticate`: checks the password

```python
   22          super().__init__(session, data)
   23  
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
```

**Grade 1** — `mealie/core/security/providers/auth_provider.py:24`, symbol `AuthProvider.get_access_token`: mints the token

```python
   21      def __subclasshook__(cls, __subclass: type) -> bool:
   22          return hasattr(__subclass, "authenticate") and callable(__subclass.authenticate)
   23  
   24>     def get_access_token(self, user: PrivateUser, remember_me: bool = False) -> tuple[str, timedelta]:
   25          """Mints a session token for a user who has just been authenticated.
   26  
   27          Every session lasts `TOKEN_TIME`. Remember-me decides whether the client keeps the token past
   28          the end of the browser session, not how long it is valid for, so it travels on the token as
   29          the `rme` claim for the client to act on — and survives refreshes intact.
   30          """
   31          return create_access_token({"sub": str(user.id), "rme": remember_me})
   32  
   33      def try_get_user(self, username: str) -> PrivateUser | None:
   34          """Try to get a user from the database, first trying username, then trying email"""
   35          if self.__has_tried_user:
   36              return self.user
   37  
   38          db = get_repositories(self.session, group_id=None, household_id=None)
   39  
   40          user = user = db.users.get_one(username, "username", any_case=True)
   41          if not user:
   42              user = db.users.get_one(username, "email", any_case=True)
```

Verdict: ____

## m20 — cross_file (heldout)

**Question:** Which maintenance jobs are registered at startup and what runs them?

**Expected answer:** start_scheduler registers daily/minutely/hourly callbacks; SchedulerService runs them.

**Grade 2** — `mealie/app.py:135`, symbol `start_scheduler`: registration

```python
  132  
  133  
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
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py:22`, symbol `SchedulerService.start`: starts the loops

```python
   19  
   20  class SchedulerService:
   21      @staticmethod
   22>     async def start():
   23          await run_minutely()
   24          await run_hourly()
   25  
   26          # Wait to trigger our daily run until our given "daily time", so having asyncio handle it.
   27          asyncio.create_task(schedule_daily())
   28  
   29  
   30  async def schedule_daily():
   31      now = datetime.now(UTC)
   32      daily_schedule_time = get_app_settings().DAILY_SCHEDULE_TIME_UTC
   33      logger.debug(f"Current time is {now} and DAILY_SCHEDULE_TIME (in UTC) is {daily_schedule_time}")
   34  
   35      next_schedule = now.replace(
   36          hour=daily_schedule_time.hour, minute=daily_schedule_time.minute, second=0, microsecond=0
   37      )
   38      delta = next_schedule - now
   39      if delta < timedelta(0):
   40          next_schedule = next_schedule + timedelta(days=1)
```

**Grade 1** — `mealie/services/scheduler/scheduler_service.py:66`, symbol `run_daily`: runs callbacks

```python
   63  @repeat_every(minutes=MINUTES_DAY, wait_first=False, logger=logger)
   64  def run_daily():
   65      logger.debug("Running daily callbacks")
   66>     for func in SchedulerRegistry._daily:
   67          _scheduled_task_wrapper(func)
   68  
   69  
   70  @repeat_every(minutes=MINUTES_HOUR, wait_first=True, logger=logger)
   71  def run_hourly():
   72      logger.debug("Running hourly callbacks")
   73      for func in SchedulerRegistry._hourly:
   74          _scheduled_task_wrapper(func)
   75  
   76  
   77  @repeat_every(minutes=MINUTES_5, wait_first=True, logger=logger)
   78  def run_minutely():
   79      logger.debug("Running minutely callbacks")
   80      for func in SchedulerRegistry._minutely:
   81          _scheduled_task_wrapper(func)
```

Verdict: ____

## m21 — cross_file (dev)

**Question:** How does a mealplan webhook get from the scheduler to the outgoing HTTP request?

**Expected answer:** post_group_webhooks dispatches on the event bus; listeners publish through WebhookPublisher.

**Grade 2** — `mealie/services/scheduler/tasks/post_webhooks.py:27`, symbol `post_group_webhooks`: the scheduled task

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
```

**Grade 1** — `mealie/services/event_bus_service/event_bus_service.py:64`, symbol `EventBusService._publish_event`: fan-out

```python
   61          ]
   62  
   63      def _publish_event(self, event: Event, group_id: UUID4, household_id: UUID4) -> None:
   64>         """Publishes the event to all listeners"""
   65          for listener in self._get_listeners(group_id, household_id):
   66              if subscribers := listener.get_subscribers(event):
   67                  listener.publish_to_subscribers(event, subscribers)
   68  
   69      def dispatch(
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
```

**Grade 2** — `mealie/services/event_bus_service/publisher.py:62`, symbol `WebhookPublisher.publish`: the request

```python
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

Verdict: ____

## m22 — cross_file (heldout)

**Question:** How is a password reset email produced and delivered?

**Expected answer:** PasswordResetService.send_reset_email builds the link; EmailService renders; DefaultEmailSender sends over SMTP.

**Grade 2** — `mealie/services/user_services/password_reset_service.py:58`, symbol `PasswordResetService.send_reset_email`: builds the link

```python
   55          return token_row
   56  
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
   69  
   70      def reset_password(self, token: str, new_password: str):
   71          # Validate Token
   72          token_entry = self._get_valid_token(token)
   73  
   74          if token_entry is None:
   75              self.logger.error("failed to reset password: invalid token")
   76              raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid token")
```

**Grade 2** — `mealie/services/email/email_service.py:47`, symbol `EmailService.send_forgot_password`: composes the message

```python
   44  
   45          return self.sender.send(email_to, data.subject, data.render_html(self.default_template))
   46  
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
   57  
   58      def send_invitation(self, address: str, invitation_url: str) -> bool:
   59          invitation = EmailTemplate(
   60              subject=self.translator.t("emails.invitation.subject"),
   61              header_text=self.translator.t("emails.invitation.header_text"),
   62              message_top=self.translator.t("emails.invitation.message_top"),
   63              message_bottom=self.translator.t("emails.invitation.message_bottom"),
   64              button_link=invitation_url,
   65              button_text=self.translator.t("emails.invitation.button_text"),
```

**Grade 1** — `mealie/services/email/email_senders.py:137`, symbol `DefaultEmailSender.send`: sends it

```python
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
```

Verdict: ____

## m23 — api_routing (dev)

**Question:** Which endpoint imports many recipe URLs at once?

**Expected answer:** POST /create/url/bulk, returning 202 and a report id.

**Grade 2** — `mealie/routes/recipe/recipe_crud_routes.py:248`, symbol `RecipeController.parse_recipe_url_bulk`: the route

```python
  245  
  246      @router.post("/create/url", status_code=201, response_model=str)
  247      async def parse_recipe_url(self, req: ScrapeRecipe) -> str:
  248>         """Takes in a URL and attempts to scrape data and load it into the database"""
  249  
  250          async for event in self._create_recipe_from_web(req):
  251              if isinstance(event.data, SSEDataEventDone):
  252                  return event.data.slug
  253              if isinstance(event.data, SSEDataEventMessage) and event.event == SSEDataEventStatus.ERROR:
  254                  raise HTTPException(status_code=400, detail=ErrorResponse.respond(message=event.data.message))
  255  
  256          # This should never be reachable, since we should always hit DONE or hit an exception/ERROR
  257          raise HTTPException(status_code=500, detail=ErrorResponse.respond(message="Unknown Error"))
  258  
  259      @router.post("/create/url/stream", response_class=EventSourceResponse)
  260      async def parse_recipe_url_stream(self, req: ScrapeRecipe) -> AsyncIterable[ServerSentEvent]:
  261          """
  262          Takes in a URL and attempts to scrape data and load it into the database,
  263          streaming progress via SSE
  264          """
  265  
  266          async for event in self._create_recipe_from_web(req):
```

**Grade 1** — `mealie/services/scraper/recipe_bulk_scraper.py:83`, symbol `RecipeBulkScraperService.scrape`: the background work

```python
   80          self.repos.group_reports.update(self.report.id, self.report)
   81  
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
```

Verdict: ____

## m24 — api_routing (heldout)

**Question:** Which route lets a client exchange a still valid session token for a new one?

**Expected answer:** The refresh route in routes/auth/auth.py; long-lived API tokens are refused.

**Grade 2** — `mealie/routes/auth/auth.py:456`, symbol `refresh_token`: the route

```python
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
```

Verdict: ____

## m25 — api_routing (dev)

**Question:** What happens when the client logs out?

**Expected answer:** Session and OIDC cookies are cleared and the identity provider end-session URL is returned.

**Grade 2** — `mealie/routes/auth/auth.py:488`, symbol `logout`: the route

```python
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

**Grade 1** — `mealie/routes/auth/auth.py:198`, symbol `oidc_end_session_url`: the IdP URL

```python
  195      )
  196  
  197  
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
```

Verdict: ____

## m26 — api_routing (heldout)

**Question:** Where are all the API route groups assembled into the application?

**Expected answer:** routes/__init__.py includes each router; app.api_routers mounts them.

**Grade 2** — `mealie/routes/__init__.py:23`, symbol `(module level)`: includes the groups

```python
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

**Grade 2** — `mealie/app.py:157`, symbol `api_routers`: mounts them

```python
  154      await SchedulerService.start()
  155  
  156  
  157> def api_routers():
  158      app.include_router(router)
  159      app.include_router(media_router)
  160      app.include_router(utility_routes.router)
  161  
  162      if settings.PRODUCTION and not settings.TESTING:
  163          spa.mount_spa(app)
  164  
  165  
  166  api_routers()
  167  
  168  # fix routes that would get their tags duplicated by use of @controller,
  169  # leading to duplicate definitions in the openapi spec
  170  for route in app.routes:
  171      if isinstance(route, APIRoute):
  172          route.tags = list(set(route.tags))
  173  
  174  
  175  def main():
```

Verdict: ____

## m27 — database (dev)

**Question:** How is paging applied to list queries?

**Expected answer:** add_pagination_to_query applies the filter, counts distinct keys, orders, limits and offsets.

**Grade 2** — `mealie/repos/repository_generic.py:380`, symbol `RepositoryGeneric.add_pagination_to_query`: the implementation

```python
  377  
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
```

**Grade 1** — `mealie/repos/repository_generic.py:328`, symbol `RepositoryGeneric.page_all`: the caller

```python
  325              q = self._query(override_schema=eff_schema).filter(attribute_name == attr_match)
  326              return [eff_schema.model_validate(x) for x in self.session.execute(q).scalars().all()]
  327  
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
```

Verdict: ____

## m28 — database (heldout)

**Question:** How is the SQLAlchemy engine and session factory created?

**Expected answer:** sql_global_init builds the engine; session_context yields managed sessions.

**Grade 2** — `mealie/db/db_setup.py:48`, symbol `sql_global_init`: creates them

```python
   45      cursor.close()
   46  
   47  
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
   58  
   59  
   60  SessionLocal, engine = sql_global_init(settings.DB_URL)  # type: ignore
   61  
   62  
   63  @contextmanager
   64  def session_context() -> Generator[Session]:
   65      """
   66      session_context() provides a managed session to the database that is automatically
```

**Grade 1** — `mealie/db/db_setup.py:66`, symbol `session_context`: uses them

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
   78  
   79  
   80  def generate_session() -> Generator[Session]:
   81      """
   82      WARNING: This function should _only_ be called when used with
   83      using the `Depends` function from FastAPI. This function will leak
   84      sessions if used outside of the context of a request.
```

Verdict: ____

## m29 — database (dev)

**Question:** How can SQLite be switched to write-ahead logging?

**Expected answer:** SQLITE_MIGRATE_JOURNAL_WAL makes a connect listener set PRAGMA journal_mode=WAL.

**Grade 2** — `mealie/db/db_setup.py:29`, symbol `set_sqlite_pragma_journal_wal`: sets it

```python
   26      if settings.DB_ENGINE != "sqlite" or not settings.SQLITE_MIGRATE_JOURNAL_WAL:
   27          return
   28      cursor = dbapi_connection.cursor()
   29>     cursor.execute("PRAGMA journal_mode=WAL")
   30      cursor.close()
   31  
   32  
   33  @listens_for(Engine, "connect")
   34  def set_sqlite_pragma_testing(dbapi_connection, connection_record):
   35      """Trades durability for speed against the disposable test database."""
   36  
   37      global settings
   38      if not settings.TESTING or settings.DB_ENGINE != "sqlite":
   39          return
   40  
   41      cursor = dbapi_connection.cursor()
   42      cursor.execute("PRAGMA synchronous=OFF")
   43      if not settings.SQLITE_MIGRATE_JOURNAL_WAL:
   44          cursor.execute("PRAGMA journal_mode=MEMORY")
   45      cursor.close()
   46  
   47  
```

Verdict: ____

## m30 — database (heldout)

**Question:** How does a repository make sure queries only see the current household's rows?

**Expected answer:** Household/group repositories require ids; _filter_builder adds them to queries.

**Grade 2** — `mealie/repos/repository_generic.py:88`, symbol `RepositoryGeneric._filter_builder`: adds the filter

```python
   85          else:
   86              return q
   87  
   88>     def _filter_builder(self, **kwargs) -> dict[str, Any]:
   89          dct = {}
   90          if self.group_id:
   91              dct["group_id"] = self.group_id
   92  
   93          if self.household_id:
   94              dct["household_id"] = self.household_id
   95  
   96          return {**dct, **kwargs}
   97  
   98      def _keep_scope(self, entry: Model, new_data: dict) -> dict:
   99          """
  100          Overwrites the scope fields in `new_data` with the stored values, so an update can't move a row
  101          out of the group or household this repo is scoped to.
  102          """
  103          for field, scope in (("group_id", self.group_id), ("household_id", self.household_id)):
  104              if scope and field in new_data:
  105                  new_data[field] = getattr(entry, field)
  106  
```

**Grade 2** — `mealie/repos/repository_generic.py:576`, symbol `HouseholdRepositoryGeneric.__init__`: requires the scope

```python
  573          self._group_id = group_id or None
  574  
  575          if isinstance(household_id, NotSet):
  576>             raise ValueError("household_id must be set")
  577          self._household_id = household_id or None
```

Verdict: ____

## m31 — external_integration (dev)

**Question:** How are user supplied URLs stopped from reaching internal network addresses?

**Expected answer:** The safe transport resolves, validates and pins addresses.

**Grade 2** — `mealie/pkgs/safehttp/transport.py:77`, symbol `_check_target`: the validation

```python
   74      return False
   75  
   76  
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
```

**Grade 2** — `mealie/pkgs/safehttp/transport.py:43`, symbol `is_blocked_ip`: which addresses

```python
   40      return ip
   41  
   42  
   43> def is_blocked_ip(ip: IPAddress) -> bool:
   44      """Return True if connecting to this address should never be allowed by default."""
   45      ip = _normalize(ip)
   46      if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
   47          return True
   48      return isinstance(ip, ipaddress.IPv4Address) and ip in CGNAT_NETWORK
   49  
   50  
   51  def _parse_host_list(entries: Sequence[str]) -> tuple[set[str], list[IPNetwork]]:
   52      """Split configured entries into exact hostnames and IP networks (CIDRs)."""
   53      hosts: set[str] = set()
   54      networks: list[IPNetwork] = []
   55      for entry in entries:
   56          cleaned = entry.strip().lower()
   57          if not cleaned:
   58              continue
   59          try:
   60              networks.append(ipaddress.ip_network(cleaned, strict=False))
   61          except ValueError:
```

**Grade 1** — `mealie/pkgs/safehttp/transport.py:157`, symbol `_SafeTransportMixin`: where applied

```python
  154  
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
```

Verdict: ____

## m32 — external_integration (heldout)

**Question:** What does the scraper do when a site blocks it as a bot?

**Expected answer:** Rotates browser TLS impersonations, optionally a proxy, then FlareSolverr.

**Grade 2** — `mealie/pkgs/safehttp/fetch.py:299`, symbol `resilient_fetch`: the strategy

```python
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
```

**Grade 1** — `mealie/pkgs/safehttp/fetch.py:274`, symbol `fetch_via_flaresolverr`: last resort

```python
  271      )
  272  
  273  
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
  288  
  289  
  290  async def resilient_fetch(
  291      url: str,
  292      *,
```

Verdict: ____

## m33 — external_integration (dev)

**Question:** How is the AI provider chosen when a request includes an image or audio?

**Expected answer:** _get_provider picks image, audio or default provider.

**Grade 2** — `mealie/services/openai/openai.py:291`, symbol `OpenAIService._get_provider`: the choice

```python
  288          return buffer.getvalue()
  289  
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
```

Verdict: ____

## m34 — external_integration (heldout)

**Question:** How is a response from the language model API requested and parsed?

**Expected answer:** _get_raw_response calls chat completions, checks finish reasons and parses the schema.

**Grade 2** — `mealie/services/openai/openai.py:500`, symbol `OpenAIService._get_raw_response`: the call

```python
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
```

**Grade 1** — `mealie/services/openai/openai.py:534`, symbol `OpenAIService.get_response`: the public wrapper

```python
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
  552  
```

Verdict: ____

## m35 — configuration (dev)

**Question:** How long does a login token stay valid and can it be changed?

**Expected answer:** TOKEN_TIME, 48 hours by default, minimum 1, capped at 400 days.

**Grade 2** — `mealie/core/settings/settings.py:171`, symbol `AppSettings.validate_token_time`: the bounds

```python
  168      @classmethod
  169      def validate_token_time(cls, v: int) -> int:
  170          if v < 1:
  171>             raise ValueError("TOKEN_TIME must be at least 1 hour")
  172          # Certain browsers (webkit) have issues with very long-lived cookies, so we limit to 400 days
  173          return min(v, 400 * 24)
  174  
  175      PASSWORD_RESET_TOKEN_TIME: int = 1
  176      """time in hours"""
  177  
  178      @field_validator("PASSWORD_RESET_TOKEN_TIME")
  179      @classmethod
  180      def validate_password_reset_token_time(cls, v: int) -> int:
  181          if v < 1:
  182              raise ValueError("PASSWORD_RESET_TOKEN_TIME must be at least 1 hour")
  183          return v
  184  
  185      SECRET: str
  186      SESSION_SECRET: str
  187  
  188      GIT_COMMIT_HASH: str = "unknown"
  189  
```

**Grade 1** — `mealie/core/security/providers/auth_provider.py:27`, symbol `AuthProvider.get_access_token`: how it applies

```python
   24      def get_access_token(self, user: PrivateUser, remember_me: bool = False) -> tuple[str, timedelta]:
   25          """Mints a session token for a user who has just been authenticated.
   26  
   27>         Every session lasts `TOKEN_TIME`. Remember-me decides whether the client keeps the token past
   28          the end of the browser session, not how long it is valid for, so it travels on the token as
   29          the `rme` claim for the client to act on — and survives refreshes intact.
   30          """
   31          return create_access_token({"sub": str(user.id), "rme": remember_me})
   32  
   33      def try_get_user(self, username: str) -> PrivateUser | None:
   34          """Try to get a user from the database, first trying username, then trying email"""
   35          if self.__has_tried_user:
   36              return self.user
   37  
   38          db = get_repositories(self.session, group_id=None, household_id=None)
   39  
   40          user = user = db.users.get_one(username, "username", any_case=True)
   41          if not user:
   42              user = db.users.get_one(username, "email", any_case=True)
   43  
   44          self.user = user
   45          return user
```

Verdict: ____

## m36 — configuration (heldout)

**Question:** What decides whether SQLite or Postgres is used?

**Expected answer:** DB_ENGINE, via db_provider_factory, which rejects other values.

**Grade 2** — `mealie/core/settings/db_providers.py:83`, symbol `db_provider_factory`: the decision

```python
   80          return f"postgresql://******:******@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB or ''}"
   81  
   82  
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

Verdict: ____

## m37 — configuration (dev)

**Question:** How is LDAP authentication switched on?

**Expected answer:** LDAP_ENABLED is derived from complete LDAP settings; get_auth_provider then uses LDAPProvider.

**Grade 2** — `mealie/core/security/security.py:33`, symbol `get_auth_provider`: uses the flag

```python
   30      settings = get_app_settings()
   31  
   32      credentials_request = CredentialsRequest(**data.__dict__)
   33>     if settings.LDAP_ENABLED:
   34          return LDAPProvider(session, credentials_request)
   35  
   36      return CredentialsProvider(session, credentials_request)
   37  
   38  
   39  def create_file_token(file_path: Path) -> str:
   40      token, _ = create_access_token({"file": str(file_path)}, timedelta(minutes=30))
   41      return token
   42  
   43  
   44  def hash_password(password: str) -> str:
   45      """Takes in a raw password and hashes it. Used prior to saving a new password to the database."""
   46      return get_hasher().hash(password)
   47  
   48  
   49  def url_safe_token() -> str:
   50      """Generates a cryptographic token without embedded data. Used for password reset tokens and invitation tokens"""
   51      return secrets.token_urlsafe(24)
```

**Grade 2** — `mealie/core/settings/settings.py:429`, symbol `AppSettings.LDAP_ENABLED`: derives it

```python
  426  
  427      @property
  428      def LDAP_ENABLED(self) -> bool:
  429>         """Validates LDAP settings are all set"""
  430          return self.LDAP_FEATURE.enabled
  431  
  432      # ===============================================
  433      # OIDC Configuration
  434      OIDC_AUTH_ENABLED: bool = False
  435      OIDC_CLIENT_ID: str | None = None
  436      OIDC_CLIENT_SECRET: MaskedNoneString = None
  437      OIDC_CONFIGURATION_URL: str | None = None
  438      OIDC_SIGNUP_ENABLED: bool = True
  439      OIDC_REQUIRES_EMAIL_VERIFICATION: bool = True
  440      OIDC_USER_GROUP: str | None = None
  441      OIDC_ADMIN_GROUP: str | None = None
  442      OIDC_AUTO_REDIRECT: bool = False
  443      OIDC_PROVIDER_NAME: str = "OAuth"
  444      OIDC_REMEMBER_ME: bool = False
  445      OIDC_USER_CLAIM: str = "email"
  446      OIDC_NAME_CLAIM: str = "name"
  447      OIDC_GROUPS_CLAIM: str | None = "groups"
```

Verdict: ____

## m38 — configuration (heldout)

**Question:** Are the application secrets written to the startup log?

**Expected answer:** No: SECRET, SESSION_SECRET, DB_URL and DB_PROVIDER are excluded.

**Grade 2** — `mealie/app.py:80`, symbol `lifespan_fn`: the exclusion list

```python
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
```

Verdict: ____

## m39 — error_handling (dev)

**Question:** What happens if one scraping strategy throws an exception?

**Expected answer:** It is logged and the next strategy is tried; a failed enrichment keeps the scraped recipe.

**Grade 2** — `mealie/services/scraper/recipe_scraper.py:144`, symbol `RecipeScraper._scrape_with_strategies`: the fallback

```python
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
```

**Grade 1** — `mealie/services/scraper/recipe_scraper.py:207`, symbol `RecipeScraper._enrich`: enrichment failures

```python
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

Verdict: ____

## m40 — error_handling (heldout)

**Question:** Which custom exceptions get translated error messages for API clients?

**Expected answer:** PermissionDenied, NoEntryFound, IntegrityError, RecursiveRecipe.

**Grade 2** — `mealie/core/exceptions.py:90`, symbol `mealie_registered_exceptions`: the mapping

```python
   87      pass
   88  
   89  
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
  101  
  102  
  103  class UserLockedOut(Exception): ...
  104  
  105  
  106  class MissingClaimException(Exception): ...
```

Verdict: ____

## m41 — error_handling (dev)

**Question:** What happens when a scheduled task raises an error?

**Expected answer:** The wrapper logs it so the other tasks still run.

**Grade 2** — `mealie/services/scheduler/scheduler_service.py:60`, symbol `_scheduled_task_wrapper`: the handling

```python
   57      try:
   58          callable()
   59      except Exception as e:
   60>         logger.error("Error in scheduled task func='%s': exception='%s'", callable.__name__, e)
   61  
   62  
   63  @repeat_every(minutes=MINUTES_DAY, wait_first=False, logger=logger)
   64  def run_daily():
   65      logger.debug("Running daily callbacks")
   66      for func in SchedulerRegistry._daily:
   67          _scheduled_task_wrapper(func)
   68  
   69  
   70  @repeat_every(minutes=MINUTES_HOUR, wait_first=True, logger=logger)
   71  def run_hourly():
   72      logger.debug("Running hourly callbacks")
   73      for func in SchedulerRegistry._hourly:
   74          _scheduled_task_wrapper(func)
   75  
   76  
   77  @repeat_every(minutes=MINUTES_5, wait_first=True, logger=logger)
   78  def run_minutely():
```

Verdict: ____

## m42 — error_handling (heldout)

**Question:** How are request validation errors reported while developing?

**Expected answer:** register_debug_handler returns 422 with the message and logs it; not installed in production.

**Grade 2** — `mealie/routes/handlers.py:18`, symbol `register_debug_handler`: the handler

```python
   15      logger.error("End 422 Error".center(60, "-"))
   16  
   17  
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

Verdict: ____

## m43 — architecture (dev)

**Question:** What order are the HTTP middlewares added in?

**Expected answer:** GZip, session, locale context, body size limit, and CORS outside production.

**Grade 2** — `mealie/app.py:115`, symbol `(module level)`: module level setup

```python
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
  131  register_debug_handler(app)
  132  
  133  
```

Verdict: ____

## m44 — architecture (heldout)

**Question:** How do domain events reach different notification channels?

**Expected answer:** EventBusService dispatches to Apprise and webhook listeners, each with its own publisher.

**Grade 2** — `mealie/services/event_bus_service/event_bus_service.py:57`, symbol `EventBusService._get_listeners`: the channels

```python
   54          self.session = session
   55          self.translator = translator
   56  
   57>     def _get_listeners(self, group_id: UUID4, household_id: UUID4) -> list[EventListenerBase]:
   58          return [
   59              AppriseEventListener(group_id, household_id),
   60              WebhookEventListener(group_id, household_id),
   61          ]
   62  
   63      def _publish_event(self, event: Event, group_id: UUID4, household_id: UUID4) -> None:
   64          """Publishes the event to all listeners"""
   65          for listener in self._get_listeners(group_id, household_id):
   66              if subscribers := listener.get_subscribers(event):
   67                  listener.publish_to_subscribers(event, subscribers)
   68  
   69      def dispatch(
   70          self,
   71          integration_id: str,
   72          group_id: UUID4,
   73          household_id: UUID4 | None,
   74          event_type: EventTypes,
   75          document_data: EventDocumentDataBase | None,
```

**Grade 2** — `mealie/services/event_bus_service/event_bus_service.py:69`, symbol `EventBusService.dispatch`: builds and sends the event

```python
   66              if subscribers := listener.get_subscribers(event):
   67                  listener.publish_to_subscribers(event, subscribers)
   68  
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
```

Verdict: ____

## m45 — architecture (dev)

**Question:** How can a different ingredient parsing engine be selected?

**Expected answer:** get_parser returns the OpenAI, NLP or brute force parser.

**Grade 2** — `mealie/services/parser_services/ingredient_parser.py:327`, symbol `get_parser`: the factory

```python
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

Verdict: ____

## m46 — unanswerable (dev)

**Question:** How does Mealie process credit card payments for premium plans?

**Expected answer:** Not in this repository.

**Unanswerable because:** Mealie has no billing or payment code.

Verdict: ____

## m47 — unanswerable (heldout)

**Question:** Where is the Redis message broker configured for Celery workers?

**Expected answer:** Not in this repository.

**Unanswerable because:** There is no Celery or Redis broker; jobs run on an in-process asyncio scheduler.

Verdict: ____

## m48 — unanswerable (dev)

**Question:** What GraphQL schema does the API expose?

**Expected answer:** Not in this repository.

**Unanswerable because:** The API is REST only (FastAPI routers).

Verdict: ____

## m49 — unanswerable (heldout)

**Question:** How is two factor authentication with TOTP codes verified?

**Expected answer:** Not in this repository.

**Unanswerable because:** No TOTP or 2FA implementation was found in the Python sources.

Verdict: ____
