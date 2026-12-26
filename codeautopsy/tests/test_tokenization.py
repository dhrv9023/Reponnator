"""Identifier-aware BM25: the tokens, and whether the right source chunk actually becomes retrievable."""

import pytest

from rag import hybrid_retriever as hr
from rag.tokenization import tokenize, tokenize_rejoined, whitespace_tokenize


def words(text):
    return set(tokenize(text))


@pytest.mark.parametrize("identifier, parts", [
    ("TavilySearchAPIWrapper", "tavily search api wrapper"), ("process_payment", "process payment"),
    ("getUserById", "get user by id"), ("HTTPResponseParser", "http response parser"),
    ("parseHTTPResponse", "parse http response"), ("ChatOpenAI", "chat open ai"),
    ("SQLAlchemyEngine", "sql alchemy engine"), ("XMLHttpRequest", "xml http request"),
    ("model2config", "model config"), ("package.services.payment.process_order", "package services payment process order"),
    ("file_filter.py", "file filter py"), ("MAX_RETRY_COUNT", "max retry count"), ("_private__name_", "private name"),
    ("APIs", "api"),
])
def test_identifier_words_and_the_whole_name_are_searchable(identifier, parts):
    assert words(parts) <= words(identifier)
    for typed in (identifier, identifier.lower()):                 # exact name, in either case
        assert words(typed) & words(identifier)
    if "." not in identifier:
        assert tokenize(identifier.lower())[0] in words(identifier)


def test_digits_acronyms_and_noise():
    assert words("OAuth2") >= {"oauth2", "auth"} and words("base64") >= {"base64", "base"}
    assert "2" not in words("model2config") and "s" not in words("chroma's")
    assert tokenize("line 42") == ["line", "42"]


def test_natural_language_is_only_lowercased_and_stemmed():
    assert tokenize("How are Recipes scraped from websites?") == ["how", "are", "recip", "scrape", "from", "websit"]


def test_repeats_are_kept_and_output_is_deterministic():
    assert tokenize("user User user_id") == ["user", "user", "user_id", "user", "id"]
    text = "class HTTPResponseParser: parse_body(rawBytes)"
    assert tokenize(text) == tokenize(text)


@pytest.mark.parametrize("junk", ["", "___", "...", "a", "!!!", "x.y.z", "é_café", "ПриветМир", "a" * 5000, "aB" * 2000])
def test_malformed_and_long_input(junk):
    assert all(isinstance(t, str) and t for t in tokenize(junk))


# ── Retrieval over real source text ─────────────────────────────────────────

CHUNKS = {
    "tavily": "class TavilySearchAPIWrapper:\n    def raw_results(self, query): return requests.post(TAVILY_API_URL)",
    "payment": "def process_payment(order):\n    gateway.charge(order.total)",
    "user": "def getUserById(userId):\n    return session.query(User).get(userId)",
    "parser": "class HTTPResponseParser:\n    def parse_body(self, raw): ...",
    "env": "token = os.environ['SLACK_BOT_TOKEN']",
    "other": "def add(a, b):\n    return a + b",
    "search": "def search(items, needle):\n    return [i for i in items if needle in i]",
    "prose": "This module explains how recipes are scraped from websites.",
}


def retriever(tokenizer=tokenize):
    r = object.__new__(hr.HybridRetriever)
    r.chunks_data = [{"chunk_id": name, "content": text, "qualified_name": name, "file_path": f"pkg/{name}.py"}
                     for name, text in CHUNKS.items()]
    r._tokenize = tokenizer
    r._rebuild_stemmed_bm25()
    return r


def found(question, tokenizer=tokenize, n=3):
    return [c.chunk_id for c in retriever(tokenizer)._keyword_search_stemmed(question.split(), n)]


@pytest.mark.parametrize("question, expected", [
    ("tavily", "tavily"), ("TavilySearchAPIWrapper", "tavily"), ("tavilysearchapiwrapper", "tavily"),
    ("payment", "payment"), ("user id", "user"), ("response parser", "parser"), ("slack token", "env"),
    ("environ", "env"), ("how recipes are scraped", "prose"),
])
def test_the_right_chunk_is_retrieved(question, expected):
    assert found(question)[0] == expected


