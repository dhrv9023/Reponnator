import type { Page } from '../types';
import { callout, code, h2, h3, ol, p, qa, quiz, table, ul } from '../h';

export const phase4: Page = {
  slug: 'phase-4',
  nav: 'Phase 4 · Architecture views',
  title: 'Phase 4 — Architecture Reconstruction and Interactive Visualization',
  status: 'implemented',
  summary: 'RepoBlueprint se chaar interactive diagrams: components, system context, request flow, deployment. Har box aur arrow ke peeche evidence, aur jo pata nahi wo alag list mein.',
  requires: ['phase-3'],
  syncedWith: '2026-12-17',
  blocks: [
    // ───────────────────────────── A ─────────────────────────────
    h2('A. The problem', 'intro'),
    p('Phase 3 ke baad hamare paas ek 4 MB ki JSON file hai jisme sab sach likha hai. Par koi insaan 4 MB JSON padh kar project nahi samajhta. Use **picture** chahiye.'),
    h3('Ek hi picture kaafi kyun nahi?'),
    p('Ek ghar socho. Plumber ko paani ka naksha chahiye, electrician ko wiring ka, aur kharidne wale ko kamron ka. Ghar ek hai, sawaal alag hain. Software mein bhi:'),
    table(['Sawaal', 'View'],
      ['Code kin hisson mein bata hai, kaun kis par depend karta hai?', '**Components**'],
      ['Ye app bahar kis-kis se baat karti hai?', '**System context**'],
      ['`POST /orders` aane par kya-kya ho sakta hai?', '**Request flow**'],
      ['Docker, Kubernetes aur CI kya set karte hain?', '**Deployment**'],
    ),
    h3('Call graph kaafi kyun nahi?'),
    p('Is project ke call graph mein 2,200 se zyaada symbols hain. Sabko ek saath draw karo toh maggi ka bowl dikhega. Aur call graph ko ye pata hi nahi ki `sqlite3.connect` ek database hai ya `requests.post` ek bahar ki company. Wo sirf "function ne function ko bulaya" jaanta hai.'),
    callout('warn', 'Core principle', '**Diagram kuch chhupa sakta hai, par batakar. Kuch jod nahi sakta.** Sundar par galat arrow se achha hai ki arrow ho hi nahi.'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Concepts from scratch', 'concepts'),
    h3('Software architecture'),
    p('Wo bade faisle jinhe baad mein badalna mehnga padta hai: system ke hisse kaunse hain, unki zimmedari kya hai, aur wo kaise baat karte hain.'),
    h3('Component architecture'),
    p('Code ko samajhdaari se bade tukdon mein dekhna. 149 files ki jagah 14 packages. Har tukda = **component**.'),
    h3('System context'),
    p('Zoom out karke poori app ko ek box maan lo, aur dekho aas-paas kya hai: databases, external APIs, queues, incoming requests.'),
    h3('Request flow aur data flow'),
    p('**Request flow**: ek request kis function se kis function tak jaati hai. **Data flow**: data aakhir mein kahan pahunchta hai (kaunsi table, kaunsi API).'),
    h3('Deployment architecture'),
    p('Code kahan aur kaise chalne ke liye **configure** hai: images, services, ports, networks. "Configured" aur "chal raha hai" alag baatein hain.'),
    h3('Nodes, edges, graph'),
    p('**Node** = box. **Edge** = arrow. Dono milkar **graph**. Arrow ki direction ka matlab hota hai: `orders → billing` yaani orders, billing par depend karta hai, ulta nahi.'),
    h3('Graph aggregation'),
    p('Bahut saare chhote arrows ko ek bade arrow mein samet-na. `api` ki 4 files `ingestion` ki files ko import karti hain → ek arrow, jis par likha hai "imports 4". Khatra: sametne mein jaankari kho sakti hai. Isliye hum har arrow ke **parts** rakhte hain.'),
    h3('Provenance'),
    p('"Ye arrow kyun hai?" ka jawab: kaunsi file, kaunsi line, kaunsa rule, kaunsa commit. Hamare UI mein arrow par click karo aur asli code line dikh jaati hai.'),
    h3('Static flow vs runtime flow'),
    p('**Static**: code padh kar pata chala ki `place_order` ke andar `charge()` likha hai. **Runtime**: app chalayi aur dekha ki `charge()` sach mein chala. Beech mein `if` ho sakta hai, exception aa sakta hai. Recipe padhna aur khaana banna, do alag cheezein hain.'),
    h3('Established vs inferred'),
    p('**Established**: language ke rule se pakka (import likha hai). **Inferred**: samajhdaari wala andaaza (variable ek hi constructor se bana, toh uska type wahi hoga). Dono upyogi hain, par dono ek jaise nahi dikhne chahiye.'),
    h3('Graph rendering aur layered layout'),
    p('Boxes ko kahan rakhein? **Layered layout**: jo dusron ko use karta hai wo upar, jise use kiya jaata hai wo neeche. Isse zyaadatar arrows ek hi disha mein jaate hain aur aankh aaram se follow karti hai.'),
    h3('Progressive expansion'),
    p('Google Maps jaisa: pehle desh, zoom karo toh sheher, phir gali. Pehle 3 boxes dikhao; jisme interest ho use kholo.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Full implementation architecture', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Asli pipeline. Har kadam pichhle kadam ke output ko hi padhta hai.',
      nodes: [
        { title: 'RepoBlueprint', sub: 'Phase 3, validated' }, { title: 'View Builder', sub: 'architecture/*_view.py' }, { title: 'View Model', sub: 'nodes, edges, evidence', tone: 'good' },
        { title: 'Backend API', sub: 'GET /api/architecture' }, { title: 'React UI', sub: 'src/architecture/' }, { title: 'Interactive Diagram', sub: 'SVG' },
      ],
    } },
    table(['File', 'Zimmedari'],
      ['`architecture/models.py`', 'View ka contract: Node, Edge, Part, Uncertainty, Meta'],
      ['`architecture/support.py`', '`Index` (blueprint par lookups), `Canvas` (edge banane ki ek hi jagah), source links'],
      ['`architecture/component_view.py`, `context_view.py`, `flow_view.py`, `deployment_view.py`', 'Chaar builders. Pure functions: blueprint andar, view bahar'],
      ['`architecture/integrity.py`', 'Har view ko blueprint se milana; jhooth mile toh view reject'],
      ['`architecture/registry.py`', 'Cache, search, evidence pages, code excerpt'],
      ['`api/routers/architecture.py`', 'HTTP, repo key validation, errors'],
      ['`src/architecture/layout.ts`', 'Boxes ki jagah, arrows ke raaste, labels'],
      ['`src/architecture/Canvas.tsx`, `DetailsPanel.tsx`, `Rail.tsx`, `SearchBox.tsx`', 'Drawing, evidence panel, filters aur legend, search'],
    ),
    p('**Frontend blueprint ko samajhta hi nahi.** Use sirf taiyaar nodes aur arrows milte hain. Isse "browser ne apni taraf se kuch jod diya" wali galti ho hi nahi sakti, aur saare rules Python mein test hote hain.'),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Actual code walkthrough', 'code'),
    h3('1. File ko uske box tak pahunchana'),
    p('Sab relationships files aur functions ke beech hain. Screen par shayad sirf package dikh raha hai. `Placement.file` batata hai ki abhi is file ki jagah kaunsa box dikh raha hai:'),
    code('python', `def component(self, cid):
    for c in self.ix.chain(cid):        # root se andar ki taraf
        if c not in self.expanded:
            return c                    # pehla band dabba hi dikh raha hai
    return cid`, 'architecture/component_view.py, Placement'),
    p('Phir har relationship ke dono ends ko unke box se badal do. Dono ek hi box mein aaye? Toh andar ki baat hai, draw mat karo.'),
    h3('2. Edge banane ki ek hi jagah'),
    code('python', `def connect(self, source, target, type_, resolution, rule, confidence, evidence, ...):
    if resolution not in ("established", "inferred"):
        raise ArchitectureError(f"a {resolution} reference cannot be drawn as an edge")
    e = self.edges.setdefault((source, target), {...})
    e["parts"][(type_, resolution, rule)] += 1
    e["evidence"].update(evidence)`, 'architecture/support.py, Canvas (shortened)'),
    p('Ambiguous reference se arrow banana **error** hai, chahe koi bhi builder koshish kare. Aur aakhir mein: `states` mein dono hain toh `mixed`, warna wahi ek. **Das inferred milkar bhi established nahi bante.**'),
    h3('3. Flow: kya dikhana hai'),
    ol(
      'Handler se shuru karke saare reachable functions dhoondho (breadth-first).',
      'Ulta chalo: kaunse functions kisi database, API ya queue tak pahunchte hain? (`_towards_systems`)',
      'Wahi dikhao, plus handler ke seedhe calls. Baaki function par "3 more" likh do; kholne par aayenge.',
    ),
    p('Isi project par command-line entry se 200+ functions reachable hain. Is rule se 26 nodes dikhte hain aur kahani samajh aati hai.'),
    h3('4. Rasta kahan khatam hota hai'),
    p('`body.audit.track()` mein `body` ka type pata nahi. Pehle blueprint sirf poore repo ki ginti rakhta tha, "4,899 unresolved". Flow ko **kis function mein, kaunsi line par, kyun** chahiye tha. Isliye blueprint **schema 2** hua: `Symbol.unresolved_calls`. Ye relationships nahi hain, kyunki inka target pata hi nahi.'),
    h3('5. Integrity check'),
    code('python', `elif r.resolution in ("ambiguous", "unresolved"):
    bad.append(f"edge {e.id}: drawn from the {r.resolution} relationship {i}")
elif r.resolution == "inferred" and e.resolution == "established":
    bad.append(f"edge {e.id}: hides that {i} is inferred")`, 'architecture/integrity.py'),
    p('Ye **har request par** chalta hai, sirf tests mein nahi. Aur builders ke helper functions use nahi karta, warna ek hi bug dono jagah chhup jaata.'),
    h3('6. Source link'),
    code('python', `if snap.pinned and file in self.files and _GITHUB.match(snap.url):
    url = f"{snap.url}/blob/{snap.commit_sha}/{quote(file)}{lines}"`, 'architecture/support.py, Index.link'),
    p('`/blob/main/` kabhi nahi. `main` kal badal jaayega aur line 42 par kuch aur hoga.'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Practical examples', 'examples'),
    p('Pehle teen examples `tests/architecture_fixtures.py` ke `SHOP` fixture ka **asli output** hain. FastAPI → orders → SQLite aur ek payment API.'),
    h3('Components'),
    code('text', `api      → orders                    calls 2 · imports            established
orders   → billing                   calls · imports              established
orders   → SQLite                    connects 3 · reads · writes  established
billing  → api.pay.example.com       requests                     established`, 'real output, test fixture'),
    h3('System context'),
    code('text', `Incoming HTTP (2 routes · caller not known) → shop
shop → SQLite
shop → api.pay.example.com`, 'real output, test fixture'),
    p('Dekho: "User" ya "Browser" ka box nahi hai. Code mein kahin nahi likha ki request kaun bhejta hai.'),
    h3('Request flow'),
    code('text', `POST /orders → create → place_order ─→ Store.__init__ → SQLite
                                    ┄→ Store.save     → SQLite      (inferred: store = Store())
                                    ─→ charge         → api.pay.example.com

Not established:  body.audit.track(): the type of the object it is called on is not known statically.  service.py:13
Not drawn:        1 more reachable function (validate)`, 'real output, test fixture (arrows haath se draw kiye)'),
    h3('Deployment'),
    code('text', `Compose service web → Docker build stage stage-1   built from
Compose service web → Compose service db           depends on
Compose service db  → Compose volume data          mounts
Ingress edge → Service web → Deployment web        connects

Not established:  web names 'ghost', which no configuration file of the repository defines`, 'real output, DEPLOY fixture'),
    h3('Asli repository par'),
    table(['Repo', 'Default component view', 'Kya dikha'],
      ['CodeAutopsy khud', '9 nodes, 7 arrows', 'backend, frontend, 3 data stores, Groq, GitHub raw, localhost'],
      ['`langchain_community` (1,154 files)', '38 nodes, 103 arrows', '27 packages; 43 external services ek node mein, kholne par alag'],
    ),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Engineering decisions and trade-offs', 'decisions'),
    h3('RepoBlueprint hi source of truth kyun?'),
    p('Purana diagram seedha `call_graph.json` padhta tha, jisme TypeScript ka `console.warn` Python ke `warn` method se juda hua hai. Blueprint aise links reject kar chuka hai. Ek hi jagah safai, sab views saaf.'),
    h3('Blueprint na mile toh?'),
    p('API **409** deta hai aur UI "Rebuild the analysis" button dikhata hai. Chupchaap purana diagram dikhana aasan tha, par user ko kabhi pata nahi chalta ki wo unverified cheez dekh raha hai.'),
    h3('Aggregation server par kyun?'),
    p('Browser mein karte toh expand turant hota. Server par har expand ek request hai (is project par 0.1 second se kam). Badle mein: rules ek jagah, Python tests, aur integrity check har state par.'),
    h3('Mermaid ya React Flow kyun nahi?'),
    p('Pehle dekha ki kya hai: frontend mein Mermaid library thi hi nahi, purana workspace Mermaid **text** se regex se arrows nikaalta tha. Mermaid mein label bhi syntax hota hai, toh `"]; click A` jaisa naam injection ban sakta hai. React SVG text sirf text hai. Keemat: ~400 line ka apna layout code.'),
    h3('Arrow box ke peeche se gaya — aur jhooth bol gaya'),
    callout('danger', 'Screenshot dekhne se mila bug', 'Saare tests pass the. Data bilkul sahi tha. Par picture mein backend se SQLite jaane wala arrow **frontend box ke peeche se** nikal raha tha, aur lag raha tha ki frontend database use karta hai. Data sahi hona kaafi nahi; jo dikhta hai wo bhi sahi hona chahiye. Ab arrows paraye boxes ke bagal se jaate hain, aur browser test ye ginta hai: 9 views, 0 galat.'),
    h3('Percent kyun nahi dikhate?'),
    p('0.95 ko "95%" likhte hi log samjhenge 100 mein 95 baar sahi. Wo humne kabhi measure nahi kiya. Isliye shabd: "Strong source evidence", "Supported inference".'),
    h3('Static analysis se kya kabhi pata nahi chalega'),
    ul('`if` ki kaunsi branch chali, aur kitni baar.', 'Config ya user input se bana URL ya table.', 'Dependency injection se run time par aaya object.', 'Kaunsa container sach mein chal raha hai.', 'Request kisne bheji.'),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Testing and results', 'testing'),
    callout('success', 'Actual results (2026-12-17)', '`tests/test_phase4_architecture.py`: **107 passed**. Safe full suite: **674 passed, 9 deselected, 0 failed**. Browser: **108 of 108** checks, asli API ke saath headless Chrome mein.'),
    table(['Kya test hua', 'Kaise'],
      ['8 labelled diagrams', 'Har node aur arrow pehle se likha. Nodes 44/44, arrows 36/36, state 36/36'],
      ['Integrity', '7 repos × saare views × saari expansion states; assertions stored JSON ke khilaaf'],
      ['Todna', '14 tarah se view kharab kiya, har baar pakda gaya'],
      ['Determinism', 'Ulti file order, alag hash seeds, alag processes → same JSON'],
      ['Hostile labels', '`<script>`, `"]; click A`, RTL override, 5,000 characters → sirf text'],
      ['Browser', 'Pan, zoom, filters, keyboard, search, back button, dono themes, 390 px, backend band'],
    ),
    h3('First run ki imaandaar kahani'),
    p('Arrows 36/36 pehli baar mein. Nodes 45 mein 44, aur 2 frames ke naam alag. Teeno jagah **mera label galat tha**, code nahi. Par yaad rakho: labels aur code dono maine likhe, toh ye real-world accuracy nahi hai.'),
    h3('Independent check'),
    p('Alag script, sirf `ast` aur paths: packages ke beech import arrows. Is project par 48/48, `langchain_community` par 60/60, aur har arrow ke andar file pairs ki ginti bhi same.'),
    h3('Speed'),
    table(['', 'Is project par', '`langchain_community`'],
      ['Components view (API)', '0.07 s', '0.74 s'],
      ['Pehli baar blueprint load', '0.3 s', '0.9 s'],
      ['Browser mein dikhne tak', '—', '2.0 s'],
    ),
    h3('Limitations'),
    ul(
      'Is project mein 64% calls ka target pata nahi. Isliye flows jaldi ruk jaate hain. Is API ki 21 routes mein se sirf ek (`POST /api/qa`) flow mein kisi system tak pahunchti hai; baaki `job_manager` jaise module-level objects par ruk jaati hain. Component view mein database connection dikhta hai.',
      'Frontend ka `/api/...` call backend route se nahi judta.',
      'Line number aur order sirf Python mein exact hain.',
      '100 se zyaada arrows wala view ghana dikhta hai; ek box select karo toh baaki halka ho jaata hai.',
      'Story aur RAG abhi blueprint ya views use **nahi** karte.',
    ),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'CodeAutopsy ek GitHub repo ko static analysis se samajhta hai. Maine uske verified model se chaar interactive diagrams banaye: components, system context, request flow, deployment. Har arrow par click karo toh exact commit ki line dikhti hai. Pakki baat solid line, andaaza dashed, aur jo pata nahi wo arrow nahi, alag list hai.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'Har view ek pure function hai: validated blueprint andar, nodes aur edges bahar. Component view mein user jo kholta hai uske hisaab se file-level relationships visible boxes tak uthaye jaate hain, aur har arrow apne parts rakhta hai: kitne imports, kitne calls, kaunse inferred. Flow view entry point se graph par chalta hai aur sirf wo raaste dikhata hai jo database, API ya queue tak jaate hain. Har response se pehle ek integrity check view ko blueprint se milata hai. Frontend mein apna layered layout hai, koi nayi dependency nahi. Sabse kaam ki seekh: data sahi hone par bhi drawing jhooth bol sakti hai, isliye arrows ko boxes ke bagal se route kiya aur use test bhi kiya.'),
    h3('Deep system design walkthrough'),
    p('**Contract:** `View` Pydantic model, `extra="forbid"`. **Aggregation:** `(visible source, visible target)` par group, `parts` key = (type, resolution, rule); edge state parts se nikalti hai. **Placement:** component chain mein pehla non-expanded ancestor; O(depth) per file. **Flow:** bounded BFS (3,000), phir sinks se reverse reachability, phir visible selection (45 + kholne par 15). **Consistency:** cache key = blueprint content hash + view version + params, toh stale answer ho hi nahi sakta; blueprint cache key mein saare artifacts ka mtime aur size. **Payload:** har item ke 8 evidence + total; baaki page karke. **Layout:** innermost group pehle, DFS se cycle todna, longest-path layering, long edges ke liye dummy nodes, barycentre ordering, phir obstacle detours; down aur right dono compute karke bada dikhne wala chuna. **Security:** repo key regex + resolved parent check, code excerpt sirf evidence ID se, labels sirf React text.'),
    h3('Interview questions'),
    qa(
      { level: 'basic', q: 'Chaar views kyun, ek bada diagram kyun nahi?', a: 'Har view ek sawaal ka jawab hai. Ek diagram mein packages, functions, containers aur routes saath daaloge toh level mix ho jaate hain aur koi sawaal theek se jawab nahi milta. Data ek hi hai (blueprint), projection chaar.' },
      { level: 'basic', q: 'Static flow aur distributed trace mein kya farq hai?', a: 'Static flow code mein likhe calls dikhata hai: kya **ho sakta** hai. Trace (jaise OpenTelemetry) dikhata hai kya **hua**, kitni der laga, kis order mein. Static ke liye app chalani nahi padti aur saari branches dikhti hain; trace ke liye instrumentation aur traffic chahiye.' },
      { level: 'basic', q: 'Edge aggregation mein information loss kaise roka?', a: 'Arrow ek hai par `parts` mein har (type, resolution, rule) ki ginti hai, aur saare evidence IDs saath hain. User arrow se wapas har line tak ja sakta hai. Test check karta hai ki expand karne par evidence same rahe.' },
      { level: 'basic', q: 'Solid, dash-dot aur dashed ka matlab?', a: 'Solid: saare facts established. Dash-dot: kam se kam ek established, kuch inferred. Dashed: sirf inferred. Ambiguous ka koi arrow nahi.' },
      { level: 'intermediate', q: 'Das inferred calls A se B tak hain. Kya ab ye pakka nahi ho gaya?', a: 'Nahi. Dason ek hi heuristic se aaye ho sakte hain; agar wo andaaza galat hai toh dason saath mein galat hain. Independent evidence hona chahiye. Isliye ginti badhti hai, state nahi.' },
      { level: 'intermediate', q: '1,154 files ka repo browser mein kaise dikhaya?', a: 'Saari files kabhi bheji hi nahi. Default mein components, ek jaise systems 8 se zyaada ho toh ek node, kholne par 40 files tak, aur baaki ek "more" node mein **apne arrows ke saath**. Kya chhupa hai wo likha hota hai. Response 600 kB, draw hone tak 2 second.' },
      { level: 'intermediate', q: 'Request flow mein kaunse functions dikhane hain, kaise decide kiya?', a: 'Reverse reachability: jin functions se kisi database, API ya queue tak pahunch sakte hain. Plus handler ke direct calls. Baaki function par ginti ke roop mein. Reason: request ka matlab zyaadatar uske side effects mein hota hai.' },
      { level: 'intermediate', q: 'Cycle ho toh layered layout kaise banega?', a: 'DFS mein jo edge kisi open node par wapas jaata hai use sirf layering ke liye ignore karte hain. Arrow phir bhi draw hota hai, bas ulti disha mein dikhta hai. Is repo mein `parsing` aur `blueprint` ek-doosre ko import karte hain, wahan yahi hota hai.' },
      { level: 'intermediate', q: 'Integrity check tests mein tha, phir production mein kyun?', a: 'Tests mere fixtures dekhte hain; user kuch bhi ingest kar sakta hai. Check sasta hai aur jhoothe diagram se error behtar hai. Wo builder ke helpers bhi use nahi karta, taaki ek hi bug dono mein na ho.' },
      { level: 'intermediate', q: 'Cache invalidation kaise sahi hai?', a: 'Key mein content hash hai, time nahi. Repo badla → hash badla → nayi key. Builder ka code badla → `VIEW_VERSION` badhao. Purana answer milne ka raasta hi nahi, aur purani entries LRU se nikal jaati hain.' },
      { level: 'intermediate', q: 'Diagram injection kya hota hai?', a: 'Mermaid jaisi language mein label text aur syntax ek hi string mein hote hain. Repo mein service ka naam `"]; click A "javascript:..."` rakh do toh label syntax ban jaata hai. Hum string banate hi nahi: label React text node hai. Phir bhi control aur RTL characters hataate hain, kyunki wo text ko kuch aur dikha sakte hain.' },
      { level: 'intermediate', q: 'Source code endpoint mein path traversal kaise roka?', a: 'Path parameter hai hi nahi. Client evidence ID bhejta hai (regex se validated), server us ID ki file blueprint se nikaalta hai, aur phir bhi resolved path ko `files/` ke andar check karta hai. Jo blueprint ne cite nahi kiya wo padha nahi ja sakta.' },
      { level: 'intermediate', q: 'Context diagram mein "User" box kyun nahi?', a: 'Route batata hai ki HTTP request aa sakti hai, ye nahi ki kaun bhejega. Wo browser, mobile app ya doosri service ho sakti hai. Isliye "Incoming HTTP · caller not known".' },
      { level: 'follow-up', q: 'Compose mein `postgres` hai aur code mein SQLAlchemy. Jodte kyun nahi?', a: 'Kyunki saboot nahi hai ki code ussi se judta hai. `DATABASE_URL` kahin aur point kar sakta hai. Do nodes rehte hain. Jodna ho toh env variable ki value Compose se trace karni hogi, aur tab bhi wo inferred hoga.' },
      { level: 'follow-up', q: 'Blueprint schema kyun badla, jab bola gaya tha ki bina zaroorat mat badlo?', a: 'Flow view ko batana tha ki raasta kahan aur kyun ruka. Schema 1 mein sirf repo ki total thi. Alternative tha `call_graph.json` padhna, jo mana tha aur sahi mana tha. Do fields jode, version 2 kiya, purani file reject aur rebuild hoti hai.' },
      { level: 'follow-up', q: 'Tests pass the, phir bhi diagram galat dikh raha tha. Kaise pakda, aur ab kaise rokoge?', a: 'Screenshot dekh kar. Unit tests nodes aur edges check karte the, pixels nahi. Ab layout har arrow ke liye ginta hai ki wo kitne paraye boxes ke peeche se guzra, aur browser test 9 views par wo 0 maangta hai.' },
      { level: 'follow-up', q: 'Precision aur recall 100% hai. Interviewer kahe "impossible", toh?', a: 'Main sehmat hoon ki ye real-world number nahi hai. 8 chhote diagrams, labels mere. Isse itna pata chalta hai ki rules sahi implement hue. Bahar ke code par maine sirf import arrows ko independent script se milaya (60/60). Baaki types ke liye third-party ground truth nahi hai.' },
      { level: 'follow-up', q: 'Isko production mein le jaane se pehle kya karoge?', a: 'Do blockers: bina auth wala delete endpoint, aur browser bundle mein Groq key. Phir rate limiting, cache ki size memory ke hisaab se, aur ek large-repo corpus par render time ka budget.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ "Runtime flow dikhata hai" — static reconstruction hai.',
      '❌ "Production architecture dikhata hai" — sirf configuration.',
      '❌ "Microservices detect karta hai".',
      '❌ "100% accurate" — chhote, apne likhe fixtures par.',
      '❌ "AI se diagram banta hai" — LLM hai hi nahi; yahi iski taakat hai.',
      '❌ "Chat bhi isi se chalta hai" — Phase 6, planned. (Story Phase 5 se blueprint ke facts par banti hai.)',
      '✅ Sach: deterministic, evidence-backed, commit-aware diagrams jo apni anjaan cheezein khud batate hain.',
    ),

    // ───────────────────────────── Quiz ─────────────────────────────
    h2('Self-assessment quiz', 'quiz'),
    quiz(
      { q: 'Ek arrow mein 3 established imports aur 2 inferred calls hain. Kaisi line?', a: 'Dash-dot (`mixed`). Details mein dono alag-alag dikhte hain.' },
      { q: '"Inferred" filter band kiya. Upar wale arrow ka kya hoga?', a: 'Rahega, par ab solid: sirf 3 established imports bache.' },
      { q: 'Blueprint file delete ho gayi. UI kya dikhayega?', a: '409 → "The architecture has to be rebuilt" aur rebuild button. Purana diagram nahi.' },
      { q: 'Repo `legacy_unpinned` hai. GitHub links?', a: 'Ek bhi nahi, aur upar warning. Hume pata nahi files kis commit ki hain.' },
      { q: 'Function `validate()` call hota hai par flow mein nahi dikha. Kyun?', a: 'Wo kisi database, API ya queue tak nahi jaata aur handler ka direct call nahi hai. `place_order` par "1 more" likha hai; kholo toh dikhega.' },
      { q: 'Queue ka producer aur worker juda hua hai, par dashed. Kyun?', a: 'Dono mein queue ka naam same literal hai. Pakka saboot nahi ki broker bhi same hai, isliye inferred.' },
      { q: 'Compose mein service `depends_on: [ghost]` hai aur `ghost` kahin nahi. Diagram mein?', a: 'Koi box, koi arrow nahi. "Not established" mein likha aata hai ki `ghost` define nahi hai.' },
      { q: 'Data sahi hote hue bhi diagram galat kaise ho sakta hai?', a: 'Drawing se: arrow paraye box ke peeche se jaaye toh lagta hai wahan juda hai. Isliye drawing ko bhi test karna padta hai.' },
    ),
  ],
};
