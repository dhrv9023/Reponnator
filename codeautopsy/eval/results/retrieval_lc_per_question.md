# Per-question results: langchain_community 0.2.5

Each cell is Recall@5 / MRR@10. F = fusion rank before reranking; a position is the place after reranking, before any diversity step. Full ranked lists, scores and MMR selections are in the JSON files beside this one.

## lc01 · lookup · dev

Where is FileChatMessageHistory defined?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

- grade 2: `chat_message_histories/file.py::FileChatMessageHistory` line 11: F1 → position 1 (logit 3.789)

Shipped default top 5: 1. `chat_message_histories/file.py::FileChatMessageHistory`; 2. `chat_message_histories/file.py::chat_message_histories/file.py`; 3. `chat_message_histories/__init__.py::chat_message_histories/__init__.py`; 4. `document_loaders/mintbase.py::MintbaseDocumentLoader.load`; 5. `retrievers/kendra.py::DocumentAttributeValue.value`

## lc02 · lookup · heldout

Show me the SQLiteCache class.

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

- grade 2: `cache.py::SQLiteCache` line 295: F1 → position 1 (logit 1.959)

Shipped default top 5: 1. `cache.py::SQLiteCache`; 2. `cache.py::FullMd5LLMCache`; 3. `vectorstores/myscale.py::MyScale.__repr__`; 4. `cache.py::FullLLMCache`; 5. `vectorstores/clickhouse.py::Clickhouse.__repr__`

## lc03 · lookup · dev

Where is the maximal_marginal_relevance function implemented?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

- grade 2: `vectorstores/utils.py::maximal_marginal_relevance` line 23: F12 → position 1 (logit 4.843)

Shipped default top 5: 1. `vectorstores/utils.py::maximal_marginal_relevance`; 2. `storage/__init__.py::storage/__init__.py`; 3. `vectorstores/dingo.py::vectorstores/dingo.py`; 4. `vectorstores/azure_cosmos_db_no_sql.py::vectorstores/azure_cosmos_db_no_sql.py`; 5. `vectorstores/surrealdb.py::vectorstores/surrealdb.py`

## lc04 · lookup · heldout

Find the cosine_similarity helper.

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.17 | 1.00 / 0.25 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 1.00 |

- grade 2: `utils/math.py::cosine_similarity` line 12: F2 → position 2 (logit 2.382)

Shipped default top 5: 1. `utils/math.py::cosine_similarity`; 2. `utils/math.py::cosine_similarity`; 3. `vectorstores/utils.py::vectorstores/utils.py`; 4. `graphs/gremlin_graph.py::GremlinGraph.add_graph_documents`; 5. `vectorstores/manticore_search.py::ManticoreSearch.drop`

## lc05 · lookup · dev

Where is filter_complex_metadata?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 1.00 / 0.50 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

- grade 2: `vectorstores/utils.py::filter_complex_metadata` line 57: F1 → position 1 (logit 5.613)

Shipped default top 5: 1. `vectorstores/utils.py::filter_complex_metadata`; 2. `vectorstores/utils.py::vectorstores/utils.py`; 3. `vectorstores/neo4j_vector.py::construct_metadata_filter`; 4. `vectorstores/astradb.py::AstraDB._filter_to_metadata`; 5. `document_loaders/oracleai.py::ParseOracleDocMetadata.get_metadata`

## lc06 · cross_file · heldout

How does the Redis chat history obtain its client connection, including Sentinel and cluster deployments?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.50 / 0.20 | 0.00 / 0.00 | 0.00 / 0.11 | 0.00 / 0.11 | 0.00 / 0.12 | 0.00 / 0.00 |

- grade 2: `utilities/redis.py::get_client` line 127: F17 → position 9 (logit -1.8)
- grade 1: `chat_message_histories/redis.py::RedisChatMessageHistory.__init__` line 36: not in the candidate pool

Shipped default top 5: 1. `utilities/redis.py::_redis_sentinel_client`; 2. `utilities/redis.py::get_client`; 3. `utilities/redis.py::get_client`; 4. `utilities/redis.py::get_client`; 5. `utilities/redis.py::_redis_sentinel_client`
- Missed in top 5: `utilities/redis.py :: get_client`. in candidate pool, ranked below 10 (semantic rank 23, BM25 rank 5, keywords ['redis', 'chat', 'history', 'obtain', 'client', 'connection', 'including', 'sentinel', 'cluster', 'deployments']).
- Missed in top 5: `chat_message_histories/redis.py :: RedisChatMessageHistory.__init__`. just outside candidate pool (rank <= 100) (semantic rank 17, BM25 rank 334, keywords ['redis', 'chat', 'history', 'obtain', 'client', 'connection', 'including', 'sentinel', 'cluster', 'deployments']).

