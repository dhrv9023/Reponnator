import type { Page } from '../types';
import { callout, code, h2, p, qa, table, ul } from '../h';

export const llm: Page = {
  slug: 'real-llm',
  nav: 'Real LLM (Ollama)',
  title: 'Asli model ke saath: Ollama, prompts, validation aur failures',
  status: 'implemented',
  summary: 'Repponator aur Q&A ek local model (qwen2.5:7b, Ollama) se chale. Backend model se kaise baat karta hai, model ka output kaise check hota hai, aur fluent jawab sahi kyun nahi hota.',
  requires: ['phase-5', 'product-journey'],
  syncedWith: '2026-12-23',
  blocks: [
    h2('A. Backend aur Ollama ki baat-cheet', 'wire'),
    p('Backend `rag/llm_client.py` ka `LLMClient` use karta hai. `LLM_PROVIDER=ollama` ho to wo `http://localhost:11434` par Ollama server se baat karta hai. Model ka naam `OLLAMA_MODEL` se aata hai. API key ki zaroorat nahi, aur koi key browser tak nahi jaati: saari calls backend se hoti hain.'),
    table(['Setting', 'Kya karti hai', 'Default'],
      ['`LLM_PROVIDER`', 'ollama / gemini / groq chunta hai', 'ollama'],
      ['`OLLAMA_MODEL`', 'kaun sa local model', 'phi4-mini'],
      ['`OLLAMA_NUM_CTX`', 'har call mein context window', '8192'],
      ['`OLLAMA_TIMEOUT_S`', 'ek call kitni der tak wait', '600'],
    ),
    callout('warn', 'Chhupa hua bug: 4096 context', 'Ollama ka default context 4096 tokens hai. Usse lamba prompt **chupchap kaat diya jaata hai** — error nahi aata. Test mein prompt ke shuru mein ek shabd rakha, aur model ne use dekha hi nahi. Isliye app har call mein `num_ctx=8192` bhejta hai.'),
    p('Ek aur seekh: jis call ne timeout kiya wo Ollama server par chalti rehti hai aur agli call ko line mein rok deti hai. Isliye client par HTTP timeout hai, aur timeout par dobara try nahi hota.'),

    h2('B. Q&A router: local ka matlab local', 'router'),
    p('Pehle router `LLM_PROVIDER` ko ignore karke cloud profile (gemini, groq) pehle try kar sakta tha. Ab `provider == "ollama"` ho to seedha `ollama-local` profile; cloud call hoti hi nahi. Baad mein ek aur bug mila: Gemini chuno to router purana model bulata tha aur fail hone par chupchap Groq par chala jaata tha. Ab har provider ke liye sirf wahi ek configured model bulaya jaata hai, aur cloud ko pehla sawaal bhejne se pehle app user se poochhti hai. Test: cloud keys dummy rakhke cloud methods ko fail karwaya, aur dekha ki wo kabhi bulaaye nahi gaye.'),

    h2('C. Repponator: model ko kya milta hai', 'story'),
    p('Model ko poora code ya RepoBlueprint nahi milta. Use **FactSheet** milti hai: F01, F02… har fact ek line, label ke saath (documented / observed / gap). Model sirf JSON deta hai: har claim ka text, type aur kaun se fact IDs.'),
    code('json', `{"sections":[{"id":"mission","claims":[
  {"text":"The README says this is an example application.","type":"documented","facts":["F01","F02"]}
]}]}`, 'model se expected shape'),
    ul(
      '**Layer A (code, model nahi):** fact ID hai? numbers aur naam cited facts mein hain? documented claim README ka naam leta hai? intention wali bhasha rokte hain.',
      '**Layer B (dobara model):** kya cited facts claim ko sach mein support karte hain? supported / uncertain / unsupported.',
      '**Status:** complete, partial (kuch claims hata ya sirf facts dikhe) ya facts_only (model fail hua).',
    ),
    p('Chhote model ne `sections` ko list ki jagah object bana diya (`{"mission":[...]}`). Ab `_shape` ye do layouts ko list mein badal deta hai, baaki shapes ab bhi reject hote hain, aur claims ki checking pehle jaisi hi hai.'),
    callout('danger', 'Writer aur verifier ek hi model hain', 'itsdangerous par model ne likha "15 dependencies, par sirf 11 imported" jabki fact kehta hai "11 declared, 4 imported". Layer A pass hua (numbers facts mein hain), aur Layer B ne bhi "supported" bol diya — kyunki wahi model galat padh raha tha. Ulta bhi hua: ek sahi claim (79 functions) verifier ne galat hata diya. Ek model ka dobara check swatantra check nahi hai.'),

    h2('D. Q&A: pehle retrieval, phir generation', 'qa'),
    p('Sawaal par pehle HyDE (ek chhoti model call, sirf conceptual sawaalon par; query expansion hata di, uska output koi nahi padhta tha), phir hybrid retrieval (BM25 + semantic), phir chunks prompt mein, phir jawab. Citation model nahi likhta: jo chunks jawab mein naam se aaye (function, class, file) wahi citation bante hain, snippet disk se padha jaata hai, link pinned commit par.'),
    ul(
      'Jawab "Insufficient context" se shuru ho to `mode: "insufficient"`: screen likhti hai ki ye closest matches hain, support nahi.',
      'Jo chunk jawab mein naam se aaya wo ab pehle dikhta hai; pehle ek incidental match (sirf kuch shabd milte the) asli file ko 10 ki limit se bahar kar sakta tha.',
      'Faithfulness guard: jawab mein aise naam, route ya number jo mile hue code mein nahi, to note dikhta hai. Sentence hatta nahi.',
      'Snippet mein credential jaisa text mask hota hai (`secret_key: ***`): line number sahi rehte hain par dikhta code badla hua hota hai.',
    ),

    h2('E. Fluent jawab sahi kyun nahi hota', 'fluent'),
    p('Model ka kaam agla shabd likhna hai, sach batana nahi. Chhota model bhi saaf angrezi mein galat baat likh sakta hai. Hamare checks sirf ye pakadte hain: kya cited cheez maujood hai, kya naam/numbers chunks mein hain. Ye nahi pakadte: sahi cheez cite hui par uska matlab ulta padha gaya. Isliye (1) citation ke saath asli code dikhao, (2) "pata nahi" ko sahi jawab maano, (3) manual review aur automated check ko alag rakho.'),
    table(['Check', 'Kaun karta hai', 'Kya pakadta hai'],
      ['Citation file/line/commit', 'code (automatic)', 'galat file, galat line, galat commit'],
      ['Numbers aur naam facts mein', 'Layer A (automatic)', 'invented numbers, technologies'],
      ['Claim fact se support hota hai', 'Layer B (model)', 'aksar, par wahi galti dohra sakta hai'],
      ['Matlab sahi hai', 'insaan', 'ulta padhna, ghalat inference'],
    ),

    h2('F. Failures: kya dikhta hai', 'failures'),
    table(['Halat', 'Behaviour'],
      ['Ollama band', 'saaf error, story facts_only save, architecture intact, Q&A evidence_only'],
      ['Model install nahi', '"model not found" + `ollama pull` ka hint; koi retry loop nahi'],
      ['Timeout', 'call band, `ModelUnavailable`, koi nakli success nahi'],
      ['Galat JSON', 'ek retry, phir facts_only'],
      ['Jawab length par kata', 'jawab ke end mein "[The answer was cut off at the length limit.]"'],
      ['Verifier fail', 'story "unverified" — verified nahi dikhayi jaati'],
    ),

    h2('G. Evidence integrity: valid ID ka matlab sahi claim nahi', 'integrity'),
    p('Asli galti: fact tha "Manifests declare 15 dependencies: 11 declared, 4 imported". Model ne likha "15 dependencies, but only 11 are imported". Fact IDs sahi the, aur purana check C6 sirf ye dekhta tha ki claim ka har number **kahin** cited fact mein hai ya nahi. 15 aur 11 dono the, to claim pass. Number sahi, category galat. Verifier wahi model tha, usne bhi wahi padha.'),
    p('Do kamzoriyan thi: (1) fact ka shabd "11 declared" confusing tha, kyunki "declared" ka matlab yahan "declared but never imported" tha; (2) validator ke paas numbers sirf text mein the, data mein nahi.'),
    code('python', `# story/facts.py — sentence ke saath values bhi data mein
s.add("observed", "choices.dependencies", ..., counts={"deps_total": 15, "deps_declared_only": 11, "deps_imported": 4, ...},
      names={"declared_only": [...], "used": [...]})

# story/structured.py — claim ka segment: "only 11 are actually imported"
# category word "imported" -> allowed {deps_imported: 4} -> 11 nahi -> CONTRADICTED`, 'Layer A2 (chhota roop)'),
    table(['Rule', 'Kya pakadta hai', 'Kya jaan-boojh kar chhodta hai'],
      ['Number + category word', '"11 imported" jab imported = 4; "8 reach a data store" jab wo none ka count hai', 'number bina category ke; aisi category jiski value store nahi hai'],
      ['Bare noun ("4373 calls")', 'sirf jab "in total / overall / all" likha ho', 'sub-population (reason count) — total se compare karna galat hota'],
      ['Negation wala segment', 'sirf negative rules: "never imported", "do not reach"', '"4 are not initialized" jaisa — unchecked'],
      ['Declared-only naam', '"uses ... psycopg" jab fact kehta hai sirf declared', 'jo fact cite hi nahi hua'],
      ['Used tech ko absent kehna', '"does not use SQLAlchemy" jab sheet mein used hai', '"engine could not be determined for SQLAlchemy" — ye gap hai, absence nahi'],
    ),
    callout('warn', 'Ye check sirf contradiction pakadta hai', 'Pass hone ka matlab "sahi" nahi, matlab "jo values hum jaante hain unse takrav nahi mila". Har kept claim par note likha jaata hai ki kitne numbers check hue aur kitne check nahi ho sake. Semantic galti (galat matlab, galat inference) ab bhi Layer B aur insaan ke liye hai.'),
    p('Real run se seekh: pehle version ne do **sahi** claims reject kiye — "8 routes that do not reach a system" (negation ko ignore kiya) aur "4373 calls" (sub-population ko total maana). Rules tight kiye aur dono ko regression test banaya. Purane aur naye dono real model outputs dobara chalaye: original galti pakdi gayi, koi sahi claim reject nahi hua.'),

    h2('H. Q&A: relevant context vs supporting evidence', 'qa-integrity'),
    ul(
      '**Citation valid** = file hai, lines hain, link pinned commit par. Ye automatic hai.',
      '**Citation supports answer** = cited code sach mein wo kehta hai. Ye hum automatic nahi jaante; isliye code dikhate hain.',
      '**Relevant context** = retrieval ne kuch milta-julta diya. Decline ke saath dikhe to wo "closest matches" hai, saboot nahi.',
      '"No endpoint is mentioned in the provided context" retrieval ke baare mein hai, repository ke baare mein nahi. healthchecks mein ping route maujood tha. Aise jawab ab `mode: "insufficient"` hain.',
      'Jawab ne `get_status` likha par chunk ka naam `Check.get_status` tha, to citation nahi bani. Ab bare method name (5+ akshar) bhi match hota hai, aur naam se aaye chunks list mein pehle aate hain.',
    ),

    h2('I. Latency: cold vs warm, aur asli wajah', 'latency'),
    p('Pichhle report mein socha tha ki pehla sawaal (~400 s) cold start ki wajah se slow hai. Stage-wise napa to galat nikla. Har stage alag time kiya:'),
    table(['Stage', 'Cold', 'Warm'],
      ['App modules import', '~3 s', '—'],
      ['Pipeline init (Chroma, BM25, guard) — embedding model load ~8–12 s shamil', '14–18 s', '0 (cached pipeline)'],
      ['Query expansion + HyDE (us waqt 2 chhoti model calls)', '13–17 s', '13–17 s'],
      ['Retrieval', '0.1–0.3 s', '0.1–0.3 s'],
      ['Final model call', 'tokens par depend', '5–46 s'],
      ['Faithfulness guard', '1–2 s', '1–2 s'],
    ),
    p('400 s wale dono sawaal "purpose" the, aur dono mein model ne decline ke baad "Suggested queries" ki list likhte-likhte 2048 tokens (limit) bhar diye: 2048 tokens / ~5.5 tok/s ≈ 6 minute. Cold start nahi, **runaway generation**. Prompt mein "exactly 2 alternatives, then STOP" likha: wahi sawaal microblog par 398 s se 20 s, healthchecks par 409 s se 35 s (ek-ek run).'),
    p('Local inference mein time ≈ generated tokens ÷ speed. Is laptop par ~5 tok/s, model 58% CPU / 42% GPU (4 GB VRAM mein poora nahi aata). Free RAM 1–2 GB tak girta hai; ek cold load par CUDA error aaya aur retry se chala. Isliye lamba jawab = lamba intezaar, aur memory kam ho to load fail ho sakta hai.'),

    h2('J. Interview sawaal', 'interview'),
    qa(
      { level: 'basic', q: 'Local model ko backend kaise bulata hai?', a: 'Ollama ka HTTP client, host localhost:11434, model ka naam env se, har call mein num_ctx aur timeout. Key browser mein nahi.' },
      { level: 'intermediate', q: 'Model ka output seedha kyun nahi dikhate?', a: 'Output untrusted text hai. Pehle JSON shape, fir fact IDs, numbers aur naam ki deterministic checking, fir support check. React use text ki tarah dikhata hai, HTML ki tarah nahi.' },
      { level: 'intermediate', q: 'Retrieval generation se pehle kyun?', a: 'Model ko sirf wahi code dikhta hai jo retrieve hua. Retrieval miss ho (jaise README "purpose" sawaal par nahi mila) to model ya "insufficient" kahta hai ya galat jawab deta hai — dono retrieval ki kamzori hain.' },
      { level: 'follow-up', q: 'Writer aur verifier ek hi model ho to kya problem?', a: 'Dono ki galti correlated hoti hai. Dependency wali galti dono ne dohrayi. Fix: alag model, ya zyada deterministic checks, aur insaani review.' },
      { level: 'follow-up', q: 'Timeout aur context limit ke bugs kaise mile?', a: 'Asli model chalake. Mock tests mein nahi dikhte: 4096 par chupchap truncation, aur abandoned call ka server par chalte rehna sirf real run mein mila.' },
      { level: 'intermediate', q: 'Citation IDs valid hain, phir bhi claim galat kaise?', a: 'ID sirf batata hai ki kaunsa fact. Number kis category ka hai ye check nahi hota tha. itsdangerous mein 11 (declared-only) ko imported bata diya. Ab values data mein hain aur category word ke saath compare hoti hain.' },
      { level: 'intermediate', q: 'Deterministic check kab kuch nahi kehta?', a: 'Jab number ke saath pehchana hua category word na ho, value store na ho, ya segment mein negation ho. Tab "not checkable" note, rejection nahi. Missing data ko absence ka saboot nahi maante.' },
      { level: 'follow-up', q: 'Rule-based check ke false positives kaise pakde?', a: 'Asli model outputs par replay karke. Do sahi claims reject hue (negation aur sub-population); rules tight kiye, dono ko test banaya, aur purane output dobara chalaye.' },
      { level: 'follow-up', q: 'Latency ka bottleneck kaise dhoondha?', a: 'Har stage ko wrap karke time kiya (init, embedding load, expansion, retrieval, generate, guard). Pata chala 400 s cold start nahi, 2048-token runaway decline tha. Measurement se pehle wajah maan lena galat nikla.' },
      { level: 'follow-up', q: 'Sirf 15 sawaalon se accuracy percentage kyun nahi?', a: 'Sample bahut chhota hai. Hum counts aur categories batate hain (supported, partial, unsupported, incorrect, unable) aur kaun sa assessment manual tha.' },
    ),
  ],
};
