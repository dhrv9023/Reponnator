import type { Page } from '../types';
import { callout, code, h2, h3, ol, p, qa, quiz, table, ul } from '../h';

export const phase1a: Page = {
  slug: 'phase-1a',
  nav: 'Phase 1A · Metrics & eval',
  title: 'Phase 1A — Measurement and Evaluation Baseline',
  status: 'implemented',
  summary: 'Call-resolution ko number mein maapna, aur evaluator ko aisa banana ki galat/missing ground truth se achha score na mile.',
  requires: ['phase-0'],
  syncedWith: '2026-12-06',
  blocks: [
    callout('info', 'Phase 1B ke baad update', 'Ye page Phase 1A ke waqt ka baseline describe karta hai (26.6% / 24.5%, `unique_definition_not_linked` = 30 / 174). Phase 1B mein builder badla: ab edges par `status`/`reason`/`basis` khud likhe jaate hain (reasons re-derive nahi hote), nayi reasons jodi gayi, aur resolved/ambiguous/unresolved alag count hote hain. Identities (`extracted = skipped + considered`, `considered = resolved + unresolved`) waise hi hain. Nayi numbers Phase 1B page par; test fixture ab real Python source hai (50 tests, sab pass).'),
    // ───────────────────────────── A ─────────────────────────────
    h2('A. Phase introduction', 'intro'),
    p('Phase 1A ka motto: **"Pehle maapo, phir sudharo."** Hum parser ko better banana chahte hain (Phase 1B), par agar abhi pata hi nahi ki kitni calls resolve hoti hain aur kyun nahi hoti, toh baad mein "improvement" sirf ek feeling hogi, proof nahi. Isliye is phase mein parser ko **nahi** badla — sirf measurement lagayi.'),
    h3('Do problems the'),
    ol(
      '**Resolution kitni hai — kisi ko pata nahi.** `call_graph.json` mein edges hain, par "kitne % calls resolve hue, aur baaki kyun nahi" kahin record nahi hota tha.',
      '**Evaluator jhooth bol sakta tha.** `eval/rag_evaluator.py` mein: (a) shipped `golden.jsonl` ko load hi nahi kar paata tha (`#` comment lines par `JSONDecodeError`); (b) jab ground truth khaali ho toh recall, citation precision/recall aur BERTScore **1.0** dete the; (c) jab context na ho toh faithfulness 0.5; (d) `golden_chunk_ids` sab khaali the; (e) golden functions mein galat naam the.',
    ),
    callout('danger', 'Verified findings (is session mein reproduce kiye)', '`RAGEvaluator("eval/golden.jsonl")` → `JSONDecodeError`. Golden data mein `TimestampSigner.make_header` aur `Signer.make_header_signature` itsdangerous ke source mein **exist hi nahi karte**, aur question q004 ("What calls Signer.sign?") ke golden mein `TimestampSigner.sign` caller likha tha, jabki wo `Signer.sign` ko call nahi karta (asli caller `Serializer.dumps` hai).'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Concepts from scratch', 'concepts'),
    h3('Metric, aur denominator ka khel'),
    p('**Resolution rate** = `resolved / considered`. Yahan "considered" kya hai, ye define karna zaroori hai warna % ka matlab badal jaata hai. Hum `print`, `len`, `console` jaise **builtins** ko edge banate hi nahi (builder inhe skip karta hai), isliye unhe denominator mein nahi ginte; alag se `builtin_calls_skipped` report karte hain. Jab koi call hi nahi, toh rate `None` hai — 0% ya 100% nahi, kyunki "kuch naapne ko tha hi nahi".'),
    h3('Invariant (jo hamesha sach hona chahiye)'),
    p('**Invariant** = aisi condition jo har valid output par true hoti hai. Metrics ke liye:'),
    ul(
      '`total_calls_extracted == builtin_calls_skipped + call_edges_considered`',
      '`call_edges_considered == resolved + unresolved`',
      '`sum(unresolved_by_reason.values()) == unresolved`',
      '`resolution_rate == resolved / call_edges_considered` (ya `None` jab 0 calls)',
    ),
    p('Ye identities code mein `validate_resolution_metrics()` check karta hai. Agar kabhi toot-ti hain toh numbers par bharosa mat karo — aur parse manifest mein error likha jaata hai.'),
    h3('Ground truth, golden dataset'),
    p('**Ground truth** = wo jawab jo hume pehle se sahi pata hai. RAG evaluation ke liye **golden dataset** = (sawal, jo chunks/functions milne chahiye, reference answer). Retrieval metrics (Recall@k, MRR, NDCG) isi se nikalte hain: "jo chunks milne chahiye the unme se kitne top-k mein aaye?"'),
    ul(
      '**Recall@5** = golden chunks mein se kitne top-5 retrieved mein hain.',
      '**MRR@10** = pehla sahi chunk kis rank par aaya → `1/rank`.',
      '**NDCG@5** = sahi chunks jitne upar, utna achha (position ke hisaab se discount).',
      '**Citation precision/recall** = answer ne jin functions ko cite kiya unme se kitne sahi the / sahi functions mein se kitne cite hue.',
    ),
    h3('Vacuous truth (khaali ground truth ka jaal)'),
    p('Agar golden set khaali hai toh "jo milna chahiye wo sab mil gaya" **technically true** hai (kuch milna tha hi nahi) — isliye purana code recall = 1.0 deta tha. Ye math mein sahi, engineering mein jhootha hai: "kuch bhi measure nahi hua" ko "perfect score" bana diya. Hum isse **no evidence = no score** se badalte hain.'),
    h3('False positive result'),
    p('Test/evaluation jo pass dikhaye jabki system kharab ho — sabse khatarnak, kyunki ye regressions chhupata hai. Phase 1A ka dusra half isi ko rokta hai.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Architecture and workflow', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Resolution metrics ka flow (parse_repository ke andar).',
      nodes: [
        { title: 'parse files', sub: 'ParsedFile[]' }, { title: 'build_call_graph', sub: 'CallGraph.edges' },
        { title: 'compute_resolution_metrics', sub: 'parsing/resolution_metrics.py', tone: 'info' },
        { title: 'validate_resolution_metrics', sub: 'invariants', tone: 'info' },
        { title: 'parse_manifest.json', sub: 'resolution_metrics{}', tone: 'good' },
      ],
    } },
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Evaluator ka naya flow: ground truth ke bina metric score hi nahi hota.',
      nodes: [
        { title: 'golden.jsonl', sub: '# comments skip; bad JSON → error with line no.' },
        { title: '_evaluate_single', sub: 'flags: has_chunk / function / reference' },
        { title: 'aggregate', sub: 'average only over labeled rows', tone: 'info' },
        { title: '_ci_gate', sub: 'fails if 0 labels / skipped Qs', tone: 'good' },
      ],
    } },
    p('**Important:** measurement ek *observer* hai. `compute_resolution_metrics` call graph ko change nahi karta; sirf padhta hai. Isliye isse resolution behaviour (aur Phase 0 ke tests) par asar nahi padta.'),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Actual code walkthrough', 'code'),
    h3('1. parsing/resolution_metrics.py → compute_resolution_metrics()'),
    ul(
      '**Input:** `parsed_files: list[ParsedFile]` aur `call_graph: CallGraph` (builder ka output).',
      '**Output:** JSON-serialisable `dict` — counts, `resolution_rate`, `unresolved_by_reason`, `by_language`, `problems`, `consistent`.',
      '**Kyun:** ek hi jagah par saari measurement; orchestrator sirf call karta hai aur manifest mein daalta hai.',
      '**Kaun use karta hai:** `parse_orchestrator.parse_repository`; tests.',
    ),
    code('python', `total_extracted = sum(len(fn.calls) for pf in parsed_files for fn in pf.functions)
builtin_skipped = sum(1 for pf in parsed_files for fn in pf.functions
                      for c in fn.calls if c in _ALL_BUILTINS)

edges = call_graph.edges
resolved = sum(1 for e in edges if e.is_resolved)
unresolved_edges = [e for e in edges if not e.is_resolved]`, 'parsing/resolution_metrics.py'),
    p('`_ALL_BUILTINS` builder se **import** hota hai (copy nahi) — taaki "kya skip hota hai" ki definition do jagah alag na ho jaye. Total ko do independent tareeke se gin-ne (parsed functions se aur graph edges se) ka matlab hai ki identity `extracted = skipped + considered` ek sachchi cross-check hai.'),
    h3('2. classify_unresolved() — reason sirf tab jab prove ho sake'),
    code('python', `n_defs = len(defs_by_name.get(callee_name, ()))
if n_defs >= 2:
    return "ambiguous_name"
if n_defs == 1:
    return "unique_definition_not_linked"
if callee_name in external_names_by_file.get(caller_file, ()):
    return "external_import"
return "no_definition_in_repo"`, 'classify_unresolved (shortened)'),
    table(['Reason', 'Matlab', 'Kab report hota hai'],
      ['`ambiguous_name`', 'Repo mein us naam ke 2+ **distinct** definitions', 'Builder guess nahi karta'],
      ['`no_definition_in_repo`', 'Us naam ka koi function nahi', 'Stdlib / third-party / dynamic — data se pata nahi, isliye hum kaun-sa hai ye **claim nahi karte**'],
      ['`external_import`', 'Naam calling file mein non-local module se import hua hai', 'Known external'],
      ['`unique_definition_not_linked`', 'Sirf **ek** definition hai, phir bhi builder ne link nahi kiya', 'Resolver ki limitation — kisi code ki galti nahi'],
      ['`unknown`', 'Upar kuch fit nahi hua (jaise dotted naam)', 'Reason fabricate nahi karte'],
    ),
    callout('warn', 'Distinct definitions kyun (set)?', 'Builder ka `name_index` module-level function ko do baar add karta hai (Phase 0 ka known defect). Agar hum uski list ki length gin-te, toh ek hi function ko "ambiguous" bol dete. Isliye hum `(file_path, qualified_name)` ka **set** banate hain. Isi wajah se builder ka bug `unique_definition_not_linked` bucket mein dikhta hai — measurable fingerprint.'),
    h3('3. validate_resolution_metrics()'),
    p('Upar likhi identities check karta hai aur `problems: list[str]` return karta hai (khaali = sab theek). Types bhi check karta hai (non-negative ints), unknown reason names, aur "0 calls par rate None hona chahiye" rule. Tests metrics ko jaan-boojh kar bigaad kar (tamper) dekhte hain ki validator pakadta hai.'),
    h3('4. parse_orchestrator.py + ParseManifest'),
    code('python', `resolution_metrics = compute_resolution_metrics(parsed_files, call_graph)
if not resolution_metrics["consistent"]:
    for problem in resolution_metrics["problems"]:
        logger.error("Resolution metrics inconsistent: %s", problem)
        errors.append(f"resolution_metrics: {problem}")`, 'parsing/parse_orchestrator.py'),
    p('`ParseManifest` mein naya field `resolution_metrics: dict = {}` (default ke saath, isliye purane manifests load hote rehte hain; `{}` ka matlab "measure nahi hua"). Inconsistent metrics **errors** mein jaate hain — success claim nahi karte.'),
    h3('5. eval/rag_evaluator.py — kya badla'),
    table(['Pehle', 'Ab'],
      ['`golden.jsonl` ki `#` lines par crash', '`#`/blank lines skip; malformed JSON par `ValueError` with `file:line`'],
      ['`_recall_at_k(golden=∅)` → 1.0', '→ 0.0, **aur** aisa question retrieval average se excluded'],
      ['citation precision/recall, BERTScore with no truth → 1.0', 'sab 0.0 + excluded (flags `has_*_ground_truth`)'],
      ['faithfulness (no context) → 0.5; empty answer → 1.0', '→ 0.0 (kuch verify nahi hua = evidence nahi)'],
      ['Skipped questions chupchaap gayab', '`questions_skipped` count + CI gate fail'],
      ['`evaluate(pipeline=...)` argument ignore hota tha', 'Ab honor hota hai'],
      ['Gate: sirf thresholds', 'Gate: pehle "koi labels hain?" phir thresholds'],
    ),
    code('python', `def _avg(rows, attr):
    return sum(getattr(r, attr) for r in rows) / len(rows) if rows else 0.0

chunk_rows = [r for r in q_results if r.has_chunk_ground_truth]
...
avg_recall_at_5 = _avg(chunk_rows, "recall_at_5"),`, 'rag_evaluator.py: sirf labeled rows par average'),
    p('Dhyaan: unlabeled question ko **0.0 score dekar average mein rakhna** bhi galat hota (labeled questions ko dilute karta). Isliye unhe average se bahar rakha, aur report mein `labeled_questions` counts dikhte hain taaki pata chale average kitne questions par based hai.'),
    h3('6. find_golden_problems() + populated golden.jsonl'),
    p('`golden_chunk_ids` UUIDs hain jo **har chunking run par naye bante hain**. Agar repo dobara chunk ho jaye toh purane IDs kisi chunk ko point nahi karte aur recall chupchaap 0 ho jaayega — jabki retrieval bilkul sahi ho. Isliye har golden row ke saath `golden_chunk_refs` (stable pehchaan: `qualified_name|file:start-end|chunk_type#subchunk`) rakha. `resolve_golden_chunk_ids()` refs ko **current** chunk IDs mein badalta hai (exactly 1 match chahiye, warna problem report; guess nahi), aur evaluator run-time par yahi use karta hai (`_golden_ids_for`). `find_golden_problems()` check karta hai ki refs resolve hote hain aur har golden function kisi chunk ka `qualified_name` hai.'),
    callout('warn', 'Ye problem is session mein sach mein hui', 'Golden IDs bharne ke kuch minute baad purani test `test_phase3.py` (jo real `data/repos/pallets__itsdangerous` ko dobara chunk karti hai) chali, saare chunk UUIDs badal gaye, aur meri "IDs exist karte hain" wali test fail hui. Verifier ne sahi pakda. Fix: refs ko source of truth banaya, IDs ko snapshot. Side-finding: purani suite real `data/` ko modify karti hai.'),
    code('json', `{"id": "q004", "question": "What calls Signer.sign?",
 "golden_functions": ["Serializer.dumps", "Signer.sign"],
 "golden_chunk_refs": ["Serializer.dumps|src/itsdangerous/serializer.py:309-320|function_subchunk#0", "..."],
 "golden_notes": "Original ... named TimestampSigner.sign as a caller ... The real caller is Serializer.dumps (serializer.py line 316)"}`, 'eval/golden.jsonl (q004, shortened)'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Why this engineering decision?', 'decisions'),
    callout('info', 'Recorded vs retrospective', 'Neeche ke decisions is session mein liye gaye (recorded in project-records/DECISIONS.md). Original evaluator ke designer ka reason document mein nahi mila — usse *unknown* maano.'),
    table(['Decision', 'Alternatives', 'Kyun', 'Trade-off'],
      ['Measurement alag phase, parser nahi badla', 'Parser fix + metrics ek saath', 'Baseline ke bina improvement prove nahi hota. Metrics ek observer hai, isliye risk kam.', 'Ek phase mein koi user-visible improvement nahi.'],
      ['Reason: "provable ya `unknown`"', 'Har unresolved ko best-guess reason dena', 'Fabricated reason numbers ko jhootha bana deta; ek galat pie-chart se galat priority banti.', 'Kuch buckets (jaise `no_definition_in_repo`) coarse hain.'],
      ['Unlabeled questions ko average se exclude karna', '0.0 de kar include karna', 'Include karne se labeled results dilute hote; 1.0 dena jhootha tha.', 'Average kam questions par; isliye counts bhi report kiye.'],
      ['Gate ko "no labels = fail" banana', 'Sirf thresholds', 'Khaali ground truth par "pass" sabse khatarnak false positive hai.', 'Naya/unlabeled dataset gate pass nahi karega jab tak label na ho.'],
      ['Golden IDs + stable refs dono', 'Sirf IDs', 'IDs re-chunk par badalte hain; refs se drift pakda ja sakta hai.', 'Do cheezein maintain karni padti hain.'],
    ),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Testing and verification', 'testing'),
    p('Test file: `codeautopsy/tests/test_phase1a_metrics.py`. Fixture ke numbers **haath se compute** kiye gaye (comment mein derivation likhi hai), phir code se compare hota hai.'),
    code('bash', `codeautopsy/venv/Scripts/python.exe -m pytest codeautopsy/tests/test_phase1a_metrics.py -q`, 'run karne ka command'),
    callout('success', 'Actual result (2026-12-06)', '`50 passed` (`test_phase1a_metrics.py`). Phase 0 + 1A saath: `77 passed, 1 xfailed`.'),
    table(['Test group', 'Kya verify', 'Kaunsa bug pakdega'],
      ['Hand-computed fixture (7 calls: 1 builtin, 2 resolved [1 established + 1 inferred], 4 unresolved incl. 1 ambiguous) — Phase 1B ke baad real Python source se', 'Exact counts + har reason ka attribution', 'Galat denominator, galat classification'],
      ['`test_resolved_matches_the_graph_file_independently`', 'Metrics = Phase 0 reader jo dekhta hai', 'Metrics aur graph ke beech inconsistency'],
      ['Validator tamper tests (8 mutations)', 'Corrupt metrics detect hote hain', '"Validator hamesha khaali list" wala bug'],
      ['`test_parse_repository_writes_resolution_metrics`', 'Real Tree-sitter parse, 1-file repo: 3 calls, 1 builtin, 1/1 → rate 0.5, manifest on disk', 'Orchestrator wiring toota'],
      ['Old manifest load', 'Metrics ke bina manifest `{}` deta hai', 'Backward-compatibility break'],
      ['Evaluator: no-ground-truth parametrized', 'Har metric 0.0 deta hai', 'Vacuous 1.0'],
      ['`test_all_unlabeled_questions_cannot_pass_ci`', 'Gate fail + reason', 'Khaali labels par pass'],
      ['`test_unlabeled_questions_do_not_dilute_labeled_ones`', 'Average sirf labeled par', 'Dilution'],
      ['`test_wrong_retrieval_scores_zero_and_fails_ci`', 'Galat chunks → recall 0, fail', 'Fake pass'],
      ['Golden verifier negative tests', 'Missing ID, drifted ref, non-parallel refs, non-existent function pakde jaate hain', 'Galat ground truth'],
      ['`test_shipped_golden_truth_resolves_against_real_chunks`', 'Har ref exactly 1 real chunk par resolve + har golden function exist (skip agar data nahi)', 'Hallucinated golden'],
      ['`test_evaluator_survives_rechunking_because_it_resolves_ids_from_refs`', 'Stale UUIDs ke bawajood current chunk retrieve karne par recall 1.0; sirf stale ID retrieve karne par 0.0', 'Re-chunk par chupchaap recall 0'],
    ),
    callout('info', 'Model-backed metrics tests mein stub kiye gaye', 'NLI cross-encoder, BERTScore aur RAGAS neural models load karte hain (download/slow). `evaluate()` wale tests inhe cheap stubs se badalte hain, kyunki wahan ground-truth handling test ho rahi hai, model quality nahi. Stub sirf `fast_metrics` fixture mein hai.'),
    h3('Real baseline numbers (parsed data se, read-only)'),
    p('Ye numbers `compute_resolution_metrics` ko already-ingested repos ke `parsed/files/*.json` par chalakar nikale gaye (repo folders ko modify kiye bina):'),
    table(['', 'itsdangerous', 'reponnator (is project ka apna code)'],
      ['calls extracted', '296', '4904'],
      ['builtin skipped', '37', '864'],
      ['edges considered', '259', '4040'],
      ['resolved', '69', '988'],
      ['**resolution rate**', '**26.6%**', '**24.5%**'],
      ['ambiguous_name', '69', '266'],
      ['no_definition_in_repo', '71', '2128'],
      ['external_import', '20', '484'],
      ['unique_definition_not_linked', '30', '174'],
      ['unknown', '0', '0'],
    ),
    p('Ye audit ke numbers (69/259 aur 988/4040) se **exactly match** karte hain — cross-validation. Aur ek naya insight: itsdangerous mein 30 aur is repo mein 174 calls aisi hain jinka **ek hi definition** repo mein hai phir bhi unresolved — ye Phase 1B ka seedha target hai. `no_definition_in_repo` bada bucket hai, par uska matlab "library call" nahi mana jaa sakta: parser receiver (`self.store.add()` → sirf `add`) drop kar deta hai, isliye attribute-calls bhi yahin aati hain. Hum is split ko claim nahi karte.'),
    h3('Remaining limitations'),
    ul(
      '**Retrieval baseline abhi nahi hai.** Evaluator ab sahi hai aur golden populated hai, par RAG evaluation **chalaya nahi gaya** (embedding models + LLM keys chahiye). To Recall@5 ka koi number nahi hai.',
      'Golden dataset chhota hai: 1 repo, 5 sawal.',
      'Golden refs local, untracked `data/` ke chunks.jsonl se bane; evaluator ko chunks.jsonl chahiye ids resolve karne ke liye (na mile toh stored snapshot par fallback). Test skip hota hai jab data nahi.',
      'Reasons "re-derived after the fact" hain: builder ke andar reason record nahi hota. Isliye classification builder ki logic ko mirror karti hai (aur drift ka risk hai).',
      'Architecture/diagram/story ke liye koi evaluation abhi nahi (Phase 7).',
    ),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'Improve karne se pehle maine system ko measurable banaya: parser ab har run mein resolution rate aur unresolved reasons manifest mein likhta hai (invariants validate hote hain), aur RAG evaluator ko theek kiya taaki khaali ya galat ground truth par high score na mile. Baseline mila: ~25% calls resolved, aur golden dataset mein hallucinated function names mile jo maine source se verify karke theek kiye.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'Audit mein dikha ki call graph ka sirf ~25% resolve hota hai, par ye number kahin record nahi tha. Maine `compute_resolution_metrics` banaya jo extracted, builtin-skipped, resolved aur unresolved calls gin-ta hai, aur unresolved ko reason se baantta hai — par sirf wahi reason deta hai jo data se prove ho sake, warna `unknown`. Inke upar invariants validate hote hain (sum identities), aur violation par numbers ko consistent nahi maanta. Saath mein evaluator mein teen cheezein theek ki: golden file load hi nahi hoti thi; khaali ground truth par recall/citation 1.0 milta tha; aur galat golden data tha (jaise function jo source mein hai hi nahi). Ab unlabeled questions score hi nahi hote, CI gate "labels hi nahi" par fail hota hai, aur golden IDs ko real chunks aur stable refs ke against verify karne ka function hai. Real baseline: itsdangerous 26.6%, project ka apna code 24.5%. Retrieval baseline abhi nahi: models chahiye the, isliye evaluation chalaya nahi.'),
    h3('Deep technical explanation'),
    p('Measurement design mein sabse zaroori faisla **denominator** tha: builder builtins ko edge hi nahi banata, isliye unhe "unresolved" ginna rate ko kritrim roop se gira deta; maine unhe alag counter mein rakha aur identity `extracted = skipped + considered` se dono ko bandha. Reason classification ke liye ambiguity ko **distinct definitions** (set) se define kiya, kyunki builder ka internal index module-level function ko do baar rakhta hai; is wajah se ek naya bucket `unique_definition_not_linked` bana jo builder defect ka direct measurable signature hai (174 calls is repo mein). Evaluation side par theory ye hai ki ek metric tabhi meaningful hai jab uska ground truth ho; isliye `has_*_ground_truth` flags se per-metric labeled subsets par average liya, aur CI gate pehle label coverage check karta hai. Golden IDs UUIDs hain jo chunking par regenerate hote hain, isliye stable refs (`qualified_name|file:lines|type#sub`) bhi rakhe aur `find_golden_problems` drift detect karta hai. Limitation: classification builder ki logic ko mirror karti hai, aur retrieval metrics ka real run baaki hai.'),
    h3('Likely interview questions'),
    qa(
      { level: 'basic', q: 'Resolution rate ka matlab kya hai aur tumne kaise define kiya?', a: '`resolved / call_edges_considered`, jahan considered = extracted calls minus builtins jinhe builder skip karta hai. 0 calls par `None`. Definition explicit hai kyunki denominator badalne se % badal jaata hai.' },
      { level: 'basic', q: 'Recall@k, MRR aur NDCG mein kya fark hai?', a: 'Recall@k: sahi chunks mein se kitne top-k mein. MRR: pehle sahi chunk ki rank ka reciprocal (sirf pehla hit). NDCG: position-discounted gain — sahi chunks jitne upar utna behtar, aur multiple relevant chunks ko handle karta hai.' },
      { level: 'basic', q: 'Golden dataset kya hai aur zyaada questions kyun chahiye?', a: 'Verified (question, expected evidence, reference answer) triples. 5 questions par average noisy hota hai — ek question ka result 20% move kar deta hai. Benchmark Phase 7 mein multiple repos ke saath banega.' },
      { level: 'intermediate', q: 'Empty ground truth par recall 1.0 kyun galat tha?', a: 'Formula `|retrieved ∩ golden| / |golden|` 0/0 hai; "vacuous truth" ke hisaab se 1.0 maan lena math ka convention hai, par evaluation ke liye ye "kuch measure hi nahi hua" ko "perfect" bana deta hai. Ab 0.0 hai aur wo question average se exclude hota hai.' },
      { level: 'intermediate', q: 'Unlabeled questions ko 0.0 dekar average mein kyun nahi rakha?', a: 'Isse labeled questions ka average gir jaata — metric ka matlab badal jaata. Exclusion + `labeled_questions` counts report karna zyaada honest hai.' },
      { level: 'intermediate', q: 'Unresolved reason `unknown` kyun rakha?', a: 'Kyunki data se establish nahi ho sakta toh fabricate karna numbers ko jhootha bana deta. `unknown` explicit batata hai ki classifier ki limit kahan hai. Is run mein `unknown` 0 aaya, par dotted names jaise cases ke liye bucket zaroori hai.' },
      { level: 'intermediate', q: 'Metrics ke invariants kyun validate kiye?', a: 'Metrics code mein bug hone par bhi plausible dikhte hain. Identities (sum checks) self-consistency ka cheap, independent check hain. Inconsistent hone par manifest `errors` mein record hota hai taaki bad numbers "fact" ban kar na ghoomein.' },
      { level: 'intermediate', q: 'Golden dataset mein tumne kya badla aur kaise verify kiya?', a: 'Har golden function ko source files mein dhundha: `TimestampSigner.make_header` aur `Signer.make_header_signature` exist hi nahi karte; q004 ka caller galat tha (`TimestampSigner.sign` override karta hai, `Signer.sign` ko call nahi karta; asli caller `Serializer.dumps`, line 316). Chunk IDs `chunks.jsonl` se predicates (qualified_name, chunk_type, content substring) se resolve kiye, uniquely verify, aur `golden_notes` mein record kiya.' },
      { level: 'follow-up', q: 'Tumhara baseline retrieval score kya hai?', a: 'Abhi nahi hai — maine evaluation run nahi kiya kyunki usme embedding model aur LLM chahiye. Maine harness ko trustworthy banaya aur ground truth populate kiya, taaki jab run ho toh number meaningful ho. Resolution rate ka baseline real hai (26.6% / 24.5%).' },
      { level: 'follow-up', q: 'Agar metrics inconsistent aaye toh kya hoga?', a: '`consistent: false`, `problems` list, logger.error, aur parse manifest `errors` mein entries. Parse fail nahi hota (measurement observer hai), par numbers flagged hain.' },
      { level: 'follow-up', q: 'Golden chunk IDs re-chunking par toot jaate hain — iska solution?', a: 'Detection abhi hai (`golden_chunk_refs`). Evaluator ab refs ko run-time par current chunk IDs mein resolve karta hai (`resolve_golden_chunk_ids`), isliye re-chunk se recall chupchaap 0 nahi hota. Aage ka improvement: chunk IDs ko deterministic (content/position hash) banana — abhi nahi kiya.' },
      { level: 'follow-up', q: 'LLM-as-judge ya RAGAS kyun nahi?', a: 'Pehle deterministic, reproducible metrics (retrieval + citation) sahi karna zaroori tha. RAGAS optional hook hai par model-dependent aur noisy; ground truth sahi hone ke baad hi uska score samajh aata hai.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ "Retrieval Recall@5 = X" — evaluation chalaya hi nahi.',
      '❌ "Hum resolution improve kar chuke hain" — sirf measure kiya; improvement Phase 1B ka kaam hai.',
      '❌ "Unresolved calls library calls hain" — data se prove nahi hota.',
      '❌ "Golden dataset benchmark hai" — 5 sawal, 1 repo.',
      '❌ "Architecture/story evaluation hai" — nahi hai (Phase 7).',
      '✅ Sach: measurable baseline (26.6% / 24.5%), evaluator ke false-positive paths band kiye, aur ground truth ko source se verify kiya.',
    ),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Self-assessment', 'quiz'),
    quiz(
      { q: 'Ek function mein calls = [print, helper, requests_get]. `print` builtin hai, `helper` resolve hua, `requests_get` nahi. Extracted, skipped, considered, resolved, rate?', a: 'extracted 3, skipped 1, considered 2, resolved 1, rate 0.5.' },
      { q: 'Kisi repo mein 0 calls hain. `resolution_rate` kya hona chahiye?', a: '`None` (0 ya 1 nahi) — kuch naapne ko tha hi nahi.' },
      { q: '`unique_definition_not_linked` ka kya matlab hai aur ye kis cheez ka signal hai?', a: 'Naam ka ek hi definition hai phir bhi unresolved — resolver ki limitation (builder ka duplicate-entry defect), code ki property nahi.' },
      { q: 'Golden set khaali ho toh recall 0.0 return karna kaafi kyun nahi? Aur kya karte hain?', a: 'Kyunki 0.0 bhi average mein shamil hokar labeled results ko dilute karta. Isliye question ko us metric ke average se exclude karte hain (flag), aur gate "no labels" par fail hota hai.' },
      { q: 'Golden chunk IDs ke saath `golden_chunk_refs` kyun?', a: 'IDs re-chunking par regenerate hote hain. Refs stable pehchaan hain; verifier dono ko compare karke drift pakadta hai.' },
      { q: 'Phase 1A ne parser ko kyun nahi chheda?', a: 'Baseline ke bina improvement prove nahi hota; aur measurement observer hona chahiye taaki result ko influence na kare.' },
    ),
  ],
};