## lc07 · cross_file · dev

Which code builds the request body that the Bedrock chat model sends for each model provider?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `llms/bedrock.py::LLMInputOutputAdapter.prepare_input` line 123: not in the candidate pool
- grade 1: `llms/bedrock.py::BedrockBase._prepare_input_and_invoke` line 521: not in the candidate pool
- grade 1: `chat_models/bedrock.py::BedrockChat._generate` line 251: F22 → position 11 (logit -2.263)

Shipped default top 5: 1. `llms/bedrock.py::BedrockBase._get_bedrock_services_signal`; 2. `chat_models/bedrock.py::BedrockChat`; 3. `embeddings/bedrock.py::BedrockEmbeddings._embedding_func`; 4. `chat_models/bedrock.py::BedrockChat._generate`; 5. `tools/openapi/utils/api_models.py::APIRequestBodyProperty`
- Missed in top 5: `llms/bedrock.py :: LLMInputOutputAdapter.prepare_input`. neither signal ranks it in its first 100 (semantic rank None, BM25 rank None, keywords ['code', 'builds', 'request', 'body', 'bedrock', 'chat', 'model', 'sends', 'provider']).
- Missed in top 5: `llms/bedrock.py :: BedrockBase._prepare_input_and_invoke`. just outside candidate pool (rank <= 100) (semantic rank 63, BM25 rank 162, keywords ['code', 'builds', 'request', 'body', 'bedrock', 'chat', 'model', 'sends', 'provider']).
- Missed in top 5: `chat_models/bedrock.py :: BedrockChat._generate`. in candidate pool, ranked below 10 (semantic rank 13, BM25 rank None, keywords ['code', 'builds', 'request', 'body', 'bedrock', 'chat', 'model', 'sends', 'provider']).

## lc08 · cross_file · heldout

When FAISS returns MMR results, which shared routine picks the diverse subset?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.11 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.17 | 0.00 / 0.17 | 0.00 / 0.17 | 0.00 / 0.00 |

- grade 2: `vectorstores/utils.py::maximal_marginal_relevance` line 23: not in the candidate pool
- grade 1: `vectorstores/faiss.py::FAISS.max_marginal_relevance_search_with_score_by_vector` line 560: F17 → position 6 (logit 0.816, anchor past char 512)

Shipped default top 5: 1. `vectorstores/faiss.py::FAISS.max_marginal_relevance_search_with_score_by_vector`; 2. `vectorstores/sklearn.py::SKLearnVectorStore.max_marginal_relevance_search`; 3. `vectorstores/faiss.py::FAISS.amax_marginal_relevance_search_by_vector`; 4. `vectorstores/azuresearch.py::AzureSearch.as_retriever`; 5. `vectorstores/faiss.py::FAISS.amax_marginal_relevance_search_with_score_by_vector`
- Missed in top 5: `vectorstores/utils.py :: maximal_marginal_relevance`. neither signal ranks it in its first 100 (semantic rank None, BM25 rank None, keywords ['faiss', 'returns', 'mmr', 'results', 'shared', 'routine', 'picks', 'diverse', 'subset']).
- Missed in top 5: `vectorstores/faiss.py :: FAISS.max_marginal_relevance_search_with_score_by_vector`. in candidate pool, ranked below 10 (semantic rank 9, BM25 rank 193, keywords ['faiss', 'returns', 'mmr', 'results', 'shared', 'routine', 'picks', 'diverse', 'subset']).

## lc09 · cross_file · dev

How does Chroma's diversity search combine a database query with client-side re-selection?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `vectorstores/chroma.py::Chroma.max_marginal_relevance_search_by_vector` line 517: not in the candidate pool
- grade 1: `vectorstores/utils.py::maximal_marginal_relevance` line 23: not in the candidate pool

Shipped default top 5: 1. `vectorstores/hanavector.py::HanaDB.max_marginal_relevance_search`; 2. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search`; 3. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search_by_vector`; 4. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search`; 5. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search_by_vector`
- Missed in top 5: `vectorstores/chroma.py :: Chroma.max_marginal_relevance_search_by_vector`. just outside candidate pool (rank <= 100) (semantic rank 21, BM25 rank None, keywords ["chroma's", 'diversity', 'search', 'combine', 'database', 'query', 'client-side', 're-selection']).
- Missed in top 5: `vectorstores/utils.py :: maximal_marginal_relevance`. neither signal ranks it in its first 100 (semantic rank None, BM25 rank None, keywords ["chroma's", 'diversity', 'search', 'combine', 'database', 'query', 'client-side', 're-selection']).

## lc10 · cross_file · heldout

