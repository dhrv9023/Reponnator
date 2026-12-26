import type { Page } from '../types';
import { callout, code, h2, p, qa, table, ul } from '../h';

export const product: Page = {
  slug: 'product-journey',
  nav: 'Product journey',
  title: 'URL se jawab tak — poora product flow',
  status: 'implemented',
  summary: 'User URL deta hai, teen jobs chalte hain, phir do main screens: Overview aur Ask your Codebase. Har screen ka data kahan se aata hai aur fail hone par kya hota hai.',
  requires: ['phase-3', 'phase-4', 'phase-5'],
  syncedWith: '2026-12-24',
  blocks: [
    h2('A. Flow ek nazar mein', 'flow'),
    { t: 'diagram', diagram: {
      kind: 'flow', caption: 'Har kadam backend ka ek job ya ek GET request hai.',
      nodes: [
        { title: 'Submit', sub: 'HeroSection → ?view=ingestion&source=' },
        { title: 'Fetch', sub: 'POST /api/repos/ingest' },
        { title: 'Analyse', sub: 'POST /api/parse → RepoBlueprint' },
        { title: 'Index', sub: 'POST /api/chunk' },
        { title: 'Overview', sub: 'GET /api/architecture/{key}/brief', tone: 'good' },
        { title: 'Ask', sub: 'POST /api/qa', tone: 'good' },
      ],
    } },
    table(['Screen', 'API', 'Backend kya deta hai'],
      ['Overview', '`GET /api/repos/{key}`, `GET /api/architecture/{key}/brief`', 'manifest + chhoti briefing (`architecture/brief.py`), bina LLM ke'],
      ['Ask your Codebase', '`POST /api/qa`', 'answer + citations + mode'],
      ['Source panel', '`GET /api/repos/{key}/source`', 'ek file ki asli lines, secrets masked'],
      ['Repositories', '`GET /api/repos`, `GET /api/jobs`', 'har repo ke finished phases aur jobs; status inhi se banta hai, koi estimate nahi'],
      ['Structure map (secondary)', '`/api/architecture`, `/evidence`, `/source`', 'nodes, arrows, evidence, asli source lines'],
      ['Detailed report (secondary)', '`GET /api/story/{key}`', 'claims → facts → references'],
    ),

    h2('B. Job state: backend se screen tak', 'jobs'),
    p('Lamba kaam request ke andar nahi hota. API turant `202` aur `job_id` deta hai, kaam background mein chalta hai, state `jobs.db` (SQLite) mein likhi jaati hai, aur frontend har 1.2 second `GET /api/jobs/{id}` poochta hai (`useJobPoller`).'),
    p('`IngestionConsole` sirf wahi dikhata hai jo job batata hai: waiting, queued, running, done, failed. **Koi overall percentage nahi**, kyunki alag kaamon ko ek number mein jodna andaaza hota.'),
    ul(
      '**Fetch aur analyse zaroori** hain: fail hue to ruk jao.',
      '**Index fail** ho to Overview phir bhi usable hai, sirf sawaal band.',
      '**Analysis ko LLM nahi chahiye.** Report pehle har analysis ka sabse slow stage thi; ab wo sirf maangne par banti hai.',
      '**Page reload**: same job dobara start karne par `409` aata hai, to screen chal rahe job ko `GET /api/jobs?repo_key=` se dhoondh kar follow karti hai.',
      '**Server restart**: adhoore jobs startup par `failed` mark hote hain (`fail_interrupted_jobs`), warna wo "running" reh kar naye submission ko hamesha rokte.',
    ),

    h2('C. Provenance: evidence se source line tak', 'provenance'),
    p('Ingestion commit SHA aur har file ka git blob hash save karta hai. Blueprint ka har fact file + line ke saath hota hai. `/source` sirf evidence ID leta hai, path nahi, isliye user koi bhi file nahi maang sakta. GitHub link commit SHA par banta hai; SHA na mile to link banta hi nahi aur screen ye batati hai.'),
    callout('info', 'Asli bug jo end-to-end run mein mila', 'GitHub anonymous users ke liye commit endpoint ko `per_page` ke saath throttle kar raha tha (429). Ingestion chalta raha par commit record nahi hua, to saare links gayab. Ab 429 par branch endpoint se wahi commit aur tree SHA lete hain. Unit tests ye nahi pakad sakte the.'),

    h2('D. Q&A aur citations', 'qa'),
    p('Retriever chunks chunta hai; model jawab likhta hai; citation **sirf retrieved chunk** ki ho sakti hai, aur snippet disk ki asli file se padha jaata hai. Model citation invent nahi kar sakta, par wo galat chunk par bharosa kar sakta hai — isliye user ko code dikhaya jaata hai.'),
    p('Model na ho to `mode: "evidence_only"`: koi explanation nahi, sirf search ke nateeje, saaf label ke saath. Jhootha jawab dene se ye behtar hai.'),
    code('python', `try:
    return _get_pipeline(repo_key, stamp).query(question, session_id)
except (LLMError, RuntimeError):
    return _evidence_only(repo_key, stamp, question, session_id)   # search results, no prose`, 'api/routers/qa.py (chhota roop)'),
    p('**Cross-repo leakage** kaise rukta hai: backend mein pipeline, collection aur file path `repo_key` se bante hain; frontend mein `AskPage` `key={repoKey}` ke saath mount hota hai, to repo badalte hi history aur session ID naye. Re-index ke baad purana pipeline na chale, isliye cache key mein chunk manifest ka time bhi hai.'),

    h2('E. Frontend–backend baat-cheet aur failures', 'failures'),
    p('Saari calls `api/client.ts` se jaati hain. Fail hone par `ApiError(status, message)` aata hai, taaki screen sahi agla kadam de: `404` analyse karo, `409` pehle pichhla stage chalao, network error backend start karo. Overview manifest aur briefing ko `Promise.allSettled` se load karta hai: briefing na mile to bhi repo ki pehchaan aur agla kadam dikhta hai.'),
    p('URL hi source of truth hai (`?view=&repo=`), to refresh aur back button kaam karte hain. Ek chhota sabak: Vite `?url=` ko apne liye rakhta hai aur page `403` deta tha; isliye parameter ka naam `source` hai.'),

    h2('F. Simplify kyun kiya', 'simplify'),
    p('Pehle ek repo ke liye chaar barabar ke menu the, aur teen usi cheez ko alag tareeke se batate the. Naye developer ke do hi sawaal hote hain: **ye project kya hai**, aur **ye cheez kaise kaam karti hai**. Isliye do screens.'),
    ul(
      '**Hide karna delete karna nahi hai**: map aur report ka code, API aur tests waise hi hain; sirf raasta Overview ke neeche gaya.',
      '**Source panel** jawab ke bagal mein khulta hai, taaki verify karne ke liye conversation chhodni na pade.',
      '**Follow-up bug**: model ko purane turns milte hi nahi the, kyunki pipeline ek aisa attribute padh raha tha jo koi set nahi karta. `getattr(x, name, "")` ne error chhupa diya. Default value kabhi-kabhi bug ko chup karati hai.',
      '**Cache bug**: key sirf sawaal ka text thi. "How does it work?" har conversation mein alag matlab rakhta hai, isliye ab cache sirf pehle sawaal par lagta hai.',
      '**Refusal par citations nahi**: "mujhe nahi pata" ke neeche paanch files dikhana jhootha bharosa deta hai.',
    ),
    h2('G. Interview sawaal', 'interview'),
    qa(
      { level: 'basic', q: 'Repository analysis ko async kyun banaya, aur pipeline kaise design ki?', a: 'Kaam minutes le sakta hai, HTTP request timeout hogi. Har stage alag idempotent job hai: state DB mein, client poll karta hai, fail hua stage akela retry hota hai.' },
      { level: 'intermediate', q: 'Stages ke beech provenance kaise bachate ho?', a: 'Commit SHA aur blob hash ingestion par; evidence mein file aur line; blueprint hash story ke saath. Baad ke stage sirf pehle ke records ko refer karte hain, naye nahi banate.' },
      { level: 'intermediate', q: 'Partial failure kaise handle karte ho?', a: 'Zaroori aur optional stages alag. Optional fail ho to safal nateeje mat feko, aur jo missing hai use naam se batao. Fail stage ko kabhi success mat dikhao.' },
      { level: 'intermediate', q: 'Ek repo ka data doosre mein na jaaye, ye kaise pakka karte ho?', a: 'Har storage aur cache key mein repo_key, repo key ka strict validation, aur UI state repo ke saath reset. Test har citation ki file usi repo ke folder mein dhoondhta hai.' },
      { level: 'follow-up', q: 'Citations reliable kaise banate ho?', a: 'Model ko citation likhne nahi dete: wo retrieved chunks se banti hai, file disk se padhi jaati hai, link pinned commit par. Phir bhi relevance ki guarantee nahi — wo alag evaluation hai.' },
      { level: 'follow-up', q: 'Ise scale kaise karoge?', a: 'Aaj ek process, SQLite, local ChromaDB, in-process background tasks. Zyaada load par: job queue aur alag workers, shared job store, per-repo lock, object storage, aur polling ki jagah SSE. Pehle measure karo.' },
    ),
  ],
};