def test_the_old_tokenizer_could_not_reach_these():
    for question in ("tavily", "environ", "response parser"):
        assert not found(question, whitespace_tokenize)


def test_splitting_does_not_match_unrelated_chunks():
    assert found("tavily") == ["tavily"]
    assert found("process_payment") == ["payment"]
    assert found("kubernetes helm") == []
    assert found("TavilySearchAPIWrapper")[0] == "tavily" and "search" in found("TavilySearchAPIWrapper")


def test_chunk_ids_and_metadata_are_unchanged():
    chunk = retriever()._keyword_search_stemmed(["payment"], 1)[0]
    assert chunk.chunk_id == "payment" and chunk.metadata["file_path"] == "pkg/payment.py"
    assert chunk.content == CHUNKS["payment"]


def test_name_field_weight_prefers_the_defining_chunk(monkeypatch):
    r = retriever()
    r.chunks_data = [{"chunk_id": "caller", "content": "charge charge refund(order)", "qualified_name": "checkout", "file_path": "a.py"},
                     {"chunk_id": "definition", "content": "def refund(order): pass", "qualified_name": "refund", "file_path": "b.py"},
                     {"chunk_id": "x", "content": "unrelated", "qualified_name": "x", "file_path": "c.py"}]
    r._rebuild_stemmed_bm25()
    assert r.bm25_names is None                     # off by default, so not built
    assert r._keyword_search_stemmed(["refund"], 3)[0].chunk_id == "caller"
    monkeypatch.setattr(hr, "BM25_NAME_WEIGHT", 2.0)
    r._rebuild_stemmed_bm25()
    assert r._keyword_search_stemmed(["refund"], 3)[0].chunk_id == "definition"


def test_rejoined_stems_match_inflections_of_add():
    for word in ("add", "added", "adding", "addAll"):
        assert "add" in tokenize_rejoined(word)
    assert tokenize_rejoined("erred egging") == ["err", "egg"]
    for unchanged in ("ad in running called stopped", "addition padded", "process_payment HTTPResponseParser"):
        assert tokenize_rejoined(unchanged) == tokenize(unchanged)


def test_only_the_rejoined_tokenizer_reaches_add_middleware_from_added():
    for tokenizer, ids in ((tokenize, []), (tokenize_rejoined, ["app"])):
        r = retriever(tokenizer)
        r.chunks_data = [{"chunk_id": "app", "content": "app.add_middleware(GZipMiddleware)", "qualified_name": "app", "file_path": "app.py"},
                         {"chunk_id": "x", "content": "def charge(order): pass", "qualified_name": "x", "file_path": "x.py"},
                         {"chunk_id": "y", "content": "def refund(order): pass", "qualified_name": "y", "file_path": "y.py"}]
        r._rebuild_stemmed_bm25()
        assert [c.chunk_id for c in r._keyword_search_stemmed(["added"], 3)] == ids


def test_the_rejoined_stems_are_off_by_default():
    import config
    from rag import cache_layer

    assert not config.BM25_REJOIN_DOUBLED_STEMS
    assert hr.HybridRetriever._tokenize is tokenize
    assert "rejoin" not in cache_layer.QUERY_NAMESPACE


def test_answer_cache_key_carries_the_tokenizer_version():
    from rag import cache_layer
    from rag.tokenization import TOKENIZER_VERSION
    assert TOKENIZER_VERSION in cache_layer.QUERY_NAMESPACE


def test_query_keywords_keep_identifier_capitals():
    from rag.query_processor import QueryProcessor

    class NoLLM:
        def generate_short(self, *args, **kwargs):
            raise RuntimeError("no model")

    keywords = QueryProcessor(NoLLM()).process("Where is ChatOpenAI and getUserById?").keywords
    assert "ChatOpenAI" in keywords and "getUserById" in keywords
    assert not {"Where", "where", "is", "and"} & set(keywords)