How does the PDF loader hand a file to the parser that extracts each page?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `document_loaders/pdf.py::PyPDFLoader.lazy_load` line 193: not in the candidate pool
- grade 2: `document_loaders/parsers/pdf.py::PyPDFParser.lazy_parse` line 95: not in the candidate pool

Shipped default top 5: 1. `document_loaders/pdf.py::PyPDFLoader`; 2. `document_loaders/parsers/pdf.py::PDFMinerParser.__init__`; 3. `document_loaders/pdf.py::PyPDFDirectoryLoader`; 4. `document_loaders/pdf.py::PDFMinerPDFasHTMLLoader.lazy_load`; 5. `document_loaders/parsers/pdf.py::PDFMinerParser`
- Missed in top 5: `document_loaders/pdf.py :: PyPDFLoader.lazy_load`. just outside candidate pool (rank <= 100) (semantic rank 26, BM25 rank None, keywords ['pdf', 'loader', 'hand', 'file', 'parser', 'extracts', 'page']).
- Missed in top 5: `document_loaders/parsers/pdf.py :: PyPDFParser.lazy_parse`. just outside candidate pool (rank <= 100) (semantic rank 33, BM25 rank None, keywords ['pdf', 'loader', 'hand', 'file', 'parser', 'extracts', 'page']).

## lc11 · behaviour · dev

Which OpenAI errors cause a chat completion to be retried?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.50 / 0.20 | 0.00 / 0.00 | 0.00 / 0.11 | 0.50 / 1.00 | 0.50 / 1.00 | 0.50 / 1.00 | 0.00 / 0.11 |

- grade 2: `chat_models/openai.py::_create_retry_decorator` line 91: not in the candidate pool
- grade 1: `chat_models/openai.py::ChatOpenAI.completion_with_retry` line 359: F9 → position 1 (logit 1.836, anchor past char 512)

Shipped default top 5: 1. `chat_models/openai.py::ChatOpenAI._completion_with_retry`; 2. `chat_models/fireworks.py::_completion_with_retry`; 3. `chat_models/openai.py::_completion_with_retry`; 4. `callbacks/infino_callback.py::InfinoCallbackHandler.on_llm_end`; 5. `chat_models/anyscale.py::ChatAnyscale.validate_environment`
- Missed in top 5: `chat_models/openai.py :: _create_retry_decorator`. just outside candidate pool (rank <= 100) (semantic rank 47, BM25 rank 86, keywords ['openai', 'errors', 'cause', 'chat', 'completion', 'retried']).
- Missed in top 5: `chat_models/openai.py :: ChatOpenAI.completion_with_retry`. found, ranked 6-10 (semantic rank 5, BM25 rank 24, keywords ['openai', 'errors', 'cause', 'chat', 'completion', 'retried']).

## lc12 · behaviour · heldout

What happens if the network connection drops while a web page is being fetched asynchronously?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 0.00 / 0.00 | 1.00 / 1.00 | 1.00 / 0.25 | 1.00 / 0.25 | 1.00 / 0.25 | 1.00 / 1.00 |

- grade 2: `document_loaders/web_base.py::WebBaseLoader._fetch` line 142: F1 → position 4 (logit -6.955, anchor past char 512), F3 → position 12 (logit -9.615)

Shipped default top 5: 1. `document_loaders/web_base.py::WebBaseLoader._fetch`; 2. `tools/playwright/get_elements.py::GetElementsTool`; 3. `document_loaders/web_base.py::WebBaseLoader._fetch`; 4. `retrievers/web_research.py::WebResearchRetriever.from_llm`; 5. `document_loaders/web_base.py::WebBaseLoader._fetch_with_rate_limit`

## lc13 · behaviour · dev

How does the sitemap loader process a sitemap in blocks, and what if the requested block does not exist?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.25 | 0.00 / 0.17 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

- grade 2: `document_loaders/sitemap.py::SitemapLoader.lazy_load` line 220: F1 → position 1 (logit 4.233), F15 → position 9 (logit -2.519, anchor past char 512)

Shipped default top 5: 1. `document_loaders/sitemap.py::SitemapLoader.lazy_load`; 2. `document_loaders/sitemap.py::SitemapLoader.__init__`; 3. `document_loaders/sitemap.py::SitemapLoader.__init__`; 4. `document_loaders/sitemap.py::SitemapLoader.__init__`; 5. `document_loaders/sitemap.py::SitemapLoader.__init__`

## lc14 · behaviour · heldout

Does the shell tool ask the user for confirmation before running commands?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 0.00 / 0.10 | 1.00 / 0.25 | 1.00 / 0.33 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.25 |

