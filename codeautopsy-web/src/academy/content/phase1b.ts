import type { Page } from '../types';
import { callout, code, h2, h3, ol, p, qa, quiz, table, ul } from '../h';

export const phase1b: Page = {
  slug: 'phase-1b',
  nav: 'Phase 1B · Symbol resolution',
  title: 'Phase 1B — Symbol Resolution and Entry-Point Detection',
  status: 'implemented',
  summary: 'Cross-file calls ko sahi function se jodna (imports, classes, self/super), file-qualified symbol IDs, aur entry points ko evidence se pehchanna.',
  requires: ['phase-1a'],
  syncedWith: '2026-12-06',
  blocks: [
    callout('info', 'Phase 2 ke baad update', '`ModuleIndex` mein ek bug mila aur fix hua: package ke andar ki `requests.py` file `import requests` ko kabza leti thi. Ab package (`__init__.py` wala folder) ke andar ka path import root nahi maana jaata. Benchmark dobara chala: itsdangerous bilkul same, CodeAutopsy 1361 → 1364 resolved (32.0%), ambiguous 10 → 7. Neeche ki tables Phase 1B ke waqt ki hain.'),
    callout('info', 'Phase 3 ke baad update', 'Teen baatein. (1) Khaali `__init__.py` download nahi hoti, isliye upar wala fix unke liye kaam nahi karta tha; ab package folders Git tree se aate hain. (2) JS/TS/Go server detection ab strings aur comments ko ignore karta hai: Academy ke lesson text mein likha `createServer(` server maan liya gaya tha. (3) `unique_repo_wide_name` rule do alag languages ke same naam bhi jod deta hai. RepoBlueprint aise links reject karta hai, par `call_graph.json` mein wo abhi bhi hain (known follow-up).'),
    // ───────────────────────────── A ─────────────────────────────
    h2('A. What problem were we solving?', 'intro'),
    p('Phase 1A ne dikhaya ki call graph ka sirf ~25% resolve hota hai. Phase 1B ka kaam hai **sahi** resolution — sirf zyaada nahi. Teen cheezein toot rahi thi:'),
    ol(
      '**Cross-file calls.** `create_order()` ke andar `process_payment()` call hai, aur `process_payment` doosri file mein defined hai. Purana builder iss ko link nahi karta tha.',
      '**Naam se guess.** Jahan link karta bhi tha, wo sirf *naam* dekh kar: `obj.save()` ko "repo ka koi bhi `save`" bana deta. Ye galat links ka bada source tha.',
      '**Entry points.** Finder file ke *naam* aur function bodies dekhta tha. `app = FastAPI()` jaisi module-level line use dikhti hi nahi thi, aur `parsing/base_parser.py` jaisi library files "high confidence entry point" ban jaati thi.',
    ),
    h3('Ek chhota example'),
    code('python', `# services/payment.py
def process_payment():
    ...

# orders.py
from services.payment import process_payment

def create_order():
    process_payment()          # kaunsa process_payment? services/payment.py wala.`, 'illustrative example (real fixture neeche section E mein hai)'),
    p('Purana builder yahan **fail** hota tha, aur iska root cause ek concrete bug tha (Phase 0 mein strict-xfail test se document kiya gaya tha):'),
    code('python', `# parsing/legacy_call_graph.py (purana builder, ab sirf baseline ke liye rakha hai)
name_index[fn.name].append((fn.qualified_name, pf.file_path))
name_index[fn.qualified_name].append((fn.qualified_name, pf.file_path))
...
global_matches = name_index.get(callee_name, [])
if len(global_matches) == 1:       # "sirf ek definition hai" — par...`, 'purana (galat) code'),
    p('Module-level function mein `name` aur `qualified_name` same string hoti hain, toh **ek hi function do baar** list mein aata tha, aur `len(...) == 1` kabhi true nahi hota tha. Phase 1A ki measurement ne is bug ka signature dikhaya tha: itsdangerous mein 30 aur is repo mein 174 calls `unique_definition_not_linked`. Phase 1B ke baad ye number **0** hai.'),
    callout('success', 'Phase 0 ka strict-xfail ab normal test hai', '`test_module_level_function_resolves_across_files` ka assertion bilkul same hai (kuch weaken nahi kiya); sirf `xfail` marker hata. Jab tak bug tha, test XFAIL tha; fix ke baad pass hota hai.'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Important concepts from scratch', 'concepts'),
    h3('AST aur Tree-sitter'),
    p('**AST (Abstract Syntax Tree)** code ka tree-form hai. `a.b(c)` ek `call` node hai jiske andar `function` = `a.b` (ek `attribute` node) aur `arguments` = `(c)`. Tree-sitter ek parser hai jo har language ke liye ye tree banata hai, aur syntax error aane par bhi partial tree deta hai. Hum regex se call dhoondhne ke bajaye tree walk karte hain, kyunki regex nested cheezein (`f()()`, multiline calls) galat padhta hai.'),
    h3('Function symbol aur qualified name'),
    p('**Symbol** = code mein defined koi naam (function, method, class). **Qualified name** = uska poora naam scope ke saath: `PaymentService.charge`. Problem: do alag files mein `process_payment` ho sakta hai, toh qualified name akela unique nahi. Isliye humne **file-qualified symbol ID** banayi: `app/services/payment.py::PaymentService.charge`.'),
    h3('Symbol table'),
    p('**Symbol table** ek lookup table hai: "is file mein ye naam kis cheez ko refer karta hai?" Humare `SymbolIndex` mein: har file ke module-level functions, har class ke methods, nested functions, aur classes. Resolution = is table mein naam dhoondhna.'),
    h3('Name resolution'),
    p('Jab code `foo()` likhta hai, toh Python ek **order** mein dhoondhta hai: pehle local/closure, phir module, phir imports, phir builtins. Hum wahi order follow karte hain (parameters → nested functions → same-module defs → imports → star-imports → builtins). **Jis rule se naam mila, wahi evidence hai.**'),
    h3('Import aliases aur cross-file dependencies'),
    code('python', `from services.payment import process_payment as pay   # local naam "pay" → member "process_payment" of module services.payment
import services.payment as sp                           # "sp" → pura module
from .payment import process_payment                    # relative: isi package ke andar
from .services import process_payment                   # __init__.py ne re-export kiya ho toh wahan tak follow karna padta hai`, 'import ke 4 common roop'),
    p('Alias ka matlab: code mein dikhne wala naam (`pay`) aur asli definition (`process_payment`) alag hain. `ParsedImport.aliases` mein ye mapping already thi — humne **dusra import parser nahi banaya**, wahi data reuse kiya.'),
    h3('Static analysis vs dynamic dispatch'),
    p('**Static analysis** code ko chalaye bina padhta hai. **Dynamic dispatch** = run-time par decide hona ki kaunsa method chalega: `obj.save()` mein `obj` ki class runtime par pata chalti hai (list ho sakti hai, file ho sakti hai, ya aapki class). Static analyzer ko type pata hi nahi, toh `obj.save()` ko "repo ka `save`" bol dena **guess** hai.'),
    h3('Ambiguous reference'),
    p('Agar `process_payment()` call hai, koi import nahi, aur repo mein do `process_payment` hain, toh sahi jawab "pata nahi — do candidates hain" hai. Hum **dono candidates list karte hain, koi chunte nahi** (`status = ambiguous`).'),
    h3('Entry point'),
    p('Wo jagah jahan se program **chalna shuru** hota hai: `if __name__ == "__main__":`, `app = FastAPI()`, `console_scripts`, Java `main`. File ka naam `main.py` hona evidence nahi hai.'),
    h3('Precision vs recall'),
    table(['', 'Matlab', 'Example'],
      ['**Precision**', 'Jitne edges humne diye, unme se kitne sahi?', '10 edges diye, 9 sahi → 0.9'],
      ['**Recall**', 'Jitne sahi edges the, unme se kitne humne pakde?', '20 sahi edges the, 9 pakde → 0.45'],
    ),
    p('"Resolution rate" in dono mein se kuch nahi batata: galat edges se bhi rate badh jaata hai. Isliye Phase 1B mein labelled fixture par precision aur recall dono maape gaye.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Architecture and workflow', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Phase 1B ka pipeline (Source se Call Graph tak). Neeche har stage ka matlab.',
      nodes: [
        { title: 'Source code' }, { title: 'Tree-sitter', sub: 'AST' },
        { title: 'Symbol extraction', sub: 'functions, classes, call sites, bindings', tone: 'info' },
        { title: 'Symbol index', sub: 'parsing/symbols.py', tone: 'info' },
        { title: 'Import resolution', sub: 'ModuleIndex + FileBindings', tone: 'info' },
        { title: 'Call resolution', sub: 'Resolver.resolve', tone: 'info' },
        { title: 'Call graph', sub: 'schema_version 2', tone: 'good' },
      ],
    } },
    ol(
      '**Tree-sitter → AST.** `PythonParser.parse_file` file ko tree mein badalta hai.',
      '**Symbol extraction.** Parser har function ke saath `scope` (kis class/function ke andar), `call_sites` (har call: chain, receiver, **asli line**), aur `bindings` (`x = Store()`) nikalta hai. Module-level calls (`app = FastAPI()`) aur AST-verified `__main__` block bhi.',
      '**Symbol index.** `SymbolIndex` har definition ko `file::scope.name` ID deta hai aur lookup tables banata hai (module functions, class methods, nested, classes).',
      '**Import resolution.** `ModuleIndex` dotted module name (`shop.services.payment`) ko repo file se jodta hai (src-layout ke liye suffix match, relative imports exact). `FileBindings` har file ke imports se batata hai ki kaunsa local naam kis module/member ko refer karta hai.',
      '**Call resolution.** `Resolver.resolve` har call site par rules chalata hai, aur har result ke saath **evidence** aur **basis** (`established` / `inferred`) likhta hai.',
      '**Call graph.** `build_call_graph` edges, `symbols`, aur purane consumers ke liye qualified-name `adjacency` likhta hai. `schema_version: 2`.',
    ),
    callout('info', 'Stage 3 kyun "symbol index" alag hai?', 'Resolution ko "kaunsa function kahan hai" repo-wide pata hona chahiye — ye ek baar banta hai (`Resolver.__init__`), phir har call par O(1) lookup hota hai. Purana builder har baar naam se list scan karta tha aur ID collision se bugs aate the.'),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Actual code walkthrough', 'code'),
    h3('1. parsing/symbols.py — stable symbol ID'),
    code('python', `def make_symbol_id(file_path: str, scope: str, name: str) -> str:
    return f"{file_path}::{scope + '.' if scope else ''}{name}"`, 'parsing/symbols.py'),
    ul(
      '**Kya karta hai:** ID banata hai — pure function: same input, same output (koi UUID/counter nahi), isliye same commit dobara index karo toh same IDs.',
      '**Kyun:** do files mein same naam ab merge nahi hote. Purane `qualified_name` mein ye collision tha.',
      '**Overloads:** `typing.overload` stubs ek hi scope mein same naam rakhte hain. Canonical (last non-overload definition) ko plain ID milti hai, baaki ko `#L<line>`. Resolution sirf canonical ko target karta hai (itsdangerous ke `TimestampSigner.unsign` ke teen definitions par test hai).',
      '**Compatibility:** `qualified_name` har record par raha (RAG, chunks, golden refs use karte hain); wo file-unique nahi hai.',
    ),
    h3('2. python_parser.py — call sites with receiver and real line'),
    code('python', `elif fn.type == "attribute":
    kind = "attribute"
    attr = fn.child_by_field_name("attribute")
    obj = fn.child_by_field_name("object")
    name = self.get_node_text(attr, source_bytes)
    parts = self._name_chain(obj, source_bytes)      # ["self", "store"]
    if parts is not None:
        receiver = ".".join(parts)                   # "self.store"
        chain = f"{receiver}.{name}"                 # "self.store.save"`, 'PythonParser._call_site_from (shortened)'),
    ul(
      '**Pehle:** query sirf `(call function: (attribute attribute: (identifier)))` ka last identifier leti thi: `self.store.save()` → `save`. Receiver gaya, line bhi gayi (`call_line` = caller ki start line).',
      '**Ab:** `ParsedCallSite(name, chain, receiver, kind, line, column, context)`. `line` = call expression ki **asli** line; `context` = us line ka text.',
      '**Nested functions:** `_extract_call_sites` nested `def` ke andar nahi jaata — un calls ka maalik nested function hai. Legacy `calls` list (bare names, nested included) compatibility ke liye as-is hai.',
      '`has_call_sites` flag: khaali list ka matlab "koi call nahi" hai ya "parser ne extract hi nahi kiya" — ye alag karne ke liye. (Ye bug test ne pakda tha: bina flag ke outer function ko nested ke calls mil jaate the.)',
    ),
    h3('3. symbol_resolver.py — the rules'),
    code('python', `def _resolve_bare(self, pf, fn, name):
    if name in {p.name for p in fn.parameters}:
        return _no("dynamic_call", "parameter_call")       # 1. parameter
    ... nested functions ...                                # 2. closure -> "nested_function"
    if name in self.index.module_funcs.get(pf.file_path, {}):
        return _ok(..., "same_module")                      # 3. same file
    b = fb.members.get(name)
    if b is not None:
        return self._from_member(b, name)                   # 4. imports (follows __init__ re-exports)
    ...star import... builtin...
    return self._repo_wide(name)                            # 7. last resort, labelled "inferred"`, 'Resolver._resolve_bare (shortened)'),
    ul(
      '**Input:** `ParsedFile`, `ParsedFunction` (caller), `ParsedCallSite`. **Output:** `Resolution(status, target, reason, basis, evidence, candidates)`.',
      '`self.method()` → enclosing class (aur uske resolvable bases, left-to-right) mein dhoondhta hai. `super().m()` → bases mein. `ClassName.m()` → us class mein. `module.f()` → import follow karke us module mein.',
      '**`self.store.save()`** chain hai (do level): receiver ka type chahiye. Iska jawab inference tier deta hai (neeche).',
      '`Foo()` (class call) → `Foo.__init__` (inherited bhi), warna class symbol khud.',
    ),
    h3('4. Inference tier — labelled "inferred"'),
    code('python', `def _local_variable_type(self, pf, fn, var):
    binds = [b for b in fn.bindings if b["target"] == var]
    if not binds or any(not b["ctor"] for b in binds):
        return None                      # kisi bhi binding ka constructor nahi → type unknown
    ctors = {b["ctor"] for b in binds}
    return self.resolve_class_ref(pf.file_path, ctors.pop()) if len(ctors) == 1 else None`, 'Resolver._local_variable_type'),
    p('Agar function ke andar `x = Store()` **aur kuch aur nahi**, toh `x` ki class `Store` hai (evidence: `local_constructor`). Teen sources hain: parameter annotation (`store: Store`), local variable ka single constructor, aur `self.attr = Store()` (class ke saare methods mein same constructor). **Do alag classes ya reassignment ya loop variable → type unknown** (traps ke tests hain). Ye edges `basis = "inferred"` hain, `established` nahi.'),
    h3('5. call_graph_builder.py — output'),
    ul(
      'Har edge: `status` (resolved/ambiguous/unresolved), `reason`, `basis`, `evidence`, `candidates` (ambiguous), `callee_chain`, `receiver`, `call_line` (asli), `sites` (kitni baar), `context`.',
      '`CallGraph.symbols` + `symbol_adjacency` (collision-free) **aur** purane `nodes/adjacency/reverse_adjacency` (qualified-name space; same naam do files mein = ek node — documented lossy compatibility view).',
      '**Kaun use karta hai:** `graph/call_graph_schema.normalize_call_graph(data, identity="qualified"|"symbol")`. Default qualified hai, isliye Phase 0 ke consumers (RAG graph, agent tools, chunking, diagram, story) bina badle chalte hain. Later phases `identity="symbol"` par switch karenge.',
    ),
    h3('6. Schema versioning'),
    ul(
      '`PARSER_SCHEMA_VERSION = 2`. `parse_manifest.json` mein `schema_version` likha jaata hai.',
      '`parse_repository` cached manifest tabhi reuse karta hai jab version match kare; warna **re-parse** (test: `test_cached_parse_from_older_schema_is_not_silently_reused`).',
      '`normalize_call_graph` unknown future version par `UnsupportedSchemaVersion` raise karta hai; chunk loader bhi.',
    ),
    h3('7. entry_point_finder.py — evidence, not file names'),
    code('json', `{"file_path": "cli/tool.py", "confidence": "high", "entry_type": "cli", "mechanism": "argparse",
 "entry_functions": ["main"], "symbol": "cli/tool.py::main",
 "evidence": [{"kind": "main_guard", "line": 8, "detail": "if __name__ == \\"__main__\\":", "weight": 3},
              {"kind": "cli_parser", "line": 4, "detail": "argparse.ArgumentParser(...) in main", "weight": 2}],
 "explanation": "high confidence: main_guard (line 8: ...); cli_parser (line 4: ...)"}`, 'ek real fixture ka output (tests/test_phase1b_entrypoints.py)'),
    table(['Evidence', 'Weight', 'Kab'],
      ['`main_guard`', '3', 'AST-verified `if __name__ == "__main__":` (docstring mein likha toh nahi)'],
      ['`framework_app`', '3', 'module-level `app = FastAPI()/Flask()/...` **aur** same file mein framework import'],
      ['`console_script`', '3', '`pyproject.toml` / `setup.cfg` / `setup.py` mein declared'],
      ['`python_m_main`, `django_manage`, `main_function`, `server_listen`, `ui_mount`', '3', '`__main__.py`, `execute_from_command_line`, Java/Go/Rust/C `main`, `.listen(`, `createRoot(...).render`'],
      ['`route_decorator`, `cli_parser`', '2', 'sirf routes (router/blueprint file) ya argparse/click/typer'],
    ),
    p('**Rule:** evidence nahi toh candidate nahi. File naam, "koi import nahi karta" — dono evidence nahi. High = kam se kam ek weight-3 evidence. Test/example/docs directories low par cap hoti hain.'),
    callout('warn', 'Self-test downgrade', 'Agar sirf `main_guard` hi strong evidence hai **aur** doosri files us module ko import karti hain, toh confidence `medium` hoti hai (library module ka demo/self-test block hone ki sambhavna). Import graph yahan sirf *context* hai, evidence nahi. Is repo mein 15 aise modules mile.'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Practical examples', 'examples'),
    callout('info', 'Real vs illustrative', 'Neeche ke teeno examples **real fixtures** se hain (`tests/test_phase1b_resolution.py` ka `SHOP` repo, real Tree-sitter parse + `parse_repository`). Section A ka `process_payment` example illustrative tha.'),
    h3('Example 1 — Cross-file function resolution (real fixture)'),
    code('python', `# shop/orders.py
from shop.services.payment import process_payment
import shop.utils.helpers as helpers

def create_order():
    process_payment()          # (1)
    helpers.process_payment()  # (2) same bare naam, doosra module`, 'fixture'),
    table(['Call', 'Resolved to', 'Rule'],
      ['`process_payment()`', '`shop/services/payment.py::process_payment`', '`import_member` (established)'],
      ['`helpers.process_payment()`', '`shop/utils/helpers.py::process_payment`', 'alias `helpers` → module; `module_attribute` (established)'],
    ),
    p('Dono functions ka naam same hai, par IDs alag hain aur dono calls apne-apne import se jude. Purana builder dono ko ek hi (galat) function par merge kar sakta tha. Isi repo mein `jobs.py` ka `process_payment()` **bina import** ke hai — wahan result `ambiguous` hai (do candidates listed, koi chuna nahi).'),
    h3('Example 2 — Class method resolution (real fixture)'),
    code('python', `class PaymentService:
    def __init__(self):
        self.store = Store()
    def charge(self):
        self.validate()        # (1)
        self.store.save()      # (2)
class RetryPayment(PaymentService):
    def charge(self):
        super().charge()       # (3)
        self.validate()        # (4)`, 'fixture'),
    table(['Call', 'Result', 'Basis / rule'],
      ['`self.validate()`', '`PaymentService.validate`', 'established — `self_method`'],
      ['`self.store.save()`', '`Store.save`', '**inferred** — `instance_attribute` (self.store = Store() sirf ek jagah)'],
      ['`super().charge()`', '`PaymentService.charge`', 'established — `super_method`'],
      ['`self.validate()` (RetryPayment)', '`PaymentService.validate`', 'established — `self_method+inherited` (base class mein mila)'],
    ),
    p('`A.run → self.go()` aur `B.run → self.go()` (alag classes, same method naam) apni-apni class ke `go` par jaate hain — cross-link nahi.'),
    h3('Example 3 — Entry-point identification (real fixture)'),
    table(['File', 'Result', 'Wajah'],
      ['`app/main.py` (FastAPI)', 'high, web_app', '`framework_app` + `route_decorator`'],
      ['`pkg/cli.py`', 'high, cli', '`pyproject.toml` ka `[project.scripts] mycli = "pkg.cli:run"`'],
      ['`app/routes.py` (sirf `@router.get`)', '**medium**', 'route handlers hain par app start nahi karta'],
      ['`main.py` (sirf `def helper`)', 'reported nahi', 'file naam evidence nahi'],
      ['`fake_app.py` (local class `FastAPI`)', 'reported nahi', 'framework import hi nahi'],
      ['`pkg/base_parser.py` (docstring mein "__main__")', 'reported nahi', 'AST guard nahi; purana substring test yahan fire karta tha'],
      ['`tests/test_x.py` (main guard)', 'low (capped)', 'test location'],
    ),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Engineering trade-offs', 'tradeoffs'),
    callout('info', 'Recorded vs retrospective', 'Neeche ke decisions Phase 1B mein liye gaye (project-records/DECISIONS.md D-009…D-013). Purane builder ki design-reasoning kahin likhi nahi mili — wo *unknown* hai.'),
    h3('Bare function-name resolution kyun kaafi nahi?'),
    p('Kyunki naam repo mein unique ho sakta hai par us call ka matlab nahi: `def run(callback): callback()` mein `callback` ek parameter hai; agar repo mein koi `callback()` function bhi hai toh naam-matching usse jod deta. Test: `test_parameter_called_like_a_function_is_not_linked`. Isliye pehle scope/import/parameter rules, aur naam-matching sirf **last resort** hai, **inferred** label ke saath, aur sirf module-level functions/classes ke liye.'),
    h3('File-qualified symbols kyun zaroori?'),
    p('Identity ka matlab hai "ye wahi cheez hai". `qualified_name` do files mein same ho sakta hai, isliye usse graph node banane se alag functions merge ho jaate. Trade-off: purane consumers qualified naam par chalte hain, toh abhi dono views likhte hain (collision-free `symbols` aur lossy compatibility view).'),
    h3('Dynamic dispatch ki limits'),
    ul(
      '`obj.save()`: `obj` ka type static se pata nahi. Hum sirf tab infer karte hain jab **ek akela, saaf evidence** ho.',
      '`self.m()` hum statically visible definition par resolve karte hain; runtime par subclass override kar sakti hai.',
      'Reassignment tracking, `getattr`, decorators/monkeypatching, pytest fixtures (`signer_factory(...)` ek parameter hai) — modelled nahi.',
    ),
    h3('Unresolved ko fabricate kyun nahi karte?'),
    p('Galat edge **zyaada nuksaan** karta hai: RAG ko galat caller/callee context milta hai, diagram mein jhoota dependency dikhti hai, aur "resolution rate" sundar dikhta hai. Unresolved edge ek **sach** hai ("pata nahi, kyunki..."), aur reason batata hai ki aage kya improve karna hai.'),
    h3('Precision recall jitna hi zaroori kyun?'),
    p('Legacy builder ne labelled fixture par 17 edges diye jinme sirf 11 sahi the (precision 0.65, recall 0.42). Percentage dekh kar ye nahi pata chalta. Hamare liye jab dono ek saath badhe tabhi improvement hai.'),
    callout('warn', 'Inferred tier ka risk', 'Inference galat bhi ho sakti hai (jaise variable ka type conditionally badal jaaye). Isliye (1) `basis="inferred"` har edge par, (2) metrics `resolved_by_basis` alag dikhate hain, (3) conflicting evidence par inference band. Phase 1B mein inferred edges ka random sample (28) haath se check kiya — sab sahi mile, par ye chhota sample hai, guarantee nahi.'),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Tests and results', 'testing'),
    callout('success', 'Actual test results (2026-12-06)', 'Phase 1B ke 71 naye tests (48 + 23) pass; Phase 0 (28) aur 1A (50) pass. Safe full suite (test_phase3 aur live-Gemini tests ke bina): `352 passed, 9 deselected` + 5 deselected "Integration"-named parser tests alag chalaye: `5 passed`. Poori table Roadmap page par. Sab numbers is machine par chalaye gaye commands se.'),
    h3('Labelled synthetic repository (ground truth haath se likha)'),
    table(['Resolver', 'Edges mile', 'Precision', 'Recall'],
      ['Legacy (Phase 0/1A builder)', '17', '0.647', '0.423'],
      ['Phase 1B, sirf established', '22', '1.000', '0.846'],
      ['Phase 1B, established + inferred', '26', '**1.000**', '**1.000**'],
    ),
    p('Fixture: 27 expected symbol-level edges (qualified-name projection mein 26), 10 files, jisme traps hain: same naam do modules mein, parameter-callback, conflicting constructors, reassigned variable, loop variable, unannotated parameter, ambiguous bare name, class without `__init__`, overloads, nested function. Test sirf "kuch mila" nahi dekhta — **har fabricated edge fail karta hai**.'),
    h3('Real repositories — Phase 1A baseline vs Phase 1B (same snapshot)'),
    table(['', 'itsdangerous 1A', 'itsdangerous 1B', 'CodeAutopsy 1A', 'CodeAutopsy 1B'],
      ['calls considered', '259', '262', '4040', '4263'],
      ['resolved', '69', '110', '988', '1361'],
      ['resolution rate', '26.6%', '**42.0%**', '24.5%', '**31.9%**'],
      ['of which established / inferred', '—', '81 / 29', '—', '1159 / 202'],
      ['ambiguous (not guessed)', '—', '0', '—', '10'],
      ['distinct resolved caller→callee pairs (qualified)', '69', '109', '948', '1306'],
      ['pairs kept / lost / gained vs 1A', '', '33 / 36 / 76', '', '754 / 194 / 552'],
      ['`unique_definition_not_linked` (the 1A defect)', '30', '**0**', '174', '**0**'],
    ),
    callout('warn', 'Percent ko akela mat padho', 'Counting unit thoda badla (1A: distinct bare name per function; 1B: distinct call expression per function), isliye denominators 259→262 aur 4040→4263 hain. Unit-free comparison "pairs" waali rows hain. Aur **rate ka badhna proof nahi** hai — isliye neeche hand-labelling hai.'),
    h3('Hand-labelling (meri manual check, chhota sample, judgement)'),
    ul(
      '**itsdangerous: 36 legacy pairs jo ab resolve nahi hote** — 18 galat the (self-loop, test class par link, `super()` galat base par), 12 pytest fixture-parameter calls (`signer_factory(...)`: statically resolvable nahi), 2 `Protocol` classes (dubious), **4 sach mein sahi edges jo humne kho diye** (jaise loop variable `signer.unsign(...)`, `self.algorithm.get_signature(...)`).',
      '**28 inferred edges ka random sample** (14 + 14 dono repos se) source line ke saath check kiya: 28/28 sahi lage.',
      '**CodeAutopsy repo:** `receiver_type_unknown` ab bhi 1866 calls (~44% of considered) — zyaadatar `list.append`, `dict.get`, `str.join` jaise library/builtin-type method calls. Ye honestly unresolved hain.',
    ),
    h3('Entry points'),
    table(['Repo', 'Phase 0/1A', 'Phase 1B'],
      ['itsdangerous', '0 candidates (audit mein `__init__.py` low)', '0 — sahi, ye library hai'],
      ['CodeAutopsy', '24 high (zyaadatar library modules: `base_parser.py`, `config.py`, `index.ts` barrels…)', '**4 high**: `api/main.py` (FastAPI), `main.py` (CLI), `eval/rag_evaluator.py` (CLI), `src/main.tsx` (React mount); 22 medium (7 router modules + 15 self-test modules)'],
    ),
    h3('Test files'),
    table(['File', 'Kya cover karta hai'],
      ['`test_phase1b_resolution.py` (48)', 'precision/recall, traps, har rule, symbol IDs, determinism, overloads, schema versioning, downstream consumers (diagram, story context, chunk loader, chunker)'],
      ['`test_phase1b_entrypoints.py` (23)', 'genuine vs false-positive entry points, evidence/explanation, console scripts, malformed metadata, self-test downgrade, UI mount'],
      ['`test_phase0_graph.py` (28)', 'Phase 0 contract + ex-xfail test ab normal'],
      ['`test_phase1a_metrics.py` (50)', 'metrics identities (fixture ab real Python source), evaluator'],
    ),
    h3('Kya improve hua, kya nahi, kya unknown'),
    ul(
      '✅ Cross-file/alias/relative/re-export resolution, class + super + inherited methods, constructors, nested functions, real call lines, symbol IDs, entry-point precision.',
      '⚠️ Resolution rate abhi bhi 32–42% — baaki ka bada hissa (`receiver_type_unknown`, `external_import`) static analysis ki natural limit hai jab tak type inference/stubs na ho.',
      '⚠️ 4/36 sach mein sahi legacy edges khoye (loop variable aur parameter-default attribute types).',
      '❓ Ye improvements **RAG answer quality** ko improve karte hain ya nahi — maapa nahi gaya (evaluation chalaya nahi, models/LLM chahiye).',
      '❓ JS/TS/Java/Go/Rust mein import-aware resolution nahi hai (sirf Python). Wahan same-file + unique-name (inferred) hi hai.',
    ),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'Mera call graph naam-matching par chalta tha, isliye cross-file calls miss hote the aur kuch galat link bhi hote the. Maine file-qualified symbol IDs aur ek evidence-based resolver banaya jo imports, aliases, classes aur self/super follow karta hai, ambiguous cases ko guess nahi karta, aur har edge par bataata hai ki wo established hai ya inferred. Labelled fixture par precision 1.0 / recall 1.0 (legacy 0.65 / 0.42), aur real repos par resolution 26.6→42.0% aur 24.5→31.9% — jisme galat links kam hue.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'Phase 1A mein maine call-graph ko measurable banaya (~25% resolved) aur ek builder bug pakda: module-level functions double-index hote the, isliye cross-file calls kabhi resolve nahi hote. Phase 1B mein maine resolution ko naam se hata kar scope aur imports par rakha. Tree-sitter se har call ka chain, receiver aur asli line nikalte hain; SymbolIndex har definition ko `file::scope.name` ID deta hai; ModuleIndex dotted modules ko files se jodta hai (relative imports, src layout, `__init__` re-exports); aur Resolver Python ke name-lookup order (parameter, closure, module, import, builtin) follow karta hai. `self.m()`, `super().m()`, `Class.m()` aur constructors class hierarchy se resolve hote hain. Jahan type chahiye (`self.store.save()`), wahan sirf ek-akela constructor/annotation evidence ho toh edge `inferred` label ke saath banta hai; conflicting evidence par nahi. Ambiguous names mein candidates list hote hain, koi chuna nahi jaata. Maine precision/recall labelled synthetic repo par maape, aur real repos par lost/gained edges haath se label kiye — kyunki rate badhna proof nahi hai. Entry points ab evidence-based hain (AST `__main__`, framework app instance, console_scripts), isliye is repo ka high-confidence set 24 se 4 hua jo sab genuine hain. Limits: koi type inference nahi, sirf Python import-aware, RAG par asar unmeasured.'),
    h3('Deep technical explanation'),
    p('Resolver ek lexical-scope + import-binding based **name resolution** hai, type-inference nahi. Har file ke liye `FileBindings` do maps banata hai: `members` (`from M import x as y` → y ↦ (M, x)) aur `modules` (`import a.b [as c]`), plus `imported_dotted` (jo module paths reachable hain). Module lookup `ModuleIndex` karta hai: har path ka har dotted suffix index hota hai (src-layout), exact full-path match suffix match se pehle; ek se zyaada match → ambiguous, guess nahi. Member lookup `lookup_member` function/class/submodule/re-export (`__init__` mein `from .core import X`) follow karta hai, depth-limited aur cycle-safe. Class methods `find_method` se: left-to-right DFS over resolvable bases (MRO approximation, C3 nahi), aur "complete" flag batata hai ki unresolved base ke wajah se negative result conclusive nahi. Symbol IDs deterministic hain; duplicate scope+name (overload, conditional redefinition) par canonical = last non-`@overload`. Inference tier teen local evidences use karta hai aur sirf tab jab saari bindings same constructor ho — ye flow-insensitive hai, isliye conservative (reassignment/loop/with/except targets ko "unknown" binding maanta hai). Output edge-level provenance (`basis`, `evidence`) rakhta hai, metrics inhe split karte hain, aur schema versioned hai taaki purane cached artifacts silently reuse na hon. Evaluation: ground truth by construction (synthetic repos), P/R, aur real repos par kept/lost/gained pairs ka manual labelling. Trade-offs: precision-first, isliye `receiver_type_unknown` bada rehta hai; pytest fixtures, dynamic attributes, aur flow-sensitive typing (loop variables) miss hote hain.'),
    h3('Likely interview questions'),
    qa(
      { level: 'basic', q: 'AST kya hota hai aur tumne regex ke bajaye Tree-sitter kyun use kiya?', a: 'AST code ka tree-form hai (`call` node ke andar `function` aur `arguments`). Regex nested/multiline constructs (`f()()`, `a.b(\\n c)`) par tootta hai aur string/comment ke andar bhi match karta hai. Tree-sitter ek hi API se kai languages, aur syntax error par partial tree deta hai. Trade-off: har language ka grammar-specific code likhna padta hai (isi liye imports ka resolution sirf Python ke liye hai).' },
      { level: 'basic', q: 'Symbol table kya hai aur isme kya store hota hai?', a: 'Naam → definition ka lookup. `SymbolIndex` mein: module-level functions per file, methods per (file, class), nested functions per scope, aur classes. Isse resolution O(1) lookups ban jaata hai, aur har definition ko deterministic `file::scope.name` ID milta hai.' },
      { level: 'basic', q: 'Qualified name aur symbol ID mein kya fark hai?', a: 'Qualified name (`PaymentService.charge`) file ke bina hai — do files mein same ho sakta hai, isliye unique nahi. Symbol ID file path bhi jodta hai (`app/payment.py::PaymentService.charge`) aur deterministic hai (UUID nahi), isliye re-indexing par stable rehta hai.' },
      { level: 'intermediate', q: 'Precision aur recall — tumne kaise maape aur kyun?', a: 'Haath se likhi synthetic repo (ground truth by construction): precision = sahi resolved edges / saare resolved edges, recall = sahi resolved / saare expected. Legacy 0.65/0.42, Phase 1B 1.0/1.0 (established-only: 1.0/0.85). Real repos ke liye ground truth nahi, isliye sirf measured observations aur lost/gained edges ka manual labelling. Rate akela isliye kaafi nahi ki galat edges se bhi badhta hai.' },
      { level: 'intermediate', q: 'Cross-file resolution kaise hota hai?', a: 'Import statements se `FileBindings` banti hai (local naam → (module, member)). `ModuleIndex` dotted module ko file par map karta hai (relative imports exact, absolute suffix match). Phir `lookup_member` us file mein function/class dhoondhta hai, aur agar wahan sirf `from .core import X` hai toh re-export follow karta hai. Alias (`as pay`) `ParsedImport.aliases` se aata hai.' },
      { level: 'intermediate', q: 'Static analysis aur dynamic dispatch mein kya conflict hai? `obj.save()` ko kaise handle karte ho?', a: 'Static analysis ko runtime type nahi pata. Isliye `obj.save()` by default `receiver_type_unknown` hai. Sirf jab ek akela evidence ho (parameter annotation, `x = Store()` single binding, `self.attr = Store()` sab jagah same) tab hum `inferred` edge banate hain; conflicting ya missing evidence par nahi.' },
      { level: 'intermediate', q: 'Ambiguous case mein kya karte ho?', a: 'Bare name, koi import nahi, aur repo mein 2+ module-level definitions → `status=ambiguous`, `candidates` list, koi target nahi. Resolved edge nahi banti, isliye graph mein jhoota relationship nahi. Ye measurable bhi hai (`status_counts.ambiguous`).' },
      { level: 'intermediate', q: 'NetworkX graph pe symbol IDs ka kya asar?', a: 'Graph node identity badal jaati hai: qualified-name graph mein same naam wali do functions ek node ban jaati thi (centrality/BFS galat). `normalize_call_graph(identity="symbol")` collision-free graph deta hai. Abhi RAG/agent default qualified space par hain (compat); symbol identity par migration baad ke phase ka kaam hai.' },
      { level: 'intermediate', q: 'Entry-point detection mein file naam kyun use nahi karte?', a: '`main.py` naam ka library file ho sakta hai aur `server.py` kuch start nahi karta. Evidence: AST-verified `__main__` guard, module-level framework app instance (framework import ke saath), `console_scripts` metadata, language-level `main`. Confidence evidence weights se, aur imported module mein sirf `__main__` guard ho toh medium (self-test).' },
      { level: 'intermediate', q: 'Schema versioning kyun?', a: 'Purane `parsed/` artifacts ka matlab badal gaya (naye edge fields, symbol IDs). Cached manifest reuse karna silently galat results deta. Isliye `schema_version` manifest aur call_graph mein, mismatch par re-parse, aur unknown future version par reader reject.' },
      { level: 'follow-up', q: 'Resolution rate 42% hi kyun? 80% kyun nahi?', a: 'Baaki mostly library/builtin-type method calls hain (`list.append`, `requests.get`) jo repo mein hain hi nahi (`external_import` 50, `receiver_type_unknown` 81 of 262 on itsdangerous). 80% tak sirf tab pahunchte jab hum unhe galat targets se jodte. Behtar rasta: stub/typeshed ya LSP-grade type inference — alag, bada kaam.' },
      { level: 'follow-up', q: 'Tumne 4 sach mein sahi edges kho diye. Kyun, aur kya fix hoga?', a: 'Wo receivers loop variable ya parameter-default se bane attributes the (`for signer in self.iter_unsigners(): signer.unsign()`), jahan ek akela constructor evidence nahi hai. Trade-off jaan-boojh kar: precision pehle. Fix: return-type annotation propagation ya flow-sensitive inference — dono precision test ke saath hi add hone chahiye.' },
      { level: 'follow-up', q: 'Kya ye RAG quality improve karta hai?', a: 'Maine measure nahi kiya, aur claim nahi karunga. Graph ab zyaada sahi aur zyaada connected hai, par retrieval evaluation (Phase 1A mein sudhara) chalaya nahi gaya kyunki models/LLM chahiye. Phase 7 benchmark isi ko measure karega.' },
      { level: 'follow-up', q: 'Inferred edges galat nikle toh?', a: 'Har edge par `basis=inferred` aur `evidence` hai, metrics alag dikhate hain, aur downstream consumers inhe filter kar sakte hain. Inference conservative hai (conflict par off) aur traps ke tests hain. 28 sampled edges sahi nikle, par ye chhota sample hai.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ "Call graph accurate hai" — labelled fixture par precision 1.0 hai, real repos par ground truth nahi; sirf measured observations aur ek chhota manual sample.',
      '❌ "42% / 32% resolution" ko absolute quality ki tarah — denominators 1A se thode alag hain, aur rate akela proof nahi.',
      '❌ "Type inference hai" — nahi; sirf teen labelled local evidences.',
      '❌ "Sab languages ke liye import-aware" — sirf Python.',
      '❌ "RAG / story / diagram better ho gaye" — maape nahi gaye; unka code is phase mein badla hi nahi.',
      '❌ "Entry points complete hain" — Dockerfile `CMD`, shell scripts, config-driven starters detect nahi hote.',
      '✅ Sach: file-qualified symbols, evidence-based resolver with provenance, ambiguity preserved, precision/recall maape, versioned schema, evidence-based entry points.',
    ),

    // ───────────────────────────── Quiz ─────────────────────────────
    h2('Self-assessment quiz', 'quiz'),
    quiz(
      { q: 'Do files mein `process_payment` hai. Ek file `from services.payment import process_payment` karti hai. Call kahan resolve hogi, aur kaunsa rule?', a: '`services/payment.py::process_payment` par, rule `import_member` (established). Doosre module wale `process_payment` se kuch lena-dena nahi.' },
      { q: 'Bina import ke `process_payment()` call hai aur repo mein do definitions hain. Kya hona chahiye?', a: '`ambiguous` — dono candidates list karo, koi chuno mat. Resolved edge nahi banti.' },
      { q: '`def run(callback): callback()` — repo mein `def callback()` bhi hai. Link banega?', a: 'Nahi. `callback` parameter hai → `unresolved`, reason `dynamic_call`. Naam-matching parameter ko haraa nahi sakta.' },
      { q: '`self.store.save()` kab `inferred` resolve hota hai aur kab nahi?', a: 'Jab class ke saare methods mein `self.store = <same constructor>` ho (ek akela class). Agar do alag constructors, ya kisi binding mein constructor nahi, toh `receiver_type_unknown`.' },
      { q: 'Precision 1.0 par recall 0.3 ka kya matlab?', a: 'Jo edges diye wo sab sahi hain, par bahut saare sahi edges chhoot gaye. Conservative resolver.' },
      { q: '`unique_definition_not_linked` Phase 1B ke baad 0 kyun hua?', a: 'Kyunki builder ka duplicate-index bug fix hua (distinct definitions count hote hain) aur imports/scope se resolution hota hai.' },
      { q: '`if __name__ == "__main__"` docstring mein likha ho toh entry point banega?', a: 'Nahi. Ab AST se module-level `if` statement verify hota hai; purana substring test galat fire karta tha.' },
      { q: 'Purane `parsed/` cache ke saath naya code chalaya. Kya hoga?', a: '`schema_version` mismatch → re-parse. Silently purana cache use nahi hota.' },
    ),
  ],
};
