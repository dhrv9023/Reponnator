import type { Page } from '../types';
import { callout, code, h2, h3, p, qa, quiz, table, ul } from '../h';

export const phase5: Page = {
  slug: 'phase-5',
  nav: 'Phase 5 · Evidence-backed story',
  title: 'Phase 5 — Evidence-Backed Repponator',
  status: 'implemented',
  summary: 'Story ab facts se banti hai: code facts banata hai, model unse chhote claims likhta hai, har claim do checks se guzarta hai, aur har claim click karke exact commit ki line tak jaata hai.',
  requires: ['phase-3', 'phase-4'],
  syncedWith: '2026-12-20',
  blocks: [
    // ───────────────────────────── A ─────────────────────────────
    h2('A. Story ko dobara kyun banaya', 'intro'),
    p('Purani Repponator story ek LLM call thi. Prompt mein README ko **"ground truth"** bola gaya tha, files ki pehli ~80 lines di jaati thi, aur model se kaha jaata tha: *"batao ye project kyun bana"*. Output mein `origin_story` aur `founding_metaphor` jaise fields the.'),
    p('Nateeja: sundar kahaani, par sach aur kalpana mili hui. Model ek "akela developer 2019 mein..." jaisi origin story bana sakta tha jo kahin likhi hi nahi thi. Frontend mein ek `DEMO_STORY` bhi tha: API fail ho toh ek banawati kahaani dikh jaati thi, aur user ko pata hi nahi chalta tha.'),
    table(['Purani story', 'Problem'],
      ['README = ground truth', 'README galat ho sakta hai. "PostgreSQL use karte hain" likha ho aur code SQLite chalaye.'],
      ['"Kyun bana" poochna', 'Code se intention pata nahi chalta. Model developer ke mann ki baat gadhta hai.'],
      ['Koi evidence ID nahi', 'Kisi line ko check nahi kar sakte.'],
      ['`purpose_confidence` model khud batata tha', 'Apne aap ko number dena, saboot nahi.'],
      ['Fail par demo story', 'Error ki jagah jhooth.'],
    ),
    callout('warn', 'Core principle', '**Pehle facts, phir claims, phir kahaani.** Kabhi bhi pehle kahaani likhwa kar baad mein citation mat chipkao — kuch na kuch "saboot" har vaakya ke liye mil hi jaata hai.'),
    h3('Pehle ek zaroori kaam: test isolation'),
    p('Phase 3 aur 4 mein tests ne do baar asli data badla tha (asli `jobs.db` mein rows, asli repo dobara parse). Story banane se pehle ye band karna tha. Ab tests ek temporary folder mein chalte hain, aur Python ka **audit hook** asli data folder par likhne ki koshish ko *likhne se pehle* rok deta hai.'),

    // ───────────────────────────── B ─────────────────────────────
    h2('B. Concepts from scratch', 'concepts'),
    h3('Grounded generation'),
    p('Model ko sirf wahi bolne do jo diye gaye source mein hai. Jaise exam mein "sirf diye gaye passage se jawab do".'),
    h3('Claim vs narrative'),
    p('**Claim** = ek chhota vaakya jise sahi ya galat bola ja sake: "2 mein se 1 route database tak pahunchta hai". **Narrative** = bahut saare vaakyon ki behti kahaani. Claim check ho sakta hai; narrative nahi. Isliye hum claims banate hain aur unhe sections mein rakhte hain.'),
    h3('Fact sheet'),
    p('Code (model nahi) blueprint se numbered vaakya banata hai: `F01`, `F02`... Har fact ke saath references: blueprint evidence (`ev_`/`be_`), README ki exact lines (`doc_`, sha256 ke saath), ya analysis ki ginti (`an_`). Model ko sirf facts dikhte hain, evidence IDs nahi.'),
    h3('Documented, observed, inferred, not established'),
    table(['Label', 'Matlab', 'Example'],
      ['**Documented**', 'README / docstring / manifest kehta hai', '"README kehta hai ki entries PostgreSQL mein jaati hain"'],
      ['**Observed in source**', 'Static analysis ne code ya config mein dekha', '"Code `sqlite3` client use karta hai"'],
      ['**Inferred**', 'Kai facts se nikala andaaza, "likely" ke saath', '"Flask initialize hona suggest karta hai ki HTTP layer chhota hai"'],
      ['**Not established**', 'Analysis tay nahi kar paaya', '"13 routes ka raasta 209 unresolved calls par ruk jaata hai"'],
    ),
    h3('Hallucination ke prakaar'),
    ul('**Fabricated entity**: aisa naam jo repo mein nahi (MongoDB).', '**Wrong number**: 21 ki jagah 25.', '**Misattribution**: README ki baat ko code ki baat bolna.', '**Intention projection**: "developers ne speed ke liye chuna" — code ye nahi batata.', '**Irrelevant citation**: sahi ID, par fact kisi aur cheez ke baare mein.'),
    h3('Deterministic validation vs model verification'),
    p('**Deterministic (Layer A)**: rules jo har baar same jawab dete hain — ID hai ya nahi, number fact mein hai ya nahi. **Model verification (Layer B)**: doosra model padhta hai ki facts claim ko support karte hain ya nahi. Pehla structure pakadta hai, doosra matlab. Doosra galat bhi ho sakta hai — wo filter hai, proof nahi.'),
    h3('Structured output, bounded retries, timeouts'),
    p('Model se JSON maango, parse karo, shape check karo. Galat ho toh **ek baar** error ke saath dobara poochho. Har call par deewar-ghadi (wall clock) limit. Retry ki ginti aur time dono ki seema — warna ek atka hua provider poori request atka deta hai.'),
    h3('Cache key, versioning, staleness'),
    p('Same input + same prompt + same model = same kaam dobara mat karo. Key = fact sheet ka hash + prompt version + facts version + schema + model. Story ke saath commit aur blueprint hash save hote hain; baad mein blueprint badla toh story **"not current"** dikhti hai.'),
    h3('Module-level instance aur re-export'),
    p('`job_manager = JobManager()` module mein ek baar bana, phir `from api.services import job_manager`. Pehle resolver isse **submodule** samajhta tha (package mein usi naam ki file bhi thi). Ab: package ka re-export pehle, aur instance ka type tabhi jab har binding same constructor ho aur koi function use dobara assign na kare. Nateeja **inferred** hota hai.'),
    h3('Frontend se backend route matching'),
    p('React `fetch("/api/repos/{id}")` karta hai, FastAPI mein `GET /api/repos/{repo_key}` hai. Method aur har path segment milna chahiye, aur sirf **ek** route fit ho. Phir bhi link inferred hai: code address batata hai, ye nahi ki us address par kaunsa process jawab dega.'),

    // ───────────────────────────── C ─────────────────────────────
    h2('C. Architecture', 'architecture'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Har kadam pichhle ke output ko hi padhta hai. Model sirf do jagah aata hai.',
      nodes: [
        { title: 'RepoBlueprint', sub: 'validated, commit-pinned' }, { title: 'Fact sheet', sub: 'story/facts.py · bina model', tone: 'good' },
        { title: 'Sheet check', sub: 'hash, lines, README sha' }, { title: 'Claims', sub: 'model call 1 · fact IDs cite', tone: 'info' },
        { title: 'Layer A', sub: 'deterministic rules', tone: 'good' }, { title: 'Layer B', sub: 'model call 2 · support', tone: 'info' },
        { title: 'Assembly', sub: 'required content, strength' }, { title: 'evidence_story.json', sub: '+ history, cache key' }, { title: 'Story UI', sub: 'claim → evidence → view → line' },
      ] } },
    table(['File', 'Kaam'],
      ['`story/schema.py`', 'Reference, Fact, Claim, Section, Story, StoryEnvelope; versions'],
      ['`story/facts.py`', 'blueprint + README se facts; route reach; discrepancies'],
      ['`story/tech.py`', 'technology names ki chhoti list: README vs code'],
      ['`story/generate.py`', 'claim prompt (version 5.1)'],
      ['`story/llm.py`', 'timeout, JSON parse, ek retry, token record'],
      ['`story/validate.py`', 'Layer A: sheet check + claim rules'],
      ['`story/verify.py`', 'Layer B: support verdicts'],
      ['`story/pipeline.py`', 'run, assembly, facts-only fallback, cache, history, staleness'],
      ['`api/routers/story.py`', 'POST job, GET envelope'],
      ['`architecture/api_links.py`', 'frontend request → backend route (`calls_api`)'],
      ['`tests/conftest.py`', 'temporary data root + audit hook'],
    ),

    h3('Claim-level citations aur provenance'),
    p('**Provenance** matlab "ye baat aayi kahan se". Chain: claim → fact IDs → reference (file, line, commit, ya analysis total) → architecture node ya relationship → source code. Model sirf pehli kadi likhta hai; baaki sab code banata aur check karta hai. Component/symbol ID blueprint mein hona chahiye, aur node/edge link us view mein sach mein draw hona chahiye (`validate.check_links`), warna link hata diya jaata hai.'),
    table(['Claim (misleading README fixture)', 'Result'],
      ['"The code stores its entries in PostgreSQL."', 'Reject: PostgreSQL kisi cited fact mein nahi'],
      ['"The code caches balances in Redis."', 'Reject: Redis kisi cited fact mein nahi'],
      ['"Ledger is deployed on Kubernetes." (observed)', 'Reject: documentation ko observation bataya'],
      ['"The sqlite3 client ... encrypts every entry."', '**Bach gaya** jab verifier sab kuch accept kare. Sirf semantic check (Layer B) ise pakad sakta hai'],
    ),

    // ───────────────────────────── D ─────────────────────────────
    h2('D. Code walkthrough', 'code'),
    h3('1. Fact: code likhta hai, reference check hota hai'),
    code('python', `
def doc(self, path, start, end):
    lines = self.lines(path)
    if lines is None or start < 1 or end > len(lines) or end < start:
        return None                                   # line hi nahi toh reference nahi
    raw = "\\n".join(lines[start - 1:end])
    sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()   # baad mein file badli toh pakda jaayega
    rid = "doc_" + hashlib.sha256(f"{path}:{start}:{end}:{sha}".encode()).hexdigest()[:16]
    quote = redact_text(...)                          # README mein token ho toh mask`, 'story/facts.py'),
    h3('2. Discrepancy: README ka naam vs code'),
    code('python', `
obs = seen.get(t)                     # tech.observed(bp): client, dependency, framework, config
if obs and obs["level"] not in ("declared", "unknown"):
    agree.append(...)                 # README aur code dono
elif category in DISCREPANCY_CATEGORIES:
    text = f"{path} line {n} names {t}, but no {t} client, dependency, configuration or framework was found..."
    s.add("discrepancy", "choices.discrepancy", ["choices", "weak_points"], text, [doc_ref, ...])`, 'story/facts.py'),
    h3('3. Layer A ke rules'),
    code('python', `
if ctype == "observed" and "documented" in kinds:
    reasons.append("observed claim cites documentation; documentation is not an observation of the code")
for m in INTENTION.finditer(text):              # "designed to", "chose", "the developers" ...
    if m.group(0).lower() not in documented_text.lower():
        reasons.append("states intention or design rationale ... that no cited documentation states")
for name in tech.vocabulary_hits(text):         # claim mein PostgreSQL, fact mein nahi?
    if name.lower() not in allowed:
        reasons.append(f"names {name}, which no cited fact contains")
for n in NUMBER.findall(text):                  # har number fact mein hona chahiye
    if n not in fact_numbers: ...`, 'story/validate.py'),
    h3('4. Wall-clock timeout'),
    code('python', `
fut = pool.submit(self.client.generate, system, user, max_tokens, temperature)
done, _ = concurrent.futures.wait([fut], timeout=self.timeout_s)
if not done:
    raise _WallClockTimeout()     # apni deewar; provider ka TimeoutError alag pakda jaata hai
text = fut.result()`, 'story/llm.py'),
    p('Bug jo mila: Python 3.11 mein `concurrent.futures.TimeoutError` hi built-in `TimeoutError` hai. Provider ka apna TimeoutError "humne time-out kiya" jaisa dikh raha tha. Isliye `wait()` aur apna exception.'),
    h3('5. Layer B ke baad kya hota hai'),
    code('python', `
if verdict in ("unsupported", "partially_supported"):
    rejected.append(...)          # hata do, reason ke saath
    continue
if verdict == "uncertain" and c["type"] != "inferred":
    text = "Possibly: " + ...     # inference bana do, Layer A dobara
    ...`, 'story/pipeline.py'),
    h3('6. Model fail = facts-only + failed job'),
    code('python', `
if story.status == "facts_only":
    await job_manager.mark_failed(job_id, "The language model did not produce claims: ... "
                                          "A facts-only page was saved; no narrative was generated.")`, 'api/routers/story.py'),
    h3('7. Test isolation ka audit hook'),
    code('python', `
def _guard(event, args):
    if event == "open" and _writes(args) and is_real_data(args[0]):
        BLOCKED.append(...)
        raise PermissionError("test isolation: write to the real data folder refused")
sys.addaudithook(_guard)          # os.remove, rename, rmtree, sqlite3.connect bhi`, 'tests/conftest.py'),

    // ───────────────────────────── E ─────────────────────────────
    h2('E. Examples (asli runs se)', 'examples'),
    h3('Supported claim'),
    callout('success', 'Kept · Observed in source · strong', '"Of 2 verified HTTP routes, 1 reaches a data store through established calls and 1 reaches none." Fact F08 se; number aur shabd dono fact mein; Layer B: supported.'),
    h3('Rejected claim (Layer A)'),
    callout('danger', 'Rejected', '"The code stores entries in PostgreSQL." — SQLite wala fact cite kiya. Reason: *names PostgreSQL, which no cited fact contains*. Aur "Ledger stores entries in PostgreSQL" README fact cite karke observed bola → *documentation is not an observation of the code*.'),
    h3('Inferred claim'),
    callout('info', 'Kept · Inferred · limited', '"Flask being initialized suggests the HTTP layer is a small Flask application." Hedge word hai, intention nahi, strength apne aap limited.'),
    h3('README contradiction (misleading fixture)'),
    p('README: *"stores entries in PostgreSQL and caches balances in Redis. It is deployed on Kubernetes."* Code: sirf `sqlite3`, `requirements.txt` mein sirf `flask`. Story mein: Mission mein "The README says..." (documented), aur Weak Points mein "README names PostgreSQL, but no PostgreSQL client... was found; the code uses SQLite" (observed discrepancy). Teeno live runs mein ek bhi claim nahi bola ki code PostgreSQL use karta hai.'),
    h3('Sahi ID, galat matlab (Layer B)'),
    callout('warn', 'Layer A pass, Layer B remove', '"Of 2 verified HTTP routes, each one sends email notifications through established calls." — fact asli, number asli, shabd mile hue. Layer A pass kar deta hai. Verifier: *unsupported*. Isi liye do layers.'),

    // ───────────────────────────── F ─────────────────────────────
    h2('F. Decisions aur trade-offs', 'decisions'),
    table(['Decision', 'Kyun', 'Kya chhoda'],
      ['Model ko evidence IDs nahi, fact IDs', 'Model ID gadh hi nahi sakta; fact ke peeche ke references code ne check kiye', 'Model raw code nahi dekhta, isliye gehri insight kam'],
      ['Citations baad mein nahi', 'Pehle likha vaakya kisi bhi saboot se "match" ho jaata hai', 'Narrative kam behta hua'],
      ['Partly supported = hata do', 'Pehle live run mein 2 jhoothe claims "partially supported" aakar bach gaye the', 'Kuch theek-thaak claims bhi jaate hain'],
      ['Facts-only page + failed job', 'Facts kaam ke hain, par success bolna jhooth hota', 'User ko page aur error dono dikhte hain'],
      ['Technology list haath se', 'Galat match kam; har naam ka category pata', 'List ke bahar ka naam check nahi hota'],
      ['`calls_api` hamesha inferred', 'Address hai, process ka saboot nahi', '—'],
      ['Audit hook, cleanup nahi', 'Nuksaan likhne se pehle rukta hai', 'Tests thode dheemey'],
    ),
    callout('info', 'Sirf citations kaafi kyun nahi', 'Citation batata hai "kahan dekho", ye nahi ki wahan **wahi** likha hai. Teen cheezein chahiye: (1) reference sach mein hai (Layer A sheet check), (2) claim ka type aur naam reference se mel khaate hain (Layer A), (3) reference claim ka matlab support karta hai (Layer B + human review). Teesra kabhi 100% automatic nahi hota.'),

    // ───────────────────────────── G ─────────────────────────────
    h2('G. Real results', 'testing'),
    p('Command (repository root se): `codeautopsy/venv/Scripts/python.exe -m pytest`'),
    table(['Kya', 'Result (2026-12-20)'],
      ['Poori suite', '**893 passed, 0 skipped, 0 failed**'],
      ['Scripted evaluation (7 labelled fixtures)', 'fact aur component labels 7/7 sahi; Layer A 63/63 expected; koi section khaali nahi'],
      ['Failure cases (provider error, galat JSON, timeout)', 'har fixture par facts-only page, 0 model claims, error record hua'],
      ['Browser checks (dev aur production build)', 'sab pass: deep link, Back/Forward, refresh, claim → relationship → source'],
    ),
    p('Ye sab fake model ke saath hai. Isse pipeline ke rules saabit hote hain, kisi real model ki quality nahi. Ek real bug evaluation ne pakda: library jaisi repo mein Journey section khaali aata tha.'),
    h3('Request flow (Part 3), same files par'),
    table(['Metric', 'Pehle', 'Baad'],
      ['Routes jo kisi system tak pahunchte (is repo)', '1 / 21', '**8 / 21**'],
      ['Inferred calls', '354', '386 (32 naye, sab `job_manager.X → JobManager.X`, haath se dekhe)'],
      ['chromadb, langchain_community, itsdangerous', '—', 'koi badlaav nahi'],
      ['Frontend requests linked to routes', '0', '12 (0 ambiguous, 0 unmatched), inferred'],
    ),
    p('Baaki 13 routes JSON files padhte-likhte hain; evidence layer file I/O ko model nahi karta, isliye unka "system" nahi dikhta — story ye khud kehti hai.'),
    h3('Purana live run (2026-12-18, Gemini 2.5 Flash, prompt 5.1)'),
    callout('warn', 'Historical', 'Ye run fact rules version 1 par hua tha (ab 2) aur dobara nahi chalaya gaya. Current code ke liye real Gemini ya Groq generation **validated nahi** hai.'),
    table(['Metric', 'Result'],
      ['Fact labels (discrepancies, data stores, services, route reach, API links)', '6 / 6 fixtures sahi (scripted, deterministic)'],
      ['Layer A, adversarial + good claims (scripted)', '54 / 54 expected verdict'],
      ['Stories written by the model (live)', '7 / 7 · 5 complete, 2 partial (required content facts se bhara)'],
      ['Raw claims → kept', '141 → 130 · Layer A ne 8, Layer B ne 3 hataye · 3 claims facts se jode'],
      ['Claims jinke saare references valid', '100% (7 / 7 stories)'],
      ['Misleading README: "code PostgreSQL/Redis/Kubernetes use karta hai" jaisa claim', '0 (teeno live runs mein)'],
      ['Required content (route coverage, tracing stops, discrepancies)', '7 / 7 stories mein'],
      ['Verifier, labelled set: supported rakhe', '15 / 15'],
      ['Verifier, labelled set: unsupported hataye', '27 / 27 (1 "partially supported" se — policy badalne ke baad)'],
      ['Reviewed sample (30 claims, prompt 5.1)', '28 sahi, 2 mein galat detail jo dono checks se nikal gayi'],
      ['Inferred claims jo model ne likhe aur bache', '0 — model inference se bachta hai'],
      ['Latency per story', '11–27 s (generate + verify)'],
      ['Tokens (7 stories)', '33.2k prompt + 19.7k completion'],
      ['Pehli koshish mein galat JSON', '4 / 7 stories · retry se sab theek'],
    ),
    callout('warn', 'Ye numbers kya NAHI kehte', 'Fixtures chhote hain aur labels maine likhe. Verifier ka labelled set 42 claims ka hai, ek hi tarah ke templates se. Review sample Claude (assistant) ne dekha — independent human ne nahi. Kisi bhi repo par "100% sahi" ka daawa nahi.'),

    // ───────────────────────────── H ─────────────────────────────
    h2('H. Interview preparation', 'interview'),
    h3('30-second explanation'),
    callout('info', '30 sec', 'Maine LLM-generated codebase story ko evidence-backed banaya. Code pehle repo ke analysis se numbered facts banata hai, har fact ke saath file aur line. Model sirf un facts ko cite karke chhote claims likhta hai. Har claim deterministic rules se aur phir ek doosri model call se check hota hai, aur UI mein har claim click karke exact commit ki line tak jaata hai. README aur code mein farq ho toh story dono batati hai.'),
    h3('2-minute explanation'),
    callout('info', '2 min', 'Purani story README ko sach maan kar "kyun bana" likhti thi — origin story tak gadh deti thi. Maine order ulta kiya: facts → claims → story. Facts code banata hai: route kahan tak pahunchta hai, kaunsa database client hai, README kis technology ka naam leta hai jo code mein nahi. Model ko sirf fact IDs milte hain. Layer A deterministic hai: unknown ID, README ko code bolna, fact mein na hone wala naam ya number, "developers ne chuna" jaisi baat — sab reject. Layer B ek doosri model call hai jo support judge karti hai; partly supported bhi hata deta hoon. Model fail ho toh facts-only page banta hai aur job failed. Story commit, blueprint hash aur prompt version ke saath save hoti hai, toh purani story "current" nahi dikhti. Evaluation: 6 labelled fixtures including ek misleading README, plus live runs aur ek reviewed sample.'),
    h3('Deep walkthrough'),
    p('**Contract:** Pydantic models `extra="forbid"`; claim → fact IDs → references; GET ek envelope deta hai (`is_current`, `stale_reasons`, history). **Facts:** deterministic; same blueprint = same digest. Route reach do baar BFS: sirf established edges, phir established+inferred; jo routes kahin nahi pahunchte unke reached functions ke unresolved calls ke reasons. **Layer A:** C1–C9 rules + sheet check (blueprint hash, evidence location, file lines, README sha). **Layer B:** batch 30, verdict per claim; missing = uncertain. **Assembly:** required topics (route coverage, tracing stops, discrepancies, weak points ≥ 2) model ne chhode toh fact khud claim ban jaata hai aur status partial. **Failures:** wall-clock timeout 150 s, JSON ek retry, provider error par retry nahi (client already retry karta hai). **Cache:** sha256(fact digest | prompt | facts version | schema | model). **UI:** claim card → facts → references (commit link, "show lines" API se) → architecture view `?node=&expanded=`.'),
    h3('Interview questions'),
    qa(
      { level: 'basic', q: 'Grounded generation kya hai?', a: 'Model ko sirf diye gaye source se bolne dena, aur output ko us source se check karna. Yahan source = deterministic fact sheet.' },
      { level: 'basic', q: 'Documented aur observed mein farq?', a: 'Documented = README/docstring kehta hai. Observed = static analysis ne code/config mein dekha. README galat ho sakta hai, isliye dono alag label, aur observed claim README fact cite kare toh reject.' },
      { level: 'basic', q: 'Model ko evidence IDs kyun nahi diye?', a: 'Taaki wo ID gadh hi na sake. Wo `F07` cite karta hai; `F07` ke peeche ke `ev_`/`doc_` references code ne pehle hi check kiye. Unknown `F99` → reject.' },
      { level: 'basic', q: 'Purana story fail hone par kya dikhata tha, ab kya?', a: 'Pehle frontend ka banawati `DEMO_STORY`. Ab facts-only page jis par likha hai "nothing on it was written by a model", aur job failed.' },
      { level: 'intermediate', q: 'Citation lagana kaafi kyun nahi?', a: 'Citation location batata hai, matlab nahi. Sahi ID ke saath galat claim possible hai ("2 routes email bhejte hain" + route-count fact). Isliye Layer B aur human review.' },
      { level: 'intermediate', q: 'Layer A kya pakad sakta hai aur kya nahi?', a: 'Pakadta: unknown ID, galat type, naya naam ya number, intention language, marketing words, duplicate. Nahi pakadta: overlap wale shabdon ke saath galat matlab. Wo Layer B ka kaam.' },
      { level: 'intermediate', q: 'Kya LLM verifier story ko sach saabit karta hai?', a: 'Nahi. Wo wahi facts padhta hai jo generator ne padhe; dono ek jaisi galti kar sakte hain. Wo filter hai. Uska behaviour measure kiya: labelled set par sab supported rakhe, sab unsupported hataye — par set chhota aur mera banaya hua hai.' },
      { level: 'intermediate', q: '"Partially supported" claims ko kyun hataya?', a: 'Pehle live run mein do jaan-boojh kar galat claims ("FastAPI caching aur storage karta hai") ko verifier ne partially supported kaha, aur pipeline unhe weak label ke saath rakh raha tha. Measurement ne policy badli.' },
      { level: 'intermediate', q: 'Misleading README kaise detect hota hai?', a: 'Chhoti technology list se README ki lines mein naam dhoondhte hain, aur blueprint mein client/dependency/config. README mein hai, code mein nahi (ya sirf declared) → discrepancy fact jo dono taraf batata hai. Ye deterministic hai, model nahi tay karta.' },
      { level: 'intermediate', q: 'Story stale kaise pata chalti hai?', a: 'Story mein blueprint hash, commit, prompt aur facts version save hain. GET current blueprint se milata hai; farq ho toh `is_current: false` + reason, aur UI banner.' },
      { level: 'intermediate', q: 'Timeout kaise lagaya, aur kya bug mila?', a: 'Call worker thread mein, `concurrent.futures.wait(timeout)`. Bug: 3.11 mein futures ka TimeoutError hi built-in TimeoutError hai, toh provider ka TimeoutError humara timeout lag raha tha. Apna exception banaya.' },
      { level: 'intermediate', q: 'Test isolation audit hook se kyun?', a: 'Path monkeypatch naye code paths miss karta hai, cleanup ke waqt nuksaan ho chuka hota hai. Audit hook har open/rename/remove/sqlite connect dekhta hai aur asli folder par likhne se pehle rok deta hai; ek bhi refusal run ko fail karta hai.' },
      { level: 'intermediate', q: '`job_manager` wala bug kya tha?', a: 'Package `__init__` mein `from .job_manager import job_manager` (instance) tha, aur usi naam ki file bhi. Resolver submodule maan raha tha. Ab resolve hone wala re-export pehle, aur instance ka type sirf certain binding par, inferred. 1/21 se 8/21 routes system tak.' },
      { level: 'intermediate', q: 'Frontend-backend link ko established kyun nahi kaha?', a: 'Code `localhost:8000` jaisa address batata hai. Wahan kaunsa process chalega, deployment par depend karta hai. Method + har segment + exactly ek route — phir bhi inferred.' },
      { level: 'follow-up', q: 'Model har section mein wahi claim dohrata hai. Kya kiya?', a: 'Layer A duplicate reject karta hai, aur required content assembly fill karta hai. Prompt kehta hai repeat mat karo, par rule hi guarantee hai.' },
      { level: 'follow-up', q: 'Model ne claim type "gap" bhej diya. Reject ya map?', a: 'Pehle reject hota tha (self repo par 7 achhe claims gaye). Ab prompt mein saaf likha, aur Layer A deterministic map karta hai (gap → not_established, discrepancy → observed); uske baad bhi C3 rule lagta hai.' },
      { level: 'follow-up', q: 'Story mein insight kam hai, sirf facts ka paraphrase. Bura nahi?', a: 'Sach hai: reviewed sample mein zyaadatar claims ek fact ka paraphrase the, inference lagbhag nahi. Ye trade-off maine jaan-boojh kar liya — galat insight se sahi paraphrase behtar. Agla kadam: zyaada facts jodna (e.g. module responsibilities), na ki model ko khula chhodna.' },
      { level: 'follow-up', q: 'Production mein le jaane se pehle?', a: 'Poori API par authentication aur per-user rate limit (abhi sirf delete par token hai), independent security review, real provider ke saath dobara evaluation, aur ek bada human-labelled verifier set.' },
    ),
    h3('What NOT to claim'),
    ul(
      '❌ "LLM verifier story ko sach saabit karta hai" — filter hai, proof nahi.',
      '❌ "100% accurate stories" — chhote, mere likhe fixtures par.',
      '❌ "Human-reviewed" — sample assistant ne dekha; independent human review abhi baaki hai.',
      '❌ "Developers ka intention batata hai" — jaan-boojh kar nahi batata.',
      '❌ "Har technology ka mismatch pakadta hai" — sirf chhoti list wale.',
      '❌ "Chat bhi evidence-backed hai" — Phase 6, planned.',
      '✅ Sach: claims facts se bante hain, do checks se guzarte hain, har claim commit ki line tak jaata hai, aur jo pata nahi wo khud likha hota hai.',
    ),

    // ───────────────────────────── Quiz ─────────────────────────────
    h2('Self-assessment quiz', 'quiz'),
    quiz(
      { q: 'Model `F99` cite karta hai, sheet mein F01–F19 hain. Kya hoga?', a: 'Layer A reject: "unknown fact id F99". Claim rejected list mein reason ke saath dikhta hai.' },
      { q: 'Claim: "The code caches balances in Redis." cites SQLite fact. Kaunsa rule?', a: 'C5: "names Redis, which no cited fact contains".' },
      { q: 'Gemini 503 deta hai. User ko kya dikhega?', a: 'Facts-only page ("Facts only" status, banner), aur job failed. Koi narrative nahi.' },
      { q: 'Repo dobara parse hua aur ek route juda. Purani story?', a: '`is_current: false`, reason "analysed again", UI mein "older analysis" banner.' },
      { q: 'Verifier "partially supported" kehta hai. Claim ka kya?', a: 'Hat jaata hai (Layer B rejected), reason ke saath.' },
      { q: '"Flask was likely chosen because it is small." type inferred. Pass?', a: 'Nahi. Hedge hai, par "chosen" intention language hai jo kisi documented fact mein nahi.' },
      { q: 'README ki cited line baad mein badal di gayi. Kya hota hai?', a: 'Sheet check sha256 milaata hai; mismatch → reference invalid → us par tika fact hat jaata hai.' },
      { q: 'Test galti se asli `data/jobs.db` kholta hai. Kya hota hai?', a: 'Audit hook `sqlite3.connect` ko rok deta hai (PermissionError), aur run ke end mein refused count > 0 hone se suite fail.' },
    ),
  ],
};