- grade 2: `tools/shell/tool.py::ShellTool._run` line 91: F4 → position 3 (logit -3.226, anchor past char 512)

Shipped default top 5: 1. `tools/shell/tool.py::ShellInput._validate_commands`; 2. `tools/shell/tool.py::ShellTool`; 3. `tools/shell/tool.py::ShellTool._run`; 4. `tools/shell/tool.py::ShellTool._run`; 5. `tools/interaction/tool.py::StdInInquireTool`

## lc15 · behaviour · dev

How does the file-backed conversation store add a new message?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 0.00 / 0.00 | 1.00 / 1.00 | 0.00 / 0.17 | 1.00 / 0.20 | 1.00 / 0.20 | 1.00 / 1.00 |

- grade 2: `chat_message_histories/file.py::FileChatMessageHistory.add_message` line 36: F1 → position 6 (logit -0.553)

Shipped default top 5: 1. `chat_message_histories/file.py::FileChatMessageHistory.add_message`; 2. `chat_message_histories/file.py::FileChatMessageHistory`; 3. `chat_message_histories/zep.py::ZepChatMessageHistory.add_ai_message`; 4. `chat_message_histories/file.py::FileChatMessageHistory.messages`; 5. `chat_message_histories/zep.py::ZepChatMessageHistory.add_user_message`

## lc16 · transformation · heldout

How are LangChain message objects converted into OpenAI role dictionaries?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 0.00 / 0.00 | 1.00 / 0.20 | 1.00 / 0.20 | 1.00 / 0.33 | 1.00 / 0.33 | 1.00 / 0.20 |

- grade 2: `adapters/openai.py::convert_message_to_dict` line 125: F5 → position 5 (logit 3.834, anchor past char 512)

Shipped default top 5: 1. `adapters/openai.py::convert_dict_to_message`; 2. `adapters/openai.py::convert_openai_messages`; 3. `chat_models/llamacpp.py::_convert_dict_to_message`; 4. `chat_models/llamacpp.py::_convert_message_to_dict`; 5. `adapters/openai.py::convert_message_to_dict`

## lc17 · transformation · dev

How does a row of a CSV file become a document?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.20 | 0.00 / 0.10 | 1.00 / 0.20 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.20 |

- grade 2: `document_loaders/csv_loader.py::CSVLoader.__read_file` line 53: F5 → position 2 (logit 0.227)

Shipped default top 5: 1. `document_loaders/csv_loader.py::CSVLoader`; 2. `document_loaders/csv_loader.py::UnstructuredCSVLoader`; 3. `document_loaders/csv_loader.py::CSVLoader.__init__`; 4. `document_loaders/csv_loader.py::CSVLoader.__init__`; 5. `document_loaders/csv_loader.py::CSVLoader.__read_file`

## lc18 · transformation · heldout

How is raw HTML turned into markdown-like plain text for existing documents?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `document_transformers/html2text.py::Html2TextTransformer.transform_documents` line 38: not in the candidate pool

Shipped default top 5: 1. `document_transformers/markdownify.py::MarkdownifyTransformer`; 2. `callbacks/mlflow_callback.py::construct_html_from_prompt_and_generation`; 3. `document_transformers/markdownify.py::MarkdownifyTransformer.transform_documents`; 4. `document_loaders/web_base.py::WebBaseLoader._scrape`; 5. `document_loaders/docusaurus.py::DocusaurusLoader`
- Missed in top 5: `document_transformers/html2text.py :: Html2TextTransformer.transform_documents`. just outside candidate pool (rank <= 100) (semantic rank 29, BM25 rank None, keywords ['raw', 'html', 'turned', 'markdown-like', 'plain', 'text', 'existing', 'documents']).

## lc19 · transformation · dev

How are texts that exceed the embedding model's context length split into tokens before embedding?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 1.00 / 0.33 | 1.00 / 1.00 | 1.00 / 0.33 | 1.00 / 0.33 | 1.00 / 0.50 | 1.00 / 1.00 |

- grade 2: `embeddings/openai.py::OpenAIEmbeddings._get_len_safe_embeddings` line 398: F2 → position 3 (logit 1.75), F1 → position 5 (logit 0.996)

Shipped default top 5: 1. `embeddings/openai.py::OpenAIEmbeddings._get_len_safe_embeddings`; 2. `embeddings/openai.py::OpenAIEmbeddings._get_len_safe_embeddings`; 3. `embeddings/openai.py::OpenAIEmbeddings._aget_len_safe_embeddings`; 4. `embeddings/openai.py::OpenAIEmbeddings._aget_len_safe_embeddings`; 5. `embeddings/openai.py::OpenAIEmbeddings._aget_len_safe_embeddings`

## lc20 · transformation · heldout

