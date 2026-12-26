import type { Page } from '../types';
import { callout, code, h2, h3, ol, p, qa, quiz, table, ul } from '../h';

export const phase0: Page = {
  slug: 'phase-0',
  nav: 'Phase 0 · Graph repair',
  title: 'Phase 0 — Graph Infrastructure Repair',
  status: 'implemented',
  summary: 'call_graph.json ko sahi tarah se padhna: KnowledgeGraph aur agent tools ko real data format ke saath match karna.',
  requires: [],
  syncedWith: '2026-12-06',
  blocks: [
    callout('info', 'Phase 1B ke baad update', 'Ye page Phase 0 ke waqt ka implementation describe karta hai, aur uska reader contract (`normalize_call_graph`) ab bhi use hota hai — par ab wo `schema_version` 1 aur 2 dono padhta hai (default identity = qualified names; `identity="symbol"` collision-free IDs deta hai). Phase 1B ne `call_graph_builder` badal diya, isliye neeche jahan "strict xfail" ya "~25% resolved" likha hai wo **Phase 0 ke waqt ki sthiti** hai: xfail test ab normal passing test hai aur resolution rate Phase 1B page par hai.'),
    // ───────────────────────────── A ─────────────────────────────
    h2('A. Phase introduction', 'intro'),
    p('Phase 0 ek **bug-fix + data contract** phase hai. CodeAutopsy ka parser (`parsing/call_graph_builder.py`) ek file likhta hai: `call_graph.json`. Is file ko teen jagah padha jaata hai — RAG ka `KnowledgeGraph`, ek doosra `CodeKnowledgeGraph`, aur LangGraph agent ke tools. Problem ye thi ki **padhne wale code ko galat format ki ummeed thi**.'),
    callout('danger', 'Kya toota hua tha (verified, reproduce kiya gaya)', 'Real ingested repo (`dhrv9023__reponnator`) par `KnowledgeGraph(...)` aur `CodeKnowledgeGraph(...)` dono ne **0 nodes aur 0 edges** load kiye. Koi error nahi aaya — bas graph khaali tha. Agent ke `get_node_from_call_graph` aur `get_hub_nodes` ne `AttributeError` diya (`list` object has no attribute `get` / `keys`).'),
    h3('Pehle kya tha, aur dikkat kya thi?'),
    ul(
      'Writer (`call_graph_builder`) file mein `nodes` (list of names), `adjacency`, `reverse_adjacency` aur `edges` likhta hai. Har edge mein `caller_qualified`, `callee_resolved`, `is_resolved` keys hoti hain.',
      'Reader (`graph/__init__.py`, `graph/code_knowledge_graph.py`) `functions` key aur edge ki `caller` / `callee` keys dhoondh raha tha. Ye keys file mein hain hi nahi → loop mein kuch add hi nahi hua.',
      'Agent tools ne maan liya ki `nodes` ek dict hai (`nodes.get(name)`, `nodes.keys()`), jabki file mein wo ek list hai.',
      '`agent/tools/__init__.py` ne function `graph_lookup` ko package ke naam par bind kiya, jisse submodule `agent.tools.graph_lookup` function se **shadow** ho gaya.',
    ),
    p('**Kyun zaroori tha?** RAG ka graph-expansion step (callers/callees ko context mein jodna) aur agent ka traversal dono is graph par depend karte hain. Graph khaali ho toh architecture questions ko caller/callee context milta hi nahi — aur kisi ko pata bhi nahi chalta kyunki system crash nahi karta, bas chupchaap kam useful ho jaata hai. Isko **silent failure** kehte hain.'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Concepts from scratch', 'concepts'),
    h3('Graph, node, edge'),
    p('**Graph** objects (nodes) aur unke beech ke relationships (edges) ka model hai. Maano `process_order()` ke andar `validate_payment()` call hota hai. Toh `process_order` ek **node** hai, `validate_payment` doosra node, aur "ye us ko call karta hai" wala relation ek **edge**: `process_order → validate_payment`. Edge ki ek direction hoti hai (A call karta hai B ko, B A ko nahi) — isliye ye **directed graph** hai.'),
    { t: 'diagram', diagram: {
      kind: 'graph', width: 560, height: 190,
      caption: 'Chhota call graph. Solid arrow = resolved call (hume pata hai target kaunsa function hai). Dashed arrow = unresolved (parser ne call dekhi, par target nahi pata — jaise library function). Unresolved edge ka koi node nahi hota, isliye wo graph mein add nahi hoti.',
      nodes: [
        { id: 'a', x: 70, y: 95, label: 'main' },
        { id: 'b', x: 250, y: 50, label: 'load_cfg' },
        { id: 'c', x: 250, y: 145, label: 'handler' },
        { id: 'd', x: 440, y: 50, label: 'read_file' },
        { id: 'x', x: 440, y: 145, label: '?', tone: 'bad' },
      ],
      edges: [
        { from: 'a', to: 'b' }, { from: 'c', to: 'b' }, { from: 'b', to: 'd' }, { from: 'c', to: 'x', dashed: true, label: 'unresolved' },
      ],
    } },
    h3('Adjacency list'),
    p('Graph ko memory/file mein store karne ka simple tareeka: har node ke saath uski neighbours ki list.'),
    code('json', `{
  "adjacency":         { "main": ["load_cfg"], "handler": ["load_cfg"], "load_cfg": ["read_file"] },
  "reverse_adjacency": { "load_cfg": ["main", "handler"], "read_file": ["load_cfg"] }
}`, 'adjacency list (forward = kaun kisko call karta hai, reverse = kaun kisse call hota hai)'),
    p('`adjacency` se "main kya-kya call karta hai?" O(1) mein mil jaata hai. `reverse_adjacency` se "load_cfg ko kaun-kaun call karta hai?" — jo impact analysis ke liye kaam aata hai.'),
    h3('Call graph'),
    p('Call graph = function-level directed graph jahan edge ka matlab "function A ke body mein function B ka call hai". CodeAutopsy mein ye **static analysis** se banta hai (code ko chalaye bina, AST padh kar). Isliye ye **execution graph nahi** hai: runtime par kaun-sa branch chalega, ya dynamic dispatch (`getattr`, dependency injection) se kya call hoga — ye static call graph nahi pakadta.'),
    h3('Graph traversal (BFS)'),
    p('Traversal matlab graph par ek node se shuru karke connected nodes tak chalna. **BFS (Breadth-First Search)** pehle sabhi paas ke neighbours (depth 1), phir unke neighbours (depth 2) dekhta hai. `KnowledgeGraph.get_neighbors(name, depth=2)` yahi karta hai: callers + callees dono directions mein 2 hop tak.'),
    h3('NetworkX kyun?'),
    p('NetworkX ek Python graph library hai (`DiGraph` = directed graph). Isme BFS, shortest path, PageRank jaise algorithms ready hain. Idea ye hai ki call graph ko **ek baar RAM mein load** karo, phir har traversal in-memory ho. Alternative ye hota ki har neighbour ke liye ChromaDB se chunk fetch karo — vector DB similarity ke liye bana hai, adjacency lookup ke liye nahi, aur har round-trip ka network/disk cost hota hai.'),
    callout('warn', 'Honest note (interview ke liye)', 'README kehta hai "5ms vs 200ms per ChromaDB call". Ye numbers **is project mein maape nahi gaye** (verified nahi). Design reasoning sahi hai (adjacency = graph problem, similarity = vector problem), par speedup ka number claim mat karna.'),
    h3('Schema mismatch aur data contract'),
    p('**Data contract** = writer aur reader ke beech ka agreement: "file mein kaunsi keys hongi, kis type ki". Jab writer `caller_qualified` likhe aur reader `caller` dhoondhe, toh contract toot gaya — ye **schema mismatch** hai. Typed language mein compiler pakadta; JSON/dict mein ye runtime tak chhupa rehta hai, aur `dict.get("caller", "")` jaisi defensive calls ise **error ki jagah khaali result** bana deti hain.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Architecture and workflow', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'compare', caption: 'Phase 0 se pehle aur baad ka data flow (sirf real modules).',
      before: { title: 'Pehle: har reader apna guess', nodes: [
        { title: 'call_graph_builder.py', sub: 'nodes[], adjacency{}, edges[caller_qualified…]' },
        { title: 'call_graph.json' },
        { title: 'KnowledgeGraph._load', sub: 'reads "functions", "caller", "callee"', tone: 'bad' },
        { title: 'Graph: 0 nodes, 0 edges', tone: 'bad' },
      ] },
      after: { title: 'Ab: ek shared normaliser', nodes: [
        { title: 'call_graph_builder.py', sub: 'nodes[], adjacency{}, edges[caller_qualified…]' },
        { title: 'call_graph.json' },
        { title: 'normalize_call_graph()', sub: 'graph/call_graph_schema.py', tone: 'info' },
        { title: 'KnowledgeGraph / CodeKnowledgeGraph / graph_lookup', tone: 'good' },
      ] },
    } },
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Poora data flow: file → normaliser → NetworkX → traversal → RAG context.',
      nodes: [
        { title: 'call_graph.json' }, { title: 'normalize_call_graph', sub: 'NormalizedCallGraph', tone: 'info' },
        { title: 'networkx.DiGraph', sub: 'add_node / add_edge' }, { title: 'get_neighbors / get_callers' },
        { title: 'retriever.py graph expansion', sub: '→ RAG context' },
      ],
    } },
    ol(
      '**Parse** ke end par `parse_orchestrator` `call_graph.json` save karta hai (Phase 2 ka output).',
      '`normalize_call_graph(data)` file ko ek common in-memory shape (`NormalizedCallGraph`) mein badalta hai: nodes ki list, **sirf resolved** edges, aur ek counter `unresolved_edges`.',
      '`KnowledgeGraph._load` aur `CodeKnowledgeGraph._load_call_graph` us shape se NetworkX graph banate hain (`add_node`, `add_edge`). NetworkX install na ho toh dict-based fallback chalta hai — dono ka result same hona chahiye (test hai).',
      'Retriever `get_callers` / `get_neighbors` call karke related chunks fetch karta hai; agent `graph_lookup` se calls/called_by leta hai.',
    ),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Actual code walkthrough', 'code'),
    h3('1. graph/call_graph_schema.py → normalize_call_graph()'),
    ul(
      '**Kya karta hai:** `call_graph.json` ke kisi bhi supported layout ko `NormalizedCallGraph` mein badalta hai.',
      '**Input:** parsed JSON (`dict`). Kuch bhi galat/None aaye toh empty graph — exception nahi.',
      '**Output:** `NormalizedCallGraph(nodes, node_meta, edges, unresolved_edges)`.',
      '**Kyun hai:** taaki "file ka format kya hai" sirf ek jagah likha ho (single source of truth).',
      '**Kaun use karta hai:** `graph/__init__.py`, `graph/code_knowledge_graph.py`, `agent/tools/graph_lookup.py`, aur `tests/`.',
    ),
    code('python', `raw_edges = data.get("edges")
for edge in raw_edges if isinstance(raw_edges, list) else []:
    if not isinstance(edge, dict):
        continue
    if "caller_qualified" in edge or "callee_resolved" in edge:
        caller = edge.get("caller_qualified") or ""
        callee = edge.get("callee_resolved") or ""
        if edge.get("is_resolved") and caller and callee:
            add_edge(caller, callee, {...})
        else:
            result.unresolved_edges += 1
    else:
        # Legacy layout (functions + caller/callee) still supported.
        ...`, 'graph/call_graph_schema.py (edges loop, shortened)'),
    p('Dhyaan do: `is_resolved` ko explicitly check kiya. Agar kisi unresolved edge par galti se `callee_resolved` set ho, tab bhi wo graph edge nahi banegi — warna graph mein jhootha relationship ghus jaata. `add_edge` ke andar `(caller, callee)` pair set mein check hota hai, isliye same call do baar aaye toh ek hi edge banti hai (NetworkX `DiGraph` bhi duplicate edge merge karta, par `MultiDiGraph` — jo `CodeKnowledgeGraph` use karta hai — nahi karta; isliye dedupe yahin kiya).'),
    h3('2. graph/__init__.py → KnowledgeGraph._load()'),
    code('python', `graph = normalize_call_graph(data)
self.unresolved_edge_count = graph.unresolved_edges

for name in graph.nodes:
    meta = graph.node_meta.get(name, {})
    self._nodes[name] = meta
    if self.G is not None:
        self.G.add_node(name, **meta)
    else:
        self._adj.setdefault(name, {"out": [], "in": []})

for caller, callee, attrs in graph.edges:
    if self.G is not None:
        self.G.add_edge(caller, callee, **attrs)
    else:
        self._adj[caller]["out"].append(callee)
        self._adj[callee]["in"].append(caller)`, 'graph/__init__.py'),
    ul(
      'Pehle loader apni `functions`/`caller` keys guess karta tha; ab wo normaliser ka output use karta hai.',
      'Ek aur chhoti galti theek hui: fallback mode (networkx nahi) mein sirf `functions` nodes count hote the. Ab har node `_nodes` mein register hota hai.',
      '`unresolved_edge_count` naya attribute hai: graph ke saath ye bhi pata rehta hai ki kitni calls resolve nahi hui.',
      '**Same change** `CodeKnowledgeGraph._load_call_graph` mein hui (wo `MultiDiGraph` + PageRank/Louvain analytics karta hai).',
    ),
    h3('3. agent/tools/graph_lookup.py'),
    code('python', `def get_node_from_call_graph(qualified_name, call_graph_data) -> dict:
    nodes = call_graph_data.get("nodes", [])
    if isinstance(nodes, dict):
        return nodes.get(qualified_name, {})
    if qualified_name in nodes:
        return {"qualified_name": qualified_name}
    return {}

def get_hub_nodes(call_graph_data, threshold=5):
    reverse = normalize_call_graph(call_graph_data).reverse_adjacency
    hubs = [(n, len(c)) for n, c in reverse.items() if len(c) >= threshold]
    hubs.sort(key=lambda x: (-x[1], x[0]))
    return hubs`, 'agent/tools/graph_lookup.py'),
    ul(
      '`get_node_from_call_graph` ab list-shaped `nodes` handle karta hai. Real format mein per-node metadata hota hi nahi, isliye `{"qualified_name": name}` return hota hai; `fetch_node.py` ise sirf fallback ke taur par use karta hai.',
      '`get_hub_nodes` "hub" = kam se kam `threshold` alag callers wala function. In-degree **resolved edges** se nikalta hai (unresolved call ka koi target node hi nahi) — isliye numbers lower bound hain.',
      '`agent/nodes/initialize.py` ka fallback (`call_graph_data.get("nodes", {}).keys()`) bhi isi bug ka shikaar tha; ab `get_all_functions()` use hota hai.',
    ),
    h3('4. Naming collision: graph_lookup'),
    code('python', `# agent/tools/__init__.py  (pehle)
from .graph_lookup import graph_lookup      # function ne package attribute ko overwrite kar diya
# agent.tools.graph_lookup  → ab function tha, module nahi!`, 'pehle'),
    code('python', `# agent/tools/__init__.py  (ab)
from .graph_lookup import lookup_relationships
__all__ = ["chunk_lookup", "lookup_relationships"]

# agent/tools/graph_lookup.py
graph_lookup = lookup_relationships   # purane imports ke liye alias`, 'ab'),
    p('Python mein `from .graph_lookup import graph_lookup` pehle submodule load karta hai (package par attribute `graph_lookup` = module), phir usi naam par function bind kar deta hai — module attribute **overwrite** ho jaata hai. Fix: package function ko is naam se export hi nahi karta. Purani import line `from agent.tools.graph_lookup import graph_lookup` ab bhi chalti hai (isse `sys.modules` se module milta hai, package attribute se nahi).'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Why this engineering decision?', 'decisions'),
    callout('info', 'Recorded vs retrospective', '**Recorded** = is session mein liya gaya decision (project-records/DECISIONS.md mein bhi hai). **Retrospective** = purane design ka reason jo kisi document mein likha nahi mila — wo main "guess" nahi likhta; unhe *unknown* maano.'),
    table(['Decision', 'Alternatives', 'Kyun chuna (recorded)', 'Trade-off'],
      ['Ek shared `normalize_call_graph`', 'Har loader mein keys patch karna', 'Teen readers the; teen patches dobara drift kar sakte the. Ek contract = ek jagah test.', 'Ek extra module; har read par normalise ka (chhota) cost.'],
      ['Unresolved edges ko graph mein nahi daalna, sirf count karna', 'Placeholder node (`?.name`) banana', 'Unresolved ka target unknown hai; fake node se centrality aur BFS galat hote. Count se measurement (Phase 1A) mil jaata hai.', 'Graph resolved relationships ka subset hai — ye limitation docs mein hai.'],
      ['Legacy layout support rakha', 'Sirf naya format', 'Purane fixtures/exports toote nahi (compatibility).', 'Thoda extra code path (tests ke saath).'],
      ['Function ko `lookup_relationships` naam diya + alias', 'Module rename karna', 'Existing imports (`fetch_node.py`, `expand_neighbors.py`) bina badle chalte rahe.', 'Do naam ek hi function ke.'],
      ['Writer (`call_graph_builder`) ko **nahi** chheda', 'Writer ko reader ke format mein badalna', 'Writer ka format file par save hai aur API/diagram/story use karte hain; reader badalna safer. Resolution improvement Phase 1B ka kaam hai.', 'Builder ka ek defect (neeche) abhi bhi hai.'],
    ),
    callout('warn', 'Kab problem ban sakta hai?', 'Normaliser har baar poora `edges` list scan karta hai. `get_hub_nodes` / `get_all_functions` ko agent loop mein baar-baar bulaoge toh O(E) per call hoga. Abhi chhote graphs ke liye theek hai; badi repo par cache karna padega (abhi implement nahi kiya).'),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Testing and verification', 'testing'),
    p('Test file: `codeautopsy/tests/test_phase0_graph.py`. Fixture hand-written JSON nahi hai — **real writer** (`build_call_graph`) se banta hai aur file mein round-trip hota hai, taaki writer ya reader mein change aaye toh test fail ho.'),
    code('bash', `cd Reponnator
codeautopsy/venv/Scripts/python.exe -m pytest codeautopsy/tests/test_phase0_graph.py -q`, 'run karne ka command'),
    callout('success', 'Actual result (2026-12-06, is machine par chalaya)', 'Phase 0 ke waqt: `27 passed, 1 xfailed` (`test_phase0_graph.py`). Phase 1B ke baad (xfail ab normal test, fixtures realistic Python): `28 passed`. Purani test files (alag-alag chalayi): 62 + 50 + 26 + 14 + 35 + 16 + 31 passed; `test_phase4.py` ke 4 integration tests live Gemini API call par atak jaate hain (network/API key chahiye) isliye chalaye nahi gaye — details Roadmap page par.'),
    table(['Test', 'Kya verify karta hai', 'Kaunsa bug pakdega'],
      ['`test_fixture_matches_hand_computed_expectation`', 'Fixture ke edges haath se compute kiye gaye (3 resolved, 3 unresolved)', 'Builder/fixture silently badal jaye'],
      ['`test_loader_builds_nonempty_graph_from_real_writer_output` (×2 classes)', 'node_count aur edge_count > 0 aur expected ke barabar', 'Original P0 bug (0 nodes/0 edges)'],
      ['`test_loader_relationships_match_the_input`', 'Exact callers/callees/neighbors', 'Galat direction, galat dedupe'],
      ['`test_edge_count_equals_independently_computed_unique_pairs` (3 seeds)', 'Expected count input se nikalta hai, hardcode nahi', '"Non-zero hardcode karke pass" wali cheating'],
      ['`test_unresolved_edge_with_stray_callee_is_not_an_edge`', '`is_resolved=False` par edge nahi banti', 'Jhootha relationship'],
      ['`test_loader_without_networkx_matches_networkx`', 'Fallback aur NetworkX path same answer dete hain', 'Do code paths ka drift'],
      ['`test_real_ingested_repo_graph_is_nonempty_and_matches_file`', 'Real itsdangerous graph: edges = file ke unique resolved pairs (skip if data absent)', 'Synthetic-only testing ka blind spot'],
      ['`test_graph_lookup_module_is_not_shadowed_by_function`', '`agent.tools.graph_lookup` module hai', 'Naming collision'],
      ['`test_agent_tools_work_on_list_shaped_nodes`', 'Hub/lookup helpers list `nodes` par chalte hain', 'AttributeError crash'],
      ['malformed-input parametrized test', 'None / [] / garbage → empty graph, crash nahi', 'Robustness'],
    ),
    callout('success', 'Known defect — Phase 1B mein fix ho gaya', '(Phase 0 ke waqt) `test_known_defect_module_level_function_resolves_across_files` ek **strict xfail** thi; ab wahi assertion `test_module_level_function_resolves_across_files` naam se normal pass hota hai. Original wajah: Wajah: `build_call_graph` har function ko `name_index` mein `name` aur `qualified_name` dono se add karta hai; module-level function mein dono string same hoti hain, toh entry **do baar** aati hai aur `len(global_matches) == 1` kabhi true nahi hota — isliye doosri file ke module-level function ko call resolve hi nahi hota. Isi liye fixture mein class methods use kiye gaye. Fix ke baad xfail marker hata diya gaya.'),
    h3('Remaining limitations'),
    ul(
      '`CodeKnowledgeGraph` import/inheritance graphs load karne ka code hai, par `import_graph.json` / `inheritance_graph.json` **koi likhta hi nahi** — wo edges abhi kabhi nahi bante.',
      'Graph ki quality (kitne edges resolved) Phase 1A measure karta hai: ~25%. Phase 0 sirf ye ensure karta hai ki jo edges file mein hain wo graph mein aayein.',
      'RAG answers par is fix ka asar maapa nahi gaya (retrieval evaluation run nahi hua — models/LLM chahiye).',
      'Agent end-to-end (LangGraph traversal) is session mein chalaya nahi gaya; sirf uske graph helpers test hue.',
    ),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'Mera RAG pipeline ek call graph par depend karta tha, par graph loader aur parser ke JSON format mein mismatch tha, toh graph silently khaali (0 nodes, 0 edges) load ho raha tha. Maine sabhi readers ke liye ek shared normaliser banaya, agent tools ko fix kiya, aur real writer-se-bane fixtures par regression tests likhe.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'CodeAutopsy repo ko parse karke `call_graph.json` banata hai. RAG retrieval ke baad graph expansion se callers/callees ko context mein jodta hai, aur ek LangGraph agent bhi us graph par traverse karta hai. Audit mein maine empirically dekha ki loaders 0 nodes load kar rahe the: writer `caller_qualified/callee_resolved/is_resolved` likhta tha, reader `caller/callee/functions` dhoondh raha tha. Saath mein agent tools `nodes` ko dict samajh rahe the jabki wo list hai. Crash nahi hua — sirf silently khaali — isliye ye tab tak pakda nahi gaya. Maine `normalize_call_graph` naam ka ek reader-side contract banaya jo real format, purana format aur malformed input teeno handle karta hai; unresolved edges ko graph mein daalne ke bajaye count kiya; naming collision hataya; aur tests real `build_call_graph` output se fixture banate hain. Is process mein ek writer defect bhi mila (module-level functions cross-file resolve nahi hote) jise maine strict-xfail test se document kiya.'),
    h3('Deep technical explanation'),
    p('Root cause ek **contract drift** tha: producer (`parsing.CallGraph` dataclass → `dataclasses.asdict` → JSON) aur teen consumers ke beech koi shared schema nahi tha, aur consumers `dict.get(key, default)` use karte the, jo missing key ko error ki jagah khaali result bana deta hai. Fix ka design: consumers ke liye ek adapter (`NormalizedCallGraph`) jo (1) real edges se **sirf `is_resolved` wali** edges leta hai, (2) dedupe karta hai kyunki `CodeKnowledgeGraph` `MultiDiGraph` hai jo parallel edges rakhta hai, (3) har edge ke endpoints ko nodes mein register karta hai taaki edges kabhi missing node ko refer na karein, (4) edges khaali hon toh `adjacency` se fallback leta hai. Testing strategy: fixture ko producer se generate karke round-trip karna, expected counts ko input se independently compute karna (random seeds), aur real ingested data par ek skip-able integration test. Trade-off: reader-side adaptation chuni kyunki writer ka output diagram/story/API bhi use karte hain; limitation: graph ab sahi hai par sirf ~25% calls resolved hain, jo measurement phase (1A) ne quantify kiya.'),
    h3('Likely interview questions'),
    qa(
      { level: 'basic', q: 'Call graph kya hota hai aur ye execution graph se kaise alag hai?', a: 'Call graph = function-level directed graph jahan A→B ka matlab A ke code mein B ka call hai. Hum ise static analysis (AST) se banate hain, code chalaye bina. Execution graph runtime par actually hui calls hoti hain. Static graph dynamic dispatch, reflection, dependency injection, runtime-imported code miss kar sakta hai, aur wo branches bhi dikhata hai jo kabhi chalti hi nahi.' },
      { level: 'basic', q: 'Adjacency list kya hai, aur tumne reverse_adjacency kyun rakhi?', a: 'Har node ke saath uske neighbours ki list. Forward adjacency se "ye kya call karta hai" O(1) mein; reverse se "isko kaun call karta hai" O(1) mein, warna poora graph scan karna padta. Reverse impact analysis aur hub detection (in-degree) ke liye zaroori hai.' },
      { level: 'basic', q: 'Tumne NetworkX kyun use kiya? Har baar ChromaDB se kyun nahi nikala?', a: 'Neighbour lookup ek graph/adjacency problem hai, similarity problem nahi. ChromaDB embeddings ke nearest-neighbour search ke liye bana hai; har hop ke liye ek round-trip chahiye hota. Call graph chhota hai (hazaron nodes), isliye ek baar RAM mein load karke BFS karna sasta aur simple hai, aur NetworkX mein BFS/shortest-path/PageRank ready hain. Caveat: speedup ka number (5ms vs 200ms) maine measure nahi kiya; trade-off ye hai ki graph memory mein rehta hai aur repo re-parse hone par reload karna padta hai.' },
      { level: 'intermediate', q: 'Ye bug itna der tak kyun pakda nahi gaya?', a: 'Kyunki failure silent tha: `edge.get("caller", "")` missing key par khaali string deta hai, loop `continue` kar deta hai, aur code "0 edges loaded" ko normal maan leta hai. Koi exception nahi, koi assertion nahi, aur koi test writer aur reader ko saath nahi chalata tha. Fix ke saath maine round-trip test aur non-zero assertions daale.' },
      { level: 'intermediate', q: 'Unresolved edges ko graph mein kyun nahi daala?', a: 'Unresolved ka matlab target function pata nahi. Placeholder node banata toh centrality, hub detection aur BFS neighbours galat hote (placeholder "?" sabse bada hub ban jaata). Isliye unhe graph se bahar rakha, par count kiya (`unresolved_edge_count`) taaki missing information chhupe nahi aur Phase 1A usse measure kar sake.' },
      { level: 'intermediate', q: 'MultiDiGraph aur DiGraph mein kya fark hai, aur dedupe kyun zaroori tha?', a: 'DiGraph mein do nodes ke beech ek hi directed edge ho sakti hai (dobara add karne par attributes update hote hain). MultiDiGraph parallel edges rakhta hai. `CodeKnowledgeGraph` MultiDiGraph use karta hai (alag relation types ke liye), isliye ek hi call do baar add hone par edge_count phool jaata. Normaliser `(caller, callee)` par dedupe karta hai.' },
      { level: 'intermediate', q: 'Naming collision kya tha aur Python mein ye kaise hota hai?', a: '`agent/tools/__init__.py` mein `from .graph_lookup import graph_lookup`. Submodule import hone par package par attribute `graph_lookup` = module set hota hai, phir wahi naam function par rebind ho jaata hai. Nateeja: `agent.tools.graph_lookup.get_hub_nodes` AttributeError. Fix: function ko alag naam (`lookup_relationships`) se export kiya aur module ke andar alias rakha taaki `from agent.tools.graph_lookup import graph_lookup` chalta rahe.' },
      { level: 'intermediate', q: 'Tests ne cheating se pass na ho, ye kaise ensure kiya?', a: 'Teen cheezein: (1) fixture real `build_call_graph` se bana, haath se likha JSON nahi; (2) expected counts input se independently compute hote hain (random seeds par unique pairs ki ginti) — hardcoded constant nahi; (3) real ingested repo par integration test, jo file ke resolved edges ko khud gin kar compare karta hai. Saath mein negative tests: unresolved edge graph mein nahi aani chahiye.' },
      { level: 'follow-up', q: 'Agar repo 1 million functions ka ho toh ye design kahan toot-ta hai?', a: 'Poora graph RAM mein, aur normaliser har baar poora edges list traverse karta hai. NetworkX Python objects ke saath memory-heavy hai. Options: normalised graph ko ek baar cache/persist karna, CSR-style arrays ya graph DB, aur incremental update. Par ye tab karna chahiye jab measure karke dikhe ki problem real hai — abhi repos chhote hain.' },
      { level: 'follow-up', q: 'Graph ab sahi load hota hai — toh kya RAG answers behtar hue?', a: 'Maine ye measure nahi kiya, aur claim nahi karunga. Phase 0 sirf ye ensure karta hai ki jo information file mein hai wo reader tak pahunche. Retrieval quality ka asar evaluation harness (Phase 1A mein sudhara gaya, par chalaya nahi gaya kyunki models/LLM chahiye) se hi dikhega, aur graph khud sirf ~25% resolved calls ka hai.' },
      { level: 'follow-up', q: 'Writer ko kyun nahi badla? Aakhir schema usi ka hai.', a: 'Writer ka format diagram, story context aur API bhi padhte hain, aur wo format already disk par saved hai. Reader adapt karna low-risk tha. Doosra, writer ka asli problem format nahi, resolution quality hai (module-level duplicate-entry bug etc.) — wo alag, measure-first phase (1A → 1B) mein aata hai.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ "Call graph accurate hai" — sirf ~25% calls resolved hain (itsdangerous 26.6%, is repo 24.5%).',
      '❌ "Graph execution flow dikhata hai" — ye static, name-based call graph hai.',
      '❌ "RAG quality improve ho gayi / 5ms vs 200ms" — maapa nahi gaya.',
      '❌ "Agent poora end-to-end tested hai" — sirf graph helpers tested hain.',
      '❌ "Import/inheritance graphs kaam karte hain" — loader hai, writer nahi.',
      '✅ Sach: ek silent, verified, reproduce kiya gaya bug dhoondha, root cause samjha, fix kiya, aur regression tests (real-writer fixtures) daale.',
    ),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Self-assessment', 'quiz'),
    quiz(
      { q: 'Bina code dekhe: `call_graph.json` mein `nodes` ka type kya hai aur kyun galat assumption crash karta tha?', a: '`nodes` list of strings hai. `nodes.get(...)` / `nodes.keys()` sirf dict par chalte hain, isliye list par AttributeError.' },
      { q: 'Ek unresolved edge graph mein add kyun nahi hoti?', a: 'Uska target function pata nahi, toh koi node nahi hai. Placeholder node centrality/BFS bigaad deta. Isko `unresolved_edge_count` mein count kiya jaata hai.' },
      { q: 'Same call 3 baar likhi ho (3 edges, same caller/callee) toh `edge_count` kitna hoga aur kyun?', a: '1. Normaliser `(caller, callee)` par dedupe karta hai.' },
      { q: '`from agent.tools.graph_lookup import graph_lookup` ab bhi kaam kyun karta hai jabki package `lookup_relationships` export karta hai?', a: 'Kyunki module ke andar `graph_lookup = lookup_relationships` alias hai, aur `from a.b.c import x` `sys.modules["a.b.c"]` se module leta hai, package attribute se nahi.' },
      { q: 'Phase 0 ke tests real writer se fixture kyun banate hain?', a: 'Taaki producer/consumer contract tootne par test fail ho; haath se likha JSON dono taraf galat ho kar bhi pass ho sakta hai.' },
      { q: 'Strict xfail ka faayda kya hai?', a: 'Known defect documented rehta hai, aur fix aane par test XPASS hota hai — strict mode marker hatane ko force karta hai, isliye stale xfail nahi bachta.' },
    ),
  ],
};

