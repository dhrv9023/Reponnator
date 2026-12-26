# Review sheet: 32 answers to judge

For a person who has not worked on the changes. It takes the place of the reviewer in `QA_RELIABILITY_EVALUATION.md`, who was not independent. Please judge before reading that file.

1. Open the source next to the answer. The links go to the analysed commit.
2. Mark each sentence: **S** supported and correct, **P** partly, **I** incorrect, **U** not shown by the cited lines, **?** cannot tell.
3. For the whole question write: right, partly, wrong, rightly refused, or wrongly refused.

The answers are the recorded output of `qwen2.5:3b` from 2026-12-25, unedited. They contain mistakes.

## 1. What does the User.follow method do?

miguelgrinberg/microblog

Cited: [app/models.py:144-146](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L144-L146), [app/main/routes.py:114-132](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/main/routes.py#L114-L132), [app/models.py:166-179](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L166-L179), [app/models.py:98-279](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L98-L279)

> The `User.follow` method in the `User` class of the `app/models.py` file adds a relationship between two `User` objects, indicating that one user is following the other. Specifically, when `User.follow(user)` is called, it checks if the current user is already following the specified user. If not, it adds the specified user to the current user's `following` relationship. This method is part of the `User` class, which extends `PaginatedAPIMixin`, `UserMixin`, and `db.Model`.
>
> Here is the relevant code snippet from `app/models.py`:
>
> ```python
> def follow(self, user):
>     if not self.is_following(user):
>         self.following.add(user)
> ```
>
> This method ensures that the relationship is not added if the current user is already following the specified user, maintaining the integrity of the relationship.

Sentences: ____  Question: ____

## 2. Which route calls it?

miguelgrinberg/microblog, follow-up; searched as “Which route calls User.follow?”

Cited: [app/models.py:144-146](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L144-L146), [app/main/routes.py:114-132](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/main/routes.py#L114-L132), [app/main/forms.py:29-30](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/main/forms.py#L29-L30)

> The route that calls the User.follow method is the POST route defined in the app/main/routes.py file. Specifically, the route is registered at '/follow/<username>' and is accessible via the URL '/follow/<username>' where '<username>' is the username of the user being followed. This route is accessed via a POST request and is protected by the login_required decorator, meaning it requires the user to be logged in to access it. When the route is accessed, it calls the User.follow method to add the current user as a follower of the specified user.
>
> Here is the relevant code snippet from app/main/routes.py:
>
> ```python
> @bp.route('/follow/<username>', methods=['POST'])
> @login_required
> def follow(username):
>     form = EmptyForm()
>     if form.validate_on_submit():
>         user = db.session.scalar(
>             sa.select(User).where(User.username == username))
>         if user is None:
>             flash(_('User %(username)s not found.', username=username))
>             return redirect(url_for('main.index'))
>         if user == current_user:
>             flash(_('You cannot follow yourself!'))
>             return redirect(url_for('main.user', username=username))
>         current_user.follow(user)
>         db.session.commit()
>         flash(_('You are following %(username)s!', username=username))
>         return redirect(url_for('main.user', username=username))
>     else:
>         return redirect(url_for('main.index'))
> ```

Sentences: ____  Question: ____

## 3. Which URL and HTTP method does an API client use to get a token?

miguelgrinberg/microblog

Cited: [app/api/tokens.py:6-11](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/tokens.py#L6-L11), [app/api/tokens.py:1-20](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/tokens.py#L1-L20)

> The API client uses the POST method to get a token at the URL "/api/tokens" as defined in the app/api/tokens.py file. This route is registered with the basic_auth login_required decorator, which means it requires authentication using basic_auth.

Sentences: ____  Question: ____

## 4. How does API authentication work?

miguelgrinberg/microblog

Cited: [app/api/tokens.py:1-20](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/tokens.py#L1-L20), [app/api/auth.py:7-8](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/auth.py#L7-L8), [app/api/auth.py:23-25](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/auth.py#L23-L25), [app/api/tokens.py:6-11](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/tokens.py#L6-L11)

> API authentication in this application uses both HTTP Basic Auth and HTTP Token Auth.
>
> HTTP Basic Auth is used for the POST /api/tokens route. Here, the user is authenticated using their username and password. The `basic_auth.login_required` decorator ensures that the user is authenticated before the function is executed. The `verify_password` function is used to check the user's credentials. If the user is authenticated, their token is generated and committed to the database.
>
> HTTP Token Auth is used for the DELETE /api/tokens route. Here, the user's token is used to authenticate. The `token_auth.login_required` decorator ensures that the user is authenticated before the function is executed. The `verify_token` function is used to check the user's token. If the token is valid, the user's token is revoked and committed to the database.
>
> Both authentication methods are handled by the `basic_auth` and `token_auth` instances, which are initialized in the `app/api/auth.py` file. The `basic_auth` instance uses the `HTTPBasicAuth` class from `flask_httpauth`, and the `token_auth` instance uses the `HTTPTokenAuth` class from the same library.
>
> For more details, you can refer to the files `app/api/auth.py` and `app/api/tokens.py`.

Sentences: ____  Question: ____

## 5. Where is the token validated?

miguelgrinberg/microblog, follow-up; searched as “Where is the token validated? (API authentication)”

Cited: [app/api/auth.py:23-25](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/auth.py#L23-L25), [app/api/auth.py:7-8](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/auth.py#L7-L8), [app/api/auth.py:1-31](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/auth.py#L1-L31), [app/models.py:273-279](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L273-L279)

> The token validation process is handled in two main places within the microblog application: the `verify_token` function in `app/api/auth.py` and the `check_token` function in `app/models.py`.
>
> 1. In `app/api/auth.py`, the `verify_token` function is defined as a decorator for the `token_auth.verify_token` method. This function is used to validate a token provided by the user. It calls the `User.check_token` method, which is defined in `app/models.py`. The `check_token` function checks if the token is valid by verifying if the token exists and if its expiration time is in the future. If the token is valid, it returns the user associated with the token; otherwise, it returns `None`.
>
> The token validation process is initiated when a user attempts to authenticate using a token. The `verify_token` function in `app/api/auth.py` is called, and it uses the `User.check_token` function to validate the token. If the token is valid, the user is authenticated, and their information is returned. If the token is invalid, the `token_auth_error` function is called, which returns an error response.
>
> The `verify_token` function in `app/api/auth.py` is part of the `token_auth` authentication method, which is used for token-based authentication. This method is defined as a decorator and is used to protect routes that require authentication. When a user attempts to access a protected route, the `token_auth.verify_token` method is called, and if the token is valid, the user is authenticated and can access the route. If the token is invalid, the `token_auth_error` method is called, which returns an error response.
>
> In summary, the token validation process is handled by the `verify_token` function in `app/api/auth.py` and the `check_token` function in `app/models.py`. The `verify_token` function in `app/api/auth.py` is used to initiate the validation process and is called when a user attempts to authenticate using a token. The `check_token` function in `app/models.py` is used to validate the token and returns the user associated with the token if it is valid, or `None` if it is not.

Sentences: ____  Question: ____

## 6. How long is it valid?

miguelgrinberg/microblog, follow-up; searched as “How long is the token valid? (validated API authentication)”

Cited: [app/api/tokens.py:6-11](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/tokens.py#L6-L11), [app/models.py:259-267](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L259-L267)

> In the code, the token expiration time is set to 1 hour (3600 seconds) by default. This is done in the `User.get_token` function, where the `expires_in` parameter is set to 3600. This function is called when a user requests a new token, and it sets the expiration time for the new token.
>
> Additionally, the `User.get_token` function checks if the token provided by the user is still valid by comparing the current time with the token's expiration time. If the token's expiration time is in the past, the function returns `None`, indicating that the token is no longer valid.
>
> Therefore, the token is valid for 1 hour (3600 seconds) from the moment it is created.
>
> ⚠️ 5 of 6 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 7. What is the value of POSTS_PER_PAGE?

miguelgrinberg/microblog

Cited: [config.py:20-25](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/config.py#L20-L25)

> The value of POSTS_PER_PAGE is set to 25. This can be found in the config.py file, specifically in the POSTS_PER_PAGE constant.

Sentences: ____  Question: ____

## 8. How many followers per page can the API return at most?

miguelgrinberg/microblog

Cited: [app/api/users.py:25-32](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/users.py#L25-L32), [app/api/users.py:35-42](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/users.py#L35-L42), [app/api/users.py:16-22](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/users.py#L16-L22), [app/api/users.py:45-61](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/api/users.py#L45-L61)

> According to the code in app/api/users.py, the maximum number of followers per page that the API can return is 100. This is set by the minimum value between the per_page parameter and 100, as seen in the get_followers, get_following, and get_users functions:
>
> ```python
> per_page = min(request.args.get('per_page', 10, type=int), 100)
> ```
>
> This ensures that the per_page value does not exceed 100, which is the maximum value specified.

Sentences: ____  Question: ____

## 9. Which GraphQL library is used?

miguelgrinberg/microblog

> Insufficient context. Suggested queries: [migrations/env.py, app/tasks.py]

Sentences: ____  Question: ____

## 10. What is the default key derivation of Signer?

pallets/itsdangerous

Cited: [src/itsdangerous/signer.py:129-173](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L129-L173), [src/itsdangerous/signer.py:76-266](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L76-L266)

> The default key derivation of Signer is set to "django-concat". This can be seen in the `__init__` method of the Signer class, where the `default_key_derivation` class field is defined as `"django-concat"`.
>
> ```python
> #: The default scheme to use to derive the signing key from the
> #: secret key and salt. The default is ``django-concat``. Possible
> #: values are ``concat``, ``django-concat``, and ``hmac``.
> default_key_derivation: str = "django-concat"
> ```

Sentences: ____  Question: ____

## 11. What does TimestampSigner.unsign do?

pallets/itsdangerous

Cited: [src/itsdangerous/timed.py:22-167](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L22-L167), [src/itsdangerous/timed.py:56-62](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L56-L62), [src/itsdangerous/timed.py:72-158](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L72-L158), [src/itsdangerous/timed.py:64-70](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L64-L70)

> TimestampSigner.unsign is a method that works like the regular :meth:`.Signer.unsign` method but also validates the time. It can raise :exc:`.SignatureExpired` if the unsigning fails because the signature is expired. The method can return either the unsigned value as bytes or a tuple containing the unsigned value and the timestamp of the signature as an aware :class:`datetime.datetime` object in UTC, depending on the value of the `return_timestamp` parameter. If `return_timestamp` is `True`, it returns a tuple with the unsigned value and the timestamp. If the signature is valid and the timestamp is present, it returns the value and the timestamp. If the signature is not valid, it raises a :exc:`.BadSignature` or :exc:`.SignatureExpired` exception, depending on the situation.

Sentences: ____  Question: ____

## 12. Which exception does it raise when the signature is too old?

pallets/itsdangerous, follow-up; searched as “Which exception does TimestampSigner.unsign raise when the signature is too old?”

Cited: [src/itsdangerous/timed.py:22-167](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L22-L167), [src/itsdangerous/timed.py:72-158](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/timed.py#L72-L158), [src/itsdangerous/signer.py:244-256](https://github.com/pallets/itsdangerous/blob/672971d66a2ef9f85151e53283113f33d642dabd/src/itsdangerous/signer.py#L244-L256)

> TimestampSigner.unsign raises the SignatureExpired exception when the signature is too old. This exception is raised when the difference between the current timestamp and the timestamp in the signature is greater than the specified max_age.
>
> Here is the relevant part of the code:
>
> ```python
> if age > max_age:
>     raise SignatureExpired(
>         f"Signature age {age} > {max_age} seconds",
>         payload=value,
>         date_signed=self.timestamp_to_datetime(ts_int),
>     )
>
> if age < 0:
>     raise SignatureExpired(
>         f"Signature age {age} < 0 seconds",
>         payload=value,
>         date_signed=self.timestamp_to_datetime(ts_int),
>     )
> ```
>
> In this code, `age` is calculated as the difference between the current timestamp and the timestamp in the signature. If `age` is greater than `max_age`, a `SignatureExpired` exception is raised. The `date_signed` is also provided to give context about when the signature was created.
>
> ⚠️ 4 of 5 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 13. What separator does Signer use by default?

pallets/itsdangerous, asked later in the same conversation

> I don't have enough verified context to answer this confidently. Try asking a more specific question or re-running ingestion.

Sentences: ____  Question: ____

## 14. Which database does it store tokens in?

pallets/itsdangerous

> Insufficient context. Suggested queries: [What database does it store tokens in?, Does the code store tokens in a database?]. No relevant information about a database storing tokens is found in the provided code context.

Sentences: ____  Question: ____

## 15. What are the default learning rate and the number of warmup iterations in train.py?

karpathy/nanoGPT

Cited: [train.py:62-70](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L62-L70), [train.py:48-61](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L48-L61), [train.py:231-242](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L231-L242), [train.py:255-273](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L255-L273)

> In the `train.py` file, the default learning rate is set to `6e-4` and the number of warmup iterations is set to `2000`. These values are defined in the module-level code at the beginning of the file.
>
> ⚠️ 2 of 2 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 16. What does get_lr do?

karpathy/nanoGPT

Cited: [train.py:231-242](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L231-L242)

> The `get_lr` function calculates the learning rate for a given iteration based on the current iteration number and several decay settings. It first applies a linear warmup for the first `warmup_iters` steps, then applies a cosine decay for iterations beyond `lr_decay_iters`. If the iteration number is greater than `lr_decay_iters`, it returns the minimum learning rate (`min_lr`). Otherwise, it computes a learning rate that is a blend of the initial learning rate and the minimum learning rate, using a cosine decay formula. This function is used to dynamically adjust the learning rate during training.

Sentences: ____  Question: ____

## 17. Where is it called?

karpathy/nanoGPT, follow-up; searched as “Where is get_lr called?”

Cited: [train.py:231-242](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L231-L242)

> get_lr is called within the training loop in the while loop starting at line 231. Specifically, it is called in the line where the learning rate for the current iteration is determined: `lr = get_lr(iter_num) if decay_lr else learning_rate`. This function is used to calculate the learning rate based on the iteration number, which is then applied to the optimizer's parameter groups.

Sentences: ____  Question: ____

## 18. What does estimate_loss return?

karpathy/nanoGPT

Cited: [train.py:215-228](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L215-L228)

> The function `estimate_loss` returns a dictionary named `out`. This dictionary contains the mean loss values for both the 'train' and 'val' splits. Specifically, `out['train']` is the mean loss for the training set, and `out['val']` is the mean loss for the validation set.
>
> ⚠️ 2 of 3 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 19. What does the ping view return when the check does not exist?

healthchecks/healthchecks

Cited: [hc/api/views.py:196-261](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/views.py#L196-L261), [hc/api/tests/test_ping.py:355-364](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_ping.py#L355-L364), [hc/api/tests/test_ping.py:90-93](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_ping.py#L90-L93)

> When the check does not exist, the ping view returns a 404 Not Found response. This is indicated by the test in the `hc/api/tests/test_ping.py` file, specifically in the `PingTestCase.test_it_handles_missing_check` function. Here, a GET request to a non-existent check code results in a status code of 404 and the text "not found" in the response body.
>
> ```python
> def test_it_handles_missing_check(self) -> None:
>     r = self.client.get("/ping/07c2f548-9850-4b27-af5d-6c9dc157ec02/")
>     self.assertEqual(r.status_code, 404)
>     self.assertEqual(r.text, "not found")
> ```

Sentences: ____  Question: ____

## 20. What does ping_by_slug do?

healthchecks/healthchecks

Cited: [hc/api/views.py:264-304](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/views.py#L264-L304)

> The `ping_by_slug` function in `hc/api/views.py` handles pings for a specific check identified by a slug. It takes in parameters such as `request`, `ping_key`, `slug`, `action`, and `exitstatus`. The function first checks if the `slug` is in lowercase. If not, it returns a `BadRequest` response.
>
> If the `slug` is valid, it attempts to retrieve a `Check` object from the database. If the `slug` does not match any existing `Check` objects, it checks if the request parameter `create` is set to "1". If so, it attempts to find a `Project` object with the given `ping_key`. If the `ping_key` is not found, it returns a `NotFound` response.
>
> If the `ping_key` is found, it checks if the user has exceeded their check limit. If they have, it returns a `NotFound` response. Otherwise, it creates a new `Check` object and assigns all channels to it.
>
> If multiple `Check` objects are found, it returns a `Conflict` response.
>
> After successfully retrieving or creating a `Check` object, it calls the `ping` function with the appropriate parameters and checks the response. If the response status code is `200` and the `Check` object was created, it updates the response content and status code. Finally, it returns the response.
>
> This function is responsible for handling pings for a specific check and managing the creation and retrieval of `Check` objects.
>
> ⚠️ Not written in the code that was found, so check before relying on it: `Conflict`.

Sentences: ____  Question: ____

## 21. When does it return 409?

healthchecks/healthchecks, follow-up; searched as “When does ping_by_slug return 409?”

Cited: [hc/api/views.py:264-304](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/views.py#L264-L304)

> The function `ping_by_slug` returns a 409 Conflict status code when there is an ambiguous slug. This occurs when there are multiple checks with the same slug. The function handles this by catching a `Check.MultipleObjectsReturned` exception and then returning a response with a status code of 409, indicating that the request is ambiguous and cannot be processed.
>
> Here is the relevant part of the code:
>
> ```python
> except Check.MultipleObjectsReturned:
>     return HttpResponse("ambiguous slug", status=409)
> ```
>
> This exception is raised when the `slug` parameter is not unique within the project, leading to multiple checks being found. The function then returns a 409 status code to indicate that the request is ambiguous and cannot be processed due to the duplicate slug.
>
> ⚠️ 3 of 5 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 22. What are the default timeout and grace time of a check?

healthchecks/healthchecks

Cited: [hc/api/models.py:339-349](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/models.py#L339-L349), [hc/api/models.py:300-337](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/models.py#L300-L337)

> The default timeout and grace time of a check are set to 86400 seconds (24 hours) and 86400 seconds (24 hours), respectively. This can be seen in the `Check.get_grace_start` function in the `hc/api/models.py` file, where the default values are defined as `NEVER` and then set to `86400` for both timeout and grace.
>
> ⚠️ Not written in the code that was found, so check before relying on it: `24`.
> ⚠️ 2 of 2 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 23. Which URL pauses a check through the API?

healthchecks/healthchecks

Cited: [hc/api/tests/test_pause.py:71-77](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_pause.py#L71-L77), [hc/api/tests/test_pause.py:12-16](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_pause.py#L12-L16), [hc/api/tests/test_pause.py:114-127](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_pause.py#L114-L127), [hc/api/tests/test_pause.py:63-69](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/api/tests/test_pause.py#L63-L69)

> The URL that pauses a check through the API is `/api/v3/checks/{check_code}/pause`. This can be inferred from the `PauseTestCase.setUp` function in `hc/api/tests/test_pause.py`, where a check is created and a URL is set up using `self.url = f"/api/v3/checks/{self.check.code}/pause"`.

Sentences: ____  Question: ____

## 24. Which Kubernetes operator deploys it?

healthchecks/healthchecks

> Insufficient context. Suggested queries: [What is the purpose of the WSGI configuration in hc/wsgi.py? How does the Channel model handle webhook specifications in hc/api/models.py?]

Sentences: ____  Question: ____

## 25. Which URL and methods does the login page use?

miguelgrinberg/microblog

Cited: [app/auth/routes.py:14-30](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/auth/routes.py#L14-L30), [app/main/routes.py:71-86](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/main/routes.py#L71-L86), [app/models.py:98-279](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L98-L279)

> The login page uses the following URL and methods:
>
> - URL: /auth/login
> - Methods: GET, POST
>
> The login route is registered for both GET and POST methods at the URL '/auth/login'. This allows for both viewing the login form and submitting the form data to log in a user.

Sentences: ____  Question: ____

## 26. What does User.get_reset_password_token do?

miguelgrinberg/microblog

Cited: [app/models.py:181-184](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L181-L184)

> User.get_reset_password_token generates a JWT token that includes the user's ID and the expiration time. This token is used to reset a user's password. The function encodes the user's ID and the current time plus the specified expiration time into a JWT, which is then returned. The expiration time is set to 10 minutes by default, but can be adjusted by passing a different value to the function.
>
> ⚠️ Not written in the code that was found, so check before relying on it: `10`.

Sentences: ____  Question: ____

## 27. After how many seconds does it expire?

miguelgrinberg/microblog, follow-up; searched as “After how many seconds does User.get_reset_password_token expire?”

Cited: [app/models.py:181-184](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L181-L184), [app/auth/routes.py:72-85](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/auth/routes.py#L72-L85), [app/models.py:98-279](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/models.py#L98-L279)

> The get_reset_password_token method in the User class does not explicitly set an expiration time. Instead, it returns a token that is valid for 600 seconds (10 minutes) by default. This can be seen in the function definition:
>
> ```python
> def get_reset_password_token(self, expires_in=600):
>     return jwt.encode(
>         {'reset_password': self.id, 'exp': time() + expires_in},
>         current_app.config['SECRET_KEY'], algorithm='HS256')
> ```
>
> Here, `expires_in` is set to 600 by default, which means the token will be valid for 10 minutes from the time it is created. The `exp` value in the JWT payload is calculated as `time() + expires_in`, where `time()` returns the current time in seconds since the epoch.
>
> Therefore, the token expires after 600 seconds (10 minutes) from the moment it is created.
>
> ⚠️ Not written in the code that was found, so check before relying on it: `10`.
> ⚠️ 4 of 5 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 28. How does the translate function work?

miguelgrinberg/microblog, asked later in the same conversation

Cited: [app/translate.py:6-21](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/translate.py#L6-L21), [app/cli.py:8-11](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/cli.py#L8-L11), [app/translate.py:1-22](https://github.com/miguelgrinberg/microblog/blob/a975ef64864354867c88e0ed3a17ba7d17dca752/app/translate.py#L1-L22)

> The `translate` function in the `app/translate.py` file is responsible for translating text from one language to another using the Microsoft Translator API. Here's a step-by-step breakdown of how it works:
>
> 1. **Check Configuration**: The function first checks if the Microsoft Translator API key is configured in the Flask application's configuration. If the key is not set, it returns an error message.
>
> 2. **Prepare Authentication**: If the key is configured, it prepares the authentication headers required by the Microsoft Translator API. The headers include the subscription key and the subscription region.
>
> 3. **Send Translation Request**: The function then sends a POST request to the Microsoft Translator API endpoint. The request includes the text to be translated, the source language, and the destination language. The API endpoint is constructed using the provided source and destination languages.
>
> 4. **Handle API Response**: The API response is checked for a status code of 200, indicating a successful request. If the status code is not 200, the function returns an error message.
>
> 5. **Return Translated Text**: If the request is successful, the function returns the translated text from the API response.
>
> The `translate` function is part of the `app/translate.py` file and is used by the Flask application to handle translation requests.

Sentences: ____  Question: ____

## 29. What is the block size and dropout in the default config of train.py?

karpathy/nanoGPT

Cited: [train.py:146-148](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L146-L148), [train.py:149-163](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L149-L163), [train.py:48-61](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L48-L61), [train.py:189-202](https://github.com/karpathy/nanoGPT/blob/3adf61e154c3fe3fca428ad6bc3818b27a3b8291/train.py#L189-L202)

> In the default config of the `train.py` file, the block size is set to 1024 and the dropout is set to 0.0.
>
> These values are defined at the top of the file:
> ```python
> block_size = 1024
> dropout = 0.0
> ```
>
> These settings are used for initializing the model and are not configurable via the command line or other parameters.
>
> ⚠️ 2 of 2 statements could not be confirmed automatically. They can still be right.

Sentences: ____  Question: ____

## 30. What does the EmailBackend class do?

healthchecks/healthchecks

Cited: [hc/accounts/backends.py:44-62](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/accounts/backends.py#L44-L62), [hc/accounts/backends.py:72-92](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/accounts/backends.py#L72-L92), [hc/integrations/email/transport.py:64-120](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/integrations/email/transport.py#L64-L120)

> The EmailBackend class extends the BasicBackend class and defines a method called authenticate. This method is responsible for authenticating a user based on an email address. It asserts that the REMOTE_USER_HEADER setting is not None and that the remote_user_email parameter is not None. It then attempts to retrieve a User object with the given remote_user_email. If the User does not exist, it creates a new User object using the _make_user function. The method returns the User object. This class is used for header-based authentication.

Sentences: ____  Question: ____

## 31. What does it return when the password is wrong?

healthchecks/healthchecks, follow-up; searched as “What does EmailBackend return when the password is wrong?”

Cited: [hc/accounts/backends.py:44-62](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/accounts/backends.py#L44-L62), [hc/accounts/backends.py:45-62](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/accounts/backends.py#L45-L62), [hc/accounts/backends.py:72-92](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/accounts/backends.py#L72-L92), [hc/lib/curl.py:55-210](https://github.com/healthchecks/healthchecks/blob/54c16e9243a4e43a695ca24b1d547f266aa7fe17/hc/lib/curl.py#L55-L210)

> When the password is wrong, the EmailBackend returns None. This is evident from the code in the EmailBackend.authenticate method, which includes a check for incorrect passwords. If the password does not match, the method returns None.
>
> Here is the relevant part of the code:
>
> ```python
> def authenticate(
>     self,
>     request: HttpRequest,
>     username: str | None = None,
>     password: str | None = None,
> ) -> User | None:
>     if not password:
>         return None
>
>     try:
>         user = User.objects.get(email=username)
>     except User.DoesNotExist:
>         return None
>
>     if not user.check_password(password):
>         return None
>
>     return user
> ```
>
> In this method, if the password does not match, the method returns None. This indicates that the user cannot be authenticated with the provided password.

Sentences: ____  Question: ____

## 32. Which HTTP endpoint issues tokens?

pallets/itsdangerous

> Insufficient context. Suggested queries: [What is the URLSafeSerializer used for?], [How are tokens generated and signed?]

Sentences: ____  Question: ____