How are long database cell values shortened before being returned?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.33 | 0.00 / 0.00 | 0.00 / 0.17 | 0.00 / 0.00 | 0.00 / 0.10 | 0.00 / 0.00 | 0.00 / 0.17 |

- grade 2: `utilities/sql_database.py::truncate_word` line 31: F6 → position 11 (logit -11.034)

Shipped default top 5: 1. `document_loaders/notebook.py::concatenate_cells`; 2. `document_loaders/notebook.py::concatenate_cells`; 3. `utilities/sql_database.py::SQLDatabase._get_sample_rows`; 4. `utilities/sql_database.py::SQLDatabase.run`; 5. `document_loaders/notebook.py::concatenate_cells`
- Missed in top 5: `utilities/sql_database.py :: truncate_word`. found, ranked 6-10 (semantic rank 3, BM25 rank None, keywords ['long', 'database', 'cell', 'values', 'shortened', 'returned']).

## lc21 · errors · dev

What does the SQL helper return when a query raises a database error instead of throwing?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 1.00 / 0.25 | 1.00 / 1.00 | 1.00 / 0.20 | 1.00 / 0.20 | 0.00 / 0.14 | 1.00 / 1.00 |

- grade 2: `utilities/sql_database.py::SQLDatabase.run_no_throw` line 538: F1 → position 5 (logit -2.515, anchor past char 512)

Shipped default top 5: 1. `utilities/sql_database.py::SQLDatabase.run_no_throw`; 2. `utilities/spark_sql.py::SparkSQL.run_no_throw`; 3. `utilities/spark_sql.py::SparkSQL.run_no_throw`; 4. `utilities/sql_database.py::SQLDatabase.run_no_throw`; 5. `vectorstores/oraclevs.py::_handle_exceptions`

## lc22 · errors · heldout

How does the plain text loader cope with a file that is not valid in the expected encoding?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 0.00 / 0.00 | 1.00 / 0.33 | 1.00 / 0.25 | 1.00 / 0.25 | 1.00 / 0.20 | 1.00 / 0.33 |

- grade 2: `document_loaders/text.py::TextLoader.lazy_load` line 44: F3 → position 4 (logit -3.461)

Shipped default top 5: 1. `document_loaders/text.py::TextLoader`; 2. `document_loaders/helpers.py::detect_file_encodings`; 3. `document_loaders/text.py::TextLoader.lazy_load`; 4. `document_loaders/csv_loader.py::CSVLoader.lazy_load`; 5. `document_loaders/chm.py::CHMParser.load`

## lc23 · errors · dev

Why does loading a saved FAISS index fail unless an explicit opt-in flag is passed?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.50 / 1.00 | 0.00 / 0.00 | 0.00 / 0.17 | 0.50 / 0.20 | 0.50 / 0.20 | 0.00 / 0.00 |

- grade 2: `vectorstores/faiss.py::FAISS.load_local` line 1076: not in the candidate pool
- grade 1: `vectorstores/faiss.py::FAISS.save_local` line 1051: F16 → position 6 (logit -4.307, anchor past char 512)

Shipped default top 5: 1. `vectorstores/faiss.py::dependable_faiss_import`; 2. `vectorstores/faiss.py::FAISS.load_local`; 3. `vectorstores/faiss.py::FAISS.load_local`; 4. `vectorstores/faiss.py::FAISS.load_local`; 5. `vectorstores/hippo.py::Hippo._create_index`
- Missed in top 5: `vectorstores/faiss.py :: FAISS.load_local`. just outside candidate pool (rank <= 100) (semantic rank 18, BM25 rank 433, keywords ['loading', 'saved', 'faiss', 'index', 'fail', 'unless', 'explicit', 'opt-in', 'flag', 'passed']).
- Missed in top 5: `vectorstores/faiss.py :: FAISS.save_local`. in candidate pool, ranked below 10 (semantic rank 55, BM25 rank 1, keywords ['loading', 'saved', 'faiss', 'index', 'fail', 'unless', 'explicit', 'opt-in', 'flag', 'passed']).

## lc24 · errors · heldout

What happens when writing to the Redis LLM cache fails?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.14 | 0.00 / 0.00 | 0.00 / 0.11 | 1.00 / 0.33 | 1.00 / 0.50 | 1.00 / 0.50 | 0.00 / 0.11 |

- grade 2: `cache.py::RedisCache.update` line 495: F9 → position 3 (logit -2.244, anchor past char 512)

