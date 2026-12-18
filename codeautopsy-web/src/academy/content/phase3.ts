import type { Page } from '../types';
import { callout, code, h2, h3, ol, p, qa, quiz, table, ul } from '../h';

export const phase3: Page = {
  slug: 'phase-3',
  nav: 'Phase 3 · RepoBlueprint',
  title: 'Phase 3 — RepoBlueprint: Building a Unified Architecture Model',
  status: 'implemented',
  summary: 'Saare alag-alag artifacts ko ek validated, deterministic model mein jodna — components, entry points, typed relationships, har claim ke saath evidence, aur commit SHA par pinned snapshot.',
  requires: ['phase-2'],
  syncedWith: '2026-12-14',
  blocks: [
    // ───────────────────────────── A ─────────────────────────────
    h2('A. Why RepoBlueprint?', 'intro'),
    p('Phase 2 ke baad hamare paas bahut jaankari thi, par **alag-alag files mein**. Socho tumhe ek simple sawaal ka jawab chahiye: "`POST /orders` aane par kaunsi table mein data likha jaata hai?"'),
    ul(
      '`repository_evidence.json` jaanta hai ki `POST /orders` route hai.',
      '`call_graph.json` jaanta hai ki `post_order` → `create_order` → `save` call hota hai.',
      '`repository_evidence.json` mein kahin aur likha hai ki `save` ke andar `orders` table mein INSERT hai.',
      '`dependency_map.json` jaanta hai kaunsi file kisko import karti hai.',
    ),
    p('Jawab chaar jagah bikhra hai, aur har file ka format alag hai. Diagram, story aur RAG teeno ko ye jodne ka kaam khud karna padta, aur teeno thoda alag tarah se karte. **RepoBlueprint wo jodne ka kaam ek hi baar, ek hi jagah karta hai** aur result `parsed/repo_blueprint.json` mein likhta hai.'),
    callout('warn', 'Core principle', '**Chhota par sach blueprint, bade par banaye-hue blueprint se behtar hai.** Har relationship ko evidence dena padta hai. Jo pata nahi, wo `unknown` likha jaata hai — khaali jagah bharne ke liye andaaza nahi.'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Core concepts from scratch', 'concepts'),
    h3('Canonical data model'),
    p('"Canonical" ka matlab: ek cheez ka **ek hi official roop**. Jaise college mein tumhara ek roll number hota hai aur library, exam cell, hostel sab wahi use karte hain. Yahan database, route, component ka ek hi roop hai jise aage ke sab features use karenge.'),
    h3('Schema aur Pydantic models'),
    p('**Schema** = data ka contract: kaunse fields honge, kis type ke, kaunsi values allowed hain. **Pydantic** Python classes se ye contract likhne deta hai aur data banate waqt check karta hai. Hamare models mein `extra="forbid"` hai, yaani anjaan field bhi error hai — warna spelling mistake chupchaap nikal jaati.'),
    h3('Provenance'),
    p('**Provenance** = "ye baat kahan se aayi?" Kaunsi file, kaunsi line, kaunse rule ne, kis commit par. Bina provenance ke claim par bas bharosa karna padta hai; provenance ke saath tum **khud jaakar dekh sakte ho**.'),
    h3('Evidence IDs'),
    p('Har fact ka ek ID hai. `ev_…` matlab Phase 2 ka finding (ID wahi purana). `be_…` matlab kisi aur artifact ka record, jaise ek call edge ya import statement. Do prefix isliye ki **koi structural fact khud ko Phase 2 finding na bataye**.'),
    h3('Typed relationships'),
    p('Sirf "A, B se juda hai" kaafi nahi. `calls`, `writes_to`, `serves_route`, `publishes_to` — har type ka matlab aur allowed ends fixed hain. `writes_to` ka target hamesha data store hoga, function kabhi nahi.'),
    h3('Stable identifiers'),
    p('Same cheez ko har baar same ID milna chahiye. Random UUID se ye nahi hota. Hum ID ko cheez ki **pehchaan** se banate hain: component = directory (`cmp:backend/shop`), symbol = Phase 1B ID, relationship = (type, source, target) ka hash. Line number ID mein nahi, warna upar ek comment jodne se sab IDs badal jaate.'),
    h3('Deterministic processing'),
    p('Same input → same output, har baar, har machine par. Dushman: random IDs, current time, aur **set ka order** (Python har process mein string hash ka seed badalta hai). Isliye har list sort hoti hai.'),
    h3('Data normalization'),
    p('Ek hi baat ko ek hi jagah rakhna. Commit SHA ko 3,700 evidence records mein copy karne ke bajaye ek baar `snapshot` mein rakha, aur `describe_evidence()` zaroorat par jod deta hai. SQL ke joins jaisa hi idea.'),
    h3('Schema versioning'),
    p('`schema_version: 1`. Kal layout badla toh number badhega aur purani file padhne se loader **mana** kar dega. Galat samajhne se mana karna behtar hai.'),
    h3('Completeness vs confidence'),
    p('**Completeness** = "kya har stage ne apna kaam poora kiya?" **Confidence** = "ye ek fact kitne strong evidence par hai?" Exam jaisa socho: saare questions attempt karna (complete) aur sahi karna alag baatein hain. Isliye hum ek "architecture score 87%" kabhi nahi dete.'),
    h3('Partial results'),
    p('Agar `repository_evidence.json` gaayab hai, toh blueprint phir bhi ban sakta hai (symbols, calls, imports se), par `status: "partial"` ke saath aur reason likh kar. Agar `call_graph.json` hi nahi, toh blueprint banta hi nahi — error.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Full architecture', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Asli pipeline. Aakhri dabbe mein se architecture views (Phase 4) ban chuke hain; story aur RAG planned hain.',
      nodes: [
        { title: 'GitHub', sub: 'branch → ek commit SHA par pin' }, { title: 'Parser', sub: 'parsed/files/*.json' }, { title: 'Symbol Graph', sub: 'call_graph.json (1B)' },
        { title: 'Evidence Extractors', sub: 'repository_evidence.json (2)' }, { title: 'RepoBlueprint', sub: 'repo_blueprint.json', tone: 'good' }, { title: 'Consumers', sub: 'views (4) · story, RAG planned', tone: 'info' },
      ],
    } },
    table(['File (`codeautopsy/…`)', 'Zimmedari'],
      ['`ingestion/snapshot.py`', 'Snapshot identity: `pinned`, `unpinned`, `legacy_unpinned`; Git blob hash'],
      ['`blueprint/models.py`', 'Schema: saari Pydantic classes'],
      ['`blueprint/sources.py`', 'Artifacts load karna, version aur "same repo content?" check'],
      ['`blueprint/registry.py`', 'IDs, confidence rules, evidence registry'],
      ['`blueprint/components.py`', 'Kaunsi directory component hai, aur kyun'],
      ['`blueprint/imports.py`', 'Import path → file, sirf language ke rules se'],
      ['`blueprint/builder.py`', 'Sab jodna: entry points, data stores, relationships, completeness'],
      ['`blueprint/validator.py`', 'Artifacts dobara padh kar har reference check karna'],
      ['`blueprint/store.py`', 'Atomic write, safe load'],
    ),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Actual code walkthrough', 'code'),
    h3('1. Snapshot ko pin karna — ingestion'),
    p('Pehle hum file list aur files dono **branch ke naam** se maangte the. Branch ek chalta hua pointer hai. Beech mein kisi ne push kiya toh aadhi files purane commit ki, aadhi naye ki. Ab branch sirf ek baar resolve hoti hai:'),
    code('python', `commit_sha, tree_sha = github_client.resolve_commit(repo, effective_branch)
fetch_ref = commit_sha or effective_branch
tree_entries, tree_truncated = github_client.get_tree(repo, tree_sha or effective_branch)
...
client.get_file_content(repo, path, fetch_ref, expected_sha=sha)`, 'ingestion/file_fetcher.py (shortened)'),
    p('`expected_sha` ek extra suraksha hai. Git har file ko uske content ke hash se pehchanta hai: `sha1("blob <size>\\0" + bytes)`. Hum download ke bytes ka wahi hash nikaal kar tree se milate hain. Na mile toh file store nahi hoti.'),
    callout('danger', 'Purane repos ke saath kya?', 'Purane manifest mein commit SHA nahi hai. Lalach hota hai: "aaj ki branch ka SHA daal do". **Galat.** Branch tab se aage badh chuki ho sakti hai. Isliye wo `legacy_unpinned` hain, `commit_sha: null`, jab tak dobara ingest na karo.'),
    h3('2. Sources check karna'),
    code('python', `if made_from.get("snapshot_id") != fingerprint or made_from.get("commit_sha") != snapshot.commit_sha:
    arts[EVIDENCE].status, arts[EVIDENCE].detail = "incompatible", "made from other repository content; ..."`, 'blueprint/sources.py'),
    p('Nayi files ke bagal mein purani evidence file padi ho, toh result confident aur galat hota. Isliye `missing`, `unreadable`, `incompatible` teeno alag status hain.'),
    h3('3. Components dhoondhna'),
    ol(
      'Root (`.`) hamesha component hai.',
      '**Project**: directory jiska apna manifest ho (`package.json`, `pyproject.toml`, `go.mod`…), ya jise Compose build karta ho, ya jisme apna `requirements.txt`/`Dockerfile` ho — aur neeche application code ho.',
      '**Package / module group**: project ke andar pehli directories jinme seedha source files hain. Ek hi ho toh uske andar ek level aur.',
    ),
    p('Type **traits** se aata hai, aur har trait ke paas evidence hai. Sirf `http_api` → `backend`. Sirf `ui` → `frontend`. Do ya zyaada → `application`. Manifest hai par kuch start nahi hota → `library` (0.70, inferred). Kuch na mile → `unknown`. **"service" ya "microservice" type hai hi nahi**, kyunki folder dekh kar ye kehna andaaza hota.'),
    h3('4. Relationship jodna'),
    code('python', `self.relate(type_, self.actor(f), M.EntityRef(kind="data_store", id=f"db:{proj}:{f['technology']}"),
            [f["id"]], f["rule"], conf=f["confidence"], **extra)`, 'blueprint/builder.py, data()'),
    p('`relate` ID banata hai. Wahi link pehle se ho toh naya relationship nahi banta, **usi mein evidence jud jaata hai**. Isliye ek function ke 5 INSERT = ek `writes_to`, paanch evidence IDs. `actor` batata hai kaun kar raha hai: function, ya module-level code ho toh file.'),
    h3('5. Validate karna'),
    p('Pydantic sirf shape dekhta hai. `validator.py` **disk se artifacts dobara padhta hai** aur puchta hai: ye symbol sach mein call graph mein hai? ye finding exist karti hai? line 412 file mein hai bhi? Ek bhi gadbad mili toh file likhi hi nahi jaati.'),
    h3('6. Atomic write'),
    code('python', `fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
...
os.fsync(fh.fileno())
os.replace(tmp, path)`, 'blueprint/store.py (shortened)'),
    p('Seedha file mein likhte waqt laptop band ho jaye toh aadhi JSON bachegi. Pehle temp file mein likho, phir `os.replace` ek jhatke mein naam badalta hai. Padhne wale ko ya purani file dikhegi ya nayi, aadhi kabhi nahi.'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Practical RepoBlueprint example', 'example'),
    p('Ye `tests/blueprint_fixtures.py` ka fixture A hai: FastAPI route → service function → SQLite → external API.'),
    code('python', `# app/main.py
@app.post("/orders")
def post_order(item: str):
    return create_order(item)

# app/services.py
def save(item):
    conn = sqlite3.connect("orders.db")
    conn.execute("INSERT INTO orders (item) VALUES (?)", (item,))   # line 6
    conn.commit()

def create_order(item):
    save(item)                                                      # line 10
    httpx.post("https://api.payments.example.com/charge", json={"item": item})`, 'input (shortened)'),
    code('json', `{"id": "ep_747cda3d31bb11a0", "type": "http_route", "name": "POST /orders", "component_id": "cmp:app",
 "handler_symbol": "app/main.py::post_order", "handler_resolution": "established", "verification": "verified",
 "evidence_ids": ["ev_742c2727c4974e8a"]}

{"id": "br_33f2d7a6dc4d25b3", "type": "calls", "resolution": "established", "confidence": 0.95, "rule": "call_established",
 "source": {"kind": "symbol", "id": "app/services.py::create_order"},
 "target": {"kind": "symbol", "id": "app/services.py::save"}, "evidence_ids": ["be_a37034497a2f18cc"]}

{"id": "br_81c2900f13f73fa4", "type": "writes_to", "rule": "ast_import_resolved",
 "source": {"kind": "symbol", "id": "app/services.py::save"}, "target": {"kind": "data_store", "id": "db:.:sqlite3"},
 "attributes": {"operations": {"write": 1}, "targets": ["orders"]}, "evidence_ids": ["ev_d710182a67f5717c"]}`, 'real output (kuch fields hataye)'),
    p('Ab section A ka sawaal ek hi file se hal hota hai: `POST /orders` → `post_order` → `create_order` → `save` → `orders` table. Aur har kadam ka saboot khol sakte ho:'),
    code('json', `{"id": "be_a37034497a2f18cc", "artifact": "parsed/call_graph.json", "record_id": "app/services.py::create_order|save#0",
 "file": "app/services.py", "start_line": 10, "end_line": 10, "rule": "same_module", "provenance": "static_resolution", "confidence": 0.95}`, 'evidence["be_a37034497a2f18cc"]'),
    p('Dhyaan do: `requirements.txt` mein `psycopg2-binary` bhi hai par code use nahi karta. Uski entry `"usage_level": "declared"` hai aur uska **koi relationship nahi**. Aur `tests/` mein ek fake table padhi jaati hai — wo data store mein nahi aati, kyunki test ka database architecture ka hissa nahi.'),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Engineering decisions and trade-offs', 'decisions'),
    h3('Central model kyun?'),
    p('Teen consumers × chhe artifacts = bahut saare jodne wale code, jo alag-alag tarah se galat honge. Ek model = ek jagah bug fix. Keemat: ek aur file (is project ke liye 4.2 MB), aur schema badalna ab sabko chhuega.'),
    h3('Builder deterministic kyun, LLM kyun nahi?'),
    p('LLM khaali jagah achhe se bharta hai, aur yahi problem hai: banaya hua relationship asli jaisa dikhega. Deterministic builder ka har output ek rule se aata hai, test ho sakta hai, aur do commits ka diff matlab rakhta hai. `responsibility` bhi generate nahi hoti: package ki docstring ka quote hai, ya `null`.'),
    h3('Evidence zaroori kyun?'),
    p('`evidence_ids` par `min_length=1` hai. Yaani bina evidence ke relationship **ban hi nahi sakta**. "Baad mein evidence jod denge" kabhi nahi hota.'),
    h3('Confidence probability kyun nahi?'),
    p('0.95 ka matlab "95% baar sahi" nahi hai. Ye haath se chuna hua order hai: import se trace hua evidence, sirf shape match se zyaada strong. Probability kehne ke liye hazaaron labelled examples par calibrate karna padega; wo humne nahi kiya.'),
    h3('Kuch cheezein unknown kyun rehti hain?'),
    p('`requests.get(url)` mein `url` run time par aata hai. Static analysis ke paas jawab **hai hi nahi**. Frontend `/api/orders` call karta hai aur backend wahi route serve karta hai — lagta hai juda hai, par code ye kahin nahi kehta, isliye link nahi banaya.'),
    h3('Same naam = same cheez? Nahi.'),
    callout('danger', 'Real bug jo review mein mila', 'Phase 1B ka aakhri rule hai: "poore repo mein is naam ka ek hi function hai toh wahi hoga". Is project par iska matlab nikla ki TypeScript ka `console.warn(...)` **Python** ke `RepoContext.warn` ko call karta hai! Blueprint ab aisa link tabhi maanta hai jab caller ki file us file ko import karti ho. Is repo mein 34 aise calls reject hue, aur ginti `name_only_rejected` mein dikhti hai.'),
    h3('Snapshot identity kyun?'),
    p('"`save` line 6 par INSERT karta hai" — kis version ki line 6? Bina commit SHA ke evidence ka pata hi adhoora hai. Pinned snapshot ke saath koi bhi wahi commit khol kar check kar sakta hai. Isliye `reproducible: true` sirf pinned ke liye hai.'),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Testing and validation', 'testing'),
    callout('info', 'Phase 4 ke baad update', 'Schema ab **version 2** hai: har symbol par `unresolved_calls` (naam, reason, line) aur `library_calls`. Request-flow view ko batana tha ki raasta kahan aur kyun ruka. Neeche ke numbers Phase 3 ke waqt ke hain.'),
    callout('success', 'Actual results (2026-12-14)', '`tests/test_phase3_blueprint.py`: **113 passed**. Safe full suite: **565 passed, 9 deselected, 0 failed**.'),
    table(['Kya test hua', 'Kaise'],
      ['5 golden blueprints', 'Simple app, async worker, monorepo, library, messy repo. **Poori** expectation run se pehle haath se likhi; extra cheez bhi fail hai'],
      ['Snapshot race', 'Nakli GitHub jisme branch theek resolve ke baad aage badh jaati hai. Saari files phir bhi purane commit ki'],
      ['Validator', '21 tarah se blueprint todna; har tarah pakdi jaani chahiye'],
      ['Determinism', 'Do builds, ulti file order, alag `PYTHONHASHSEED` wale teen alag process → same hash'],
      ['Missing inputs', 'Optional gaayab → `partial`; required gaayab ya galat version → error'],
      ['Secrets', 'Redis, PostgreSQL, env aur token ke nakli secrets; output mein ek bhi nahi'],
    ),
    h3('Golden ka first run'),
    p('5 mein se 4 pehli baar mein match. Paanchve mein ek label alag tha: maine likha tha ki `main()` handler hoga, par use koi call nahi karta aur Phase 1B sirf hint deta hai. Label galat tha, use theek kiya. **Yaad rakho**: fixtures aur builder dono ek hi insaan ke likhe hain, toh ye real-world accuracy nahi hai.'),
    h3('Independent check — asli seekh yahan hai'),
    p('Ek alag chhota script likha jo hamara koi code import nahi karta: sirf Python ka `ast` aur file paths. Phir dono ke jawab milaye:'),
    table(['Repo', 'Imports (dono mein / script / blueprint)', 'Base classes'],
      ['is project', '515 / 515 / 515', '61 / 61 / 62'],
      ['`chromadb`', '616 / 616 / 616', '168 / 168 / 177'],
      ['`langchain_community`', '1838 / 1838 / 1838', '298 / 298 / 305'],
    ),
    p('Blueprint ne kuch miss nahi kiya. Jo extra base classes padhe, wo sahi the (`module.Class` jaise roop jo simple script nahi samajhta).'),
    callout('warn', 'Par pehle run mein langchain 1857 tha, 1838 nahi', 'Wo 19 extra imports **galat** the: `import redis` (library) ko package ki apni `redis.py` se joda gaya tha. Kaaran: ingestion khaali files download nahi karti, aur zyaadatar `__init__.py` khaali hoti hain. Toh resolver ko pata hi nahi tha ki wo folder ek package hai. Ab ye jaankari Git tree se aati hai. Validator ise kabhi nahi pakadta: reference valid tha, matlab galat tha.'),
    h3('Live GitHub par'),
    p('`pallets/itsdangerous` do baar ingest kiya: 21 mein se 21 files commit SHA se maangi gayi aur verify hui, SHA `git ls-remote` se match, aur dono baar same `content_hash`.'),
    h3('Performance'),
    table(['Repo', 'Files', 'Parse se blueprint tak', 'Sirf blueprint (load + build)', 'Size'],
      ['is project', '219', '28 s', '0.9 s', '4.2 MB'],
      ['`chromadb`', '175', '20 s', '1.1 s', '4.1 MB'],
      ['`langchain_community`', '1,154', '76 s', '3.6 s', '12.4 MB'],
    ),
    h3('Limitations'),
    ul(
      'Files ke paar call aur class resolution sirf Python mein. TypeScript `@/alias` imports unresolved hain.',
      'Is project mein 7,579 mein se 4,899 calls unresolved hain (zyaadatar receiver ka type pata nahi). Blueprint `complete` hai, phir bhi. Ye do alag baatein hain.',
      'Frontend aur backend ke beech HTTP link nahi banta.',
      'Data store = client library ka use, asli server nahi.',
      'Next.js jaise framework jo khud mount karte hain, unka component `unknown` rehta hai.',
      'Story aur RAG blueprint ko abhi **use nahi karte**. Diagrams Phase 4 se karte hain.',
    ),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'Hamare analysis stages alag-alag JSON files banate the aur koi unhe jodta nahi tha. Maine RepoBlueprint banaya: ek versioned Pydantic model jisme components, entry points, data stores aur typed relationships hain. Har relationship ko evidence dena zaroori hai, evidence commit SHA tak jaata hai, aur same commit se hamesha same output banta hai. Koi LLM nahi.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'Kaam teen hisson mein tha. Pehla, ingestion: branch ko ek baar commit mein resolve karke sab kuch usi SHA se laana, aur har file ka Git blob hash verify karna. Doosra, builder: wo purane artifacts ko check karke load karta hai, manifests aur directories se component boundaries nikaalta hai, aur Phase 1B symbols ko Phase 2 findings se jodta hai. Phase 2 ke IDs waise hi rehte hain; baaki facts ko alag prefix wale IDs milte hain. Teesra, validator: wo disk se artifacts dobara padh kar har reference check karta hai, aur file atomically likhi jaati hai. Sabse kaam ki cheez ek independent checker nikla, jisne khaali __init__.py wala bug pakda jise saare tests miss kar gaye the.'),
    h3('Deep technical explanation'),
    p('`load_sources` har artifact ko `ok/missing/unreadable/incompatible` mein baantta hai; evidence tabhi maani jaati hai jab uska (path, blob SHA) fingerprint aur commit manifest se match kare. `find_boundaries` pure function hai: paths aur evidence andar, boundaries bahar. Relationship ID = hash(type, source, target, candidates, variant), isliye `relate` idempotent hai aur evidence merge karta hai. Resolution aur target ka rishta schema mein hai: `established`/`inferred` ko exactly ek target chahiye, `ambiguous` ko kam se kam do candidates aur koi target nahi. Yaani ambiguous ko chupke se resolved banana **type error** hai. `content_hash` se generation time, ingestion time, ref ka naam aur digests bahar hain; digests alag se staleness pakadte hain. Name-only call matches ke liye visibility check hai: caller ki file → imported files, plus Go/Java mein same package.'),
    h3('Interview questions'),
    qa(
      { level: 'basic', q: 'Canonical data model kya hota hai, aur yahan kyun chahiye tha?', a: 'Ek cheez ka ek official roop, jise sab consumers use karein. Yahan chhe artifacts ka format alag tha. Bina central model ke diagram, story aur RAG teeno apna jodne ka logic likhte aur teeno ke jawab alag hote.' },
      { level: 'basic', q: 'Pydantic kya deta hai jo plain dict nahi deta?', a: 'Types, allowed values aur rules ek jagah, aur data bante hi check. Galat field, 1.5 confidence, ya bina evidence ka relationship wahin error deta hai jahan bana, na ki teen stage baad. Dict mein `resloution` likh do toh kisi ko pata nahi chalega.' },
      { level: 'basic', q: 'Provenance aur confidence mein farq?', a: 'Provenance batata hai baat kahan se aayi (artifact, record, file, line, rule, commit). Confidence batata hai wo evidence kitna strong hai. Provenance check kiya ja sakta hai; confidence ek ordering hai.' },
      { level: 'basic', q: 'UUID kyun nahi use kiye?', a: 'Har run mein naye UUID bante, toh do runs compare hi nahi ho sakte aur baahar se kisi ID ko refer nahi kar sakte. Content se bana ID same cheez ke liye same rehta hai.' },
      { level: 'intermediate', q: 'Schema validation ke baad alag reference validator kyun?', a: 'Schema ek object ki shape dekhta hai. "Ye symbol call graph mein hai?" uske bas ka nahi, kyunki jawab doosri file mein hai. Aur validator builder ki memory nahi, disk padhta hai, warna builder ka bug dono jagah same hota aur dikhta nahi.' },
      { level: 'intermediate', q: 'Determinism kaise ensure aur test kiya?', a: 'Content-based IDs, har list sorted, ID mein time ya line number nahi. Test: same repo do baar; files ulti order mein; aur alag `PYTHONHASHSEED` wale alag processes. Aakhri zaroori hai, kyunki ek process ke andar set ka order same rehta hai aur bug chhup jaata hai.' },
      { level: 'intermediate', q: 'Content hash se timestamps kyun nikale?', a: 'Sawaal hai "analysis badla kya?". Subah aur shaam same commit ka result same hai. Time andar hota toh hash hamesha badalta aur change detection bekaar ho jaata.' },
      { level: 'intermediate', q: 'Ambiguous relationship ko kaise represent kiya?', a: '`target: null`, aur `candidates` mein kam se kam do. Schema ka validator iske ulta kuch banne hi nahi deta. Consumer ko candidates dikhte hain, par koi ek chuna hua nahi milta.' },
      { level: 'intermediate', q: 'Component boundaries kaise decide ki?', a: 'Sirf likhe hue kaaran se: manifest, Compose build context, requirements/Dockerfile, ya project ke andar source wali pehli directories. Har component par `boundary_rule` aur evidence hai. Folder dekh kar "microservice" kabhi nahi bolte.' },
      { level: 'intermediate', q: 'Commit pin karne se kaunsi race condition hati?', a: 'File list branch se li, phir files branch se. Beech mein push hua toh do commits ka mix. Ab branch ek baar resolve hoti hai aur uske baad sirf SHA. Test mein nakli server branch ko theek usi pal aage badhata hai.' },
      { level: 'intermediate', q: 'Purane repos mein aaj ka commit SHA kyun nahi daal diya?', a: 'Wo jhooth hota. Files pehle aayi thi; branch tab se badal sakti hai. Galat provenance, missing provenance se bura hai, kyunki log us par bharosa karte hain. Isliye `legacy_unpinned` aur re-ingest.' },
      { level: 'intermediate', q: 'Atomic write kyun, aur kaise?', a: 'Same folder mein temp file, fsync, phir `os.replace`. Same folder isliye ki rename same filesystem par hi atomic hota hai. Crash par purani file bachi rehti hai.' },
      { level: 'intermediate', q: 'Ek artifact missing ho toh kya karte ho?', a: 'Pehle puchho: iske bina kuch sach bacha hai? Call graph ke bina symbols nahi, toh error. Evidence ke bina calls aur imports sach hain, toh `partial` aur reason. Databases ki list khaali hogi, par reader ko pata hoga ki khaali kyun hai.' },
      { level: 'follow-up', q: 'Validator pass hai. Toh blueprint sahi hai?', a: 'Nahi. Validator sirf references sahi hone ka saboot hai. `import redis` → apni `redis.py` wala link poori tarah valid tha aur galat tha. Matlab check karne ke liye independent implementation, golden fixtures aur haath se review chahiye.' },
      { level: 'follow-up', q: '65% calls unresolved hain aur status "complete" hai. Ye dhokha nahi?', a: 'Dono number saath mein report hote hain. `complete` ka matlab "har stage chala" hai. Dono ko ek score mein milate toh pata hi nahi chalta ki tool fail hua ya code dynamic hai.' },
      { level: 'follow-up', q: 'Component summary LLM se kyun nahi likhwayi?', a: 'Wo is layer mein fact jaisi dikhti. LLM baad mein isi data ko samjhayega (Phase 5), IDs cite karke. Facts aur explanation ko alag layers mein rakhna hi design ka point hai.' },
      { level: 'follow-up', q: 'Graph database (Neo4j) kyun nahi?', a: 'Abhi ek repo ka poora blueprint 0.3–12 MB hai aur memory mein aa jaata hai. JSON file diff, version aur test karna aasan hai, aur naya server nahi chahiye. Kai repos ke beech queries chahiye hon tab sochenge.' },
      { level: 'follow-up', q: 'Do consumers ko alag schema versions chahiye hon toh?', a: 'Loader abhi sirf ek version padhta hai, aur file dobara banana sasta hai (is project par ek second se kam). Isliye migration code ke bajaye rebuild. Bahar ke log ise store karne lagein tab migration ya do versions ka support likhna padega.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ (Phase 3 ke waqt) "Stories ab blueprint se banti hain" — tab nahi. **Phase 5 ke baad:** story blueprint ke facts se banti hai; chat (RAG) ab bhi nahi.',
      '❌ "Golden tests pass, toh accuracy 100%" — paanch chhote, apne likhe fixtures.',
      '❌ "Confidence 0.95 = 95% sahi" — calibrated nahi hai.',
      '❌ "Microservices detect karta hai" — jaan-bujh kar nahi karta.',
      '❌ "Batata hai production mein kya chalta hai" — infrastructure `configured` hai, `runtime: not_observed`.',
      '❌ "App production-secure hai" — repo delete endpoint (auth aur path check nahi) aur browser mein Groq key, dono abhi khule hain.',
      '✅ Sach: versioned, validated, deterministic model; har relationship ke saath evidence; commit par pinned; unknown ko unknown kehta hai.',
    ),

    // ───────────────────────────── Quiz ─────────────────────────────
    h2('Self-assessment quiz', 'quiz'),
    quiz(
      { q: '`ev_` aur `be_` IDs mein kya farq hai?', a: '`ev_` = Phase 2 ka finding, ID bina badle. `be_` = kisi aur artifact ka record (call edge, import, entry point…). Schema dono ko mix karne nahi deta.' },
      { q: '`repository_evidence.json` delete karke blueprint banaya. Kya hoga?', a: '`status: "partial"`, reason ke saath. Symbols, calls, imports rahenge; data stores, routes, external services khaali.' },
      { q: 'Repo mein `auth/` aur `billing/` folders hain. Do microservices?', a: 'Nahi. Dono `module_group`. Alag manifest ya Compose build hota toh alag project hote, phir bhi "microservice" nahi kehte.' },
      { q: 'Ek relationship `ambiguous` hai. `target` mein kya hoga?', a: '`null`. `candidates` mein kam se kam do entries.' },
      { q: 'Manifest mein `commit_sha` nahi hai. Kya GitHub se aaj ka SHA laakar likh dein?', a: 'Nahi. Purani files us commit ki hain, iska koi saboot nahi. `legacy_unpinned` rehne do aur dobara ingest karo.' },
      { q: 'File ke upar ek comment joda. Kaunse IDs badlenge?', a: 'Relationship aur entry point IDs nahi badlenge (line number unme nahi hai). `content_hash` badlega, kyunki lines aur blob SHA badle.' },
      { q: 'Determinism test mein `PYTHONHASHSEED` kyun badla?', a: 'Python har process mein string hash ka seed badalta hai, jisse set ka order badalta hai. Ek hi process mein test karte toh ye bug kabhi nahi dikhta.' },
      { q: 'Validator aur golden tests dono pass the, phir bhi `import redis` galat tha. Kisne pakda?', a: 'Ek independent script ne, jo hamara code use nahi karta, kisi aur ke repo par. Same galat soch se likhe do checks ek hi jagah andhe hote hain.' },
    ),
  ],
};