Shipped default top 5: 1. `cache.py::RedisCache.__init__`; 2. `cache.py::AsyncRedisCache.__init__`; 3. `cache.py::RedisCache.__init__`; 4. `cache.py::AsyncRedisCache.__init__`; 5. `cache.py::UpstashRedisCache.__init__`
- Missed in top 5: `cache.py :: RedisCache.update`. found, ranked 6-10 (semantic rank 7, BM25 rank 121, keywords ['happens', 'writing', 'redis', 'llm', 'cache', 'fails']).

## lc25 · errors · dev

What is returned when the academic paper search API raises an exception?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `utilities/arxiv.py::ArxivAPIWrapper.run` line 117: not in the candidate pool

Shipped default top 5: 1. `retrievers/web_research.py::WebResearchRetriever`; 2. `retrievers/dria_index.py::DriaRetriever._get_relevant_documents`; 3. `retrievers/google_vertex_ai_search.py::GoogleVertexAISearchRetriever.get_relevant_documents_with_response`; 4. `utilities/searchapi.py::SearchApiAPIWrapper.results`; 5. `retrievers/tavily_search_api.py::TavilySearchAPIRetriever._get_relevant_documents`
- Missed in top 5: `utilities/arxiv.py :: ArxivAPIWrapper.run`. neither signal ranks it in its first 100 (semantic rank 135, BM25 rank 405, keywords ['returned', 'academic', 'paper', 'search', 'api', 'raises', 'exception']).

## lc26 · config · heldout

Which environment variables supply the Azure OpenAI chat credentials and endpoint settings?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.11 | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 / 0.50 | 1.00 / 0.33 | 0.00 / 0.17 | 0.00 / 0.00 |

- grade 2: `chat_models/azure_openai.py::AzureChatOpenAI.validate_environment` line 121: F17 → position 2 (logit 3.148)

Shipped default top 5: 1. `chat_models/azure_openai.py::AzureChatOpenAI`; 2. `llms/openai.py::AzureOpenAI.validate_environment`; 3. `llms/sambanova.py::SambaStudio`; 4. `chat_models/azure_openai.py::AzureChatOpenAI.validate_environment`; 5. `llms/predictionguard.py::PredictionGuard`
- Missed in top 5: `chat_models/azure_openai.py :: AzureChatOpenAI.validate_environment`. in candidate pool, ranked below 10 (semantic rank 9, BM25 rank None, keywords ['environment', 'variables', 'supply', 'azure', 'openai', 'chat', 'credentials', 'endpoint', 'settings']).

## lc27 · config · dev

How can AVX2 optimisations be turned off when FAISS is imported?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 1.00 / 0.50 | 1.00 / 0.25 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 0.25 |

- grade 2: `vectorstores/faiss.py::dependable_faiss_import` line 48: F4 → position 1 (logit 3.621)

Shipped default top 5: 1. `vectorstores/faiss.py::FAISS.__from`; 2. `vectorstores/faiss.py::dependable_faiss_import`; 3. `embeddings/optimum_intel.py::QuantizedBiEncoderEmbeddings.load_model`; 4. `vectorstores/faiss.py::dependable_faiss_import`; 5. `vectorstores/faiss.py::FAISS.amax_marginal_relevance_search_with_score_by_vector`

## lc28 · config · heldout

What environment variables does the Slack integration read to authenticate?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 0.00 / 0.00 | 1.00 / 0.25 | 1.00 / 0.50 | 1.00 / 0.50 | 1.00 / 0.33 | 1.00 / 0.20 |

- grade 2: `tools/slack/utils.py::login` line 24: F4 → position 2 (logit -0.838)

Shipped default top 5: 1. `tools/office365/utils.py::authenticate`; 2. `chat_loaders/slack.py::SlackChatLoader.__init__`; 3. `tools/slack/utils.py::login`; 4. `embeddings/yandex.py::YandexGPTEmbeddings`; 5. `tools/slack/utils.py::login`

## lc29 · config · dev

Which settings are needed to authenticate the GitHub integration as an app?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 / 0.25 | 1.00 / 0.25 | 0.00 / 0.17 | 0.00 / 0.00 |

- grade 2: `utilities/github.py::GitHubAPIWrapper.validate_environment` line 55: F19 → position 4 (logit -5.394, anchor past char 512)

Shipped default top 5: 1. `tools/office365/utils.py::authenticate`; 2. `utilities/github.py::GitHubAPIWrapper.validate_environment`; 3. `utilities/github.py::GitHubAPIWrapper.validate_environment`; 4. `document_loaders/github.py::BaseGitHubLoader.headers`; 5. `document_loaders/pebblo.py::PebbloSafeLoader._get_app_details`
- Missed in top 5: `utilities/github.py :: GitHubAPIWrapper.validate_environment`. in candidate pool, ranked below 10 (semantic rank 11, BM25 rank 130, keywords ['settings', 'needed', 'authenticate', 'github', 'integration', 'app']).

## lc30 · config · heldout

Which Python versions and core packages does this library require?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `pyproject.toml::None` line 11: not in the candidate pool

Shipped default top 5: 1. `utilities/stackexchange.py::utilities/stackexchange.py::imports`; 2. `callbacks/llmonitor_callback.py::LLMonitorCallbackHandler.__init__`; 3. `utilities/merriam_webster.py::utilities/merriam_webster.py::imports`; 4. `utilities/stackexchange.py::StackExchangeAPIWrapper.validate_environment`; 5. `document_loaders/parsers/language/elixir.py::document_loaders/parsers/language/elixir.py::imports`
- Missed in top 5: `pyproject.toml :: None`. not indexed (semantic rank None, BM25 rank None, keywords ['python', 'versions', 'core', 'packages', 'library', 'require']).

## lc31 · external · dev

What endpoint and parameters does the Tavily web search integration use?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.10 | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 / 0.20 | 1.00 / 0.25 | 0.00 / 0.17 | 0.00 / 0.00 |

- grade 2: `utilities/tavily_search.py::TavilySearchAPIWrapper.raw_results` line 51: F15 → position 5 (logit -1.944)

Shipped default top 5: 1. `tools/tavily_search/tool.py::TavilyAnswer`; 2. `utilities/tavily_search.py::TavilySearchAPIWrapper`; 3. `retrievers/web_research.py::WebResearchRetriever.from_llm`; 4. `retrievers/web_research.py::WebResearchRetriever.from_llm`; 5. `utilities/tavily_search.py::TavilySearchAPIWrapper.results`
- Missed in top 5: `utilities/tavily_search.py :: TavilySearchAPIWrapper.raw_results`. in candidate pool, ranked below 10 (semantic rank 10, BM25 rank None, keywords ['endpoint', 'parameters', 'tavily', 'web', 'search', 'integration', 'use']).

## lc32 · external · heldout

How are vector store classes imported lazily so optional packages are not required up front?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 |

- grade 2: `vectorstores/__init__.py::__getattr__` line 514: not in the candidate pool

Shipped default top 5: 1. `vectorstores/faiss.py::dependable_faiss_import`; 2. `vectorstores/annoy.py::dependable_annoy_import`; 3. `vectorstores/usearch.py::dependable_usearch_import`; 4. `tools/vectorstore/tool.py::BaseVectorStoreTool`; 5. `tools/vectorstore/__init__.py::tools/vectorstore/__init__.py`
- Missed in top 5: `vectorstores/__init__.py :: __getattr__`. neither signal ranks it in its first 100 (semantic rank None, BM25 rank None, keywords ['vector', 'store', 'classes', 'imported', 'lazily', 'optional', 'packages', 'required', 'front']).

## lc33 · external · dev

Which actions can an agent perform on email through the Gmail toolkit?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 0.50 | 0.00 / 0.00 | 1.00 / 0.25 | 1.00 / 0.33 | 1.00 / 0.33 | 1.00 / 0.50 | 1.00 / 0.25 |

- grade 2: `agent_toolkits/gmail/toolkit.py::GmailToolkit.get_tools` line 54: F4 → position 3 (logit -0.68)

Shipped default top 5: 1. `agent_toolkits/gmail/toolkit.py::GmailToolkit`; 2. `tools/zapier/tool.py::ZapierNLARunAction`; 3. `agent_toolkits/zapier/toolkit.py::ZapierToolkit.from_zapier_nla_wrapper`; 4. `agent_toolkits/gmail/toolkit.py::GmailToolkit.get_tools`; 5. `agent_toolkits/zapier/toolkit.py::ZapierToolkit.async_from_zapier_nla_wrapper`

## lc34 · external · heldout

How does the Gmail integration obtain and refresh OAuth tokens?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 1.00 / 1.00 | 0.00 / 0.00 | 1.00 / 0.50 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 0.50 |

- grade 2: `tools/gmail/utils.py::get_gmail_credentials` line 86: F2 → position 1 (logit 1.834, anchor past char 512)

Shipped default top 5: 1. `tools/gmail/utils.py::build_resource_service`; 2. `tools/gmail/utils.py::get_gmail_credentials`; 3. `tools/gmail/utils.py::get_gmail_credentials`; 4. `tools/gmail/utils.py::import_installed_app_flow`; 5. `tools/gmail/utils.py::get_gmail_credentials`

## lc35 · external · dev

Can chat history stored in DynamoDB be encrypted on the client side with a KMS key?

| semantic | BM25 | RRF | +rerank | +MMR .9 | +MMR .7 | shipped |
|---|---|---|---|---|---|---|
| 0.00 / 0.11 | 0.00 / 0.00 | 0.00 / 0.00 | 1.00 / 0.33 | 1.00 / 0.33 | 1.00 / 0.20 | 0.00 / 0.00 |

- grade 2: `chat_message_histories/dynamodb.py::DynamoDBChatMessageHistory.__init__` line 99: F16 → position 3 (logit 2.081)

Shipped default top 5: 1. `chat_message_histories/dynamodb.py::DynamoDBChatMessageHistory`; 2. `chat_message_histories/elasticsearch.py::ElasticsearchChatMessageHistory`; 3. `chat_message_histories/dynamodb.py::chat_message_histories/dynamodb.py`; 4. `chat_message_histories/mongodb.py::MongoDBChatMessageHistory`; 5. `chat_message_histories/dynamodb.py::chat_message_histories/dynamodb.py::imports`
- Missed in top 5: `chat_message_histories/dynamodb.py :: DynamoDBChatMessageHistory.__init__`. in candidate pool, ranked below 10 (semantic rank 9, BM25 rank None, keywords ['chat', 'history', 'stored', 'dynamodb', 'encrypted', 'client', 'side', 'kms', 'key']).

## lc36 · unanswerable · heldout

What requests-per-second limit does the Tavily integration enforce on the client side?

Unanswerable: utilities/tavily_search.py has no rate limiting, throttling or retry code. Retrieval metrics do not apply. Top reranker logit: -7.965.

Shipped default top 5: 1. `callbacks/upstash_ratelimit_callback.py::UpstashRatelimitHandler.__init__`; 2. `vectorstores/redis/filters.py::RedisFilterField._set_value`; 3. `callbacks/upstash_ratelimit_callback.py::UpstashRatelimitHandler.__init__`; 4. `retrievers/tavily_search_api.py::TavilySearchAPIRetriever._get_relevant_documents`; 5. `callbacks/upstash_ratelimit_callback.py::UpstashRatelimitHandler.on_chain_start`

## lc37 · unanswerable · dev

What query latency does the Chroma integration achieve with one million documents?

Unanswerable: no benchmark or latency figure exists in vectorstores/chroma.py. Retrieval metrics do not apply. Top reranker logit: -3.616.

Shipped default top 5: 1. `vectorstores/chroma.py::Chroma.from_documents`; 2. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search`; 3. `vectorstores/azure_cosmos_db.py::AzureCosmosDBVectorSearch.create_index`; 4. `vectorstores/chroma.py::Chroma.max_marginal_relevance_search`; 5. `vectorstores/azure_cosmos_db.py::AzureCosmosDBVectorSearch.create_index`

## lc38 · unanswerable · heldout

Which team or person is responsible for maintaining the Bedrock integration?

Unanswerable: neither Bedrock module names an owner and pyproject lists no authors. Retrieval metrics do not apply. Top reranker logit: -7.286.

Shipped default top 5: 1. `callbacks/manager.py::get_bedrock_anthropic_callback`; 2. `callbacks/manager.py::get_bedrock_anthropic_callback`; 3. `llms/bedrock.py::BedrockBase._prepare_input_and_invoke`; 4. `utilities/clickup.py::ClickupAPIWrapper.get_authorized_teams`; 5. `llms/bedrock.py::BedrockBase._get_bedrock_services_signal`

## lc39 · unanswerable · dev

Is the OpenAI chat integration certified as HIPAA compliant?

Unanswerable: no compliance statement in the OpenAI or Azure chat modules. Retrieval metrics do not apply. Top reranker logit: -1.757.

Shipped default top 5: 1. `chat_models/perplexity.py::ChatPerplexity.validate_environment`; 2. `chat_loaders/langsmith.py::LangSmithDatasetChatLoader.lazy_load`; 3. `chat_models/octoai.py::ChatOctoAI.validate_environment`; 4. `callbacks/infino_callback.py::InfinoCallbackHandler.on_llm_end`; 5. `chat_models/anyscale.py::ChatAnyscale.validate_environment`

## lc40 · unanswerable · heldout

Why did the maintainers decide that FAISS should be the recommended vector store over the others?

Unanswerable: no module records such a recommendation or its rationale. Retrieval metrics do not apply. Top reranker logit: -4.287.

Shipped default top 5: 1. `vectorstores/faiss.py::dependable_faiss_import`; 2. `vectorstores/faiss.py::dependable_faiss_import`; 3. `vectorstores/opensearch_vector_search.py::OpenSearchVectorSearch.similarity_search`; 4. `vectorstores/opensearch_vector_search.py::OpenSearchVectorSearch.similarity_search`; 5. `vectorstores/singlestoredb.py::SingleStoreDB.__init__`
