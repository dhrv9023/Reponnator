import type { Page } from '../types';
import { callout, code, h2, p, qa, table, ul } from '../h';

export const architectureExperience: Page = {
  slug: 'architecture-experience',
  nav: 'Architecture: Overview, Flow, Key Files',
  title: 'Architecture ka naya experience: Overview, Application Flow, Key Files, Dependency Explorer',
  status: 'implemented',
  summary: 'Pehle Architecture tab seedha poora graph dikhata tha. Ab 4 screens hain, aur sab RepoBlueprint ke deterministic data se bante hain. Koi model kuch likhta nahi.',
  requires: ['phase-4', 'phase-5'],
  syncedWith: '2026-12-23',
  blocks: [
    h2('A. Redesign kyun kiya', 'why'),
    p('Purana Architecture tab 500-file repository par sau-do-sau nodes aur hazaaron arrows dikhata tha. Developer ko pehle 30 second mein ye jaanna hota hai: kaunsi technology, kaunse bade hisse, kaunsi files important, application shuru kahan hota hai. Graph ye sawaal nahi puchhta, wo structure dikhata hai. Isliye graph ko **Dependency Explorer** bana diya (advanced tool), aur default screen **Overview** hai.'),
    table(['Screen', 'Sawaal', 'Data kahan se', 'Code'],
      ['Overview', 'Ye repository kaise bani hai?', '`GET /api/architecture/{repo}/overview`', '`architecture/overview.py`, `architecture/Overview.tsx`'],
      ['Application Flow', 'Application kaise chalti hai?', 'purana flow view (`flow_view.py`), ab entry point se shuru', '`architecture/flow_view.py`, `ArchitectureApp.tsx`'],
      ['Key Files', 'Kaunsi files application ko chalati hain?', '`GET .../key-files` aur `GET .../file`', '`architecture/keyfiles.py`, `KeyFiles.tsx`'],
      ['Dependency Explorer', 'Poora structure, files, symbols, deployment', 'purane views: components, context, deployment', '`component_view.py`, `context_view.py`, `deployment_view.py`'],
    ),
    p('Graph sirf tab load hota hai jab Application Flow ya Explorer khule. `ArchitectureApp.tsx` mein effect pehle check karta hai: `if (tab === "overview" || tab === "files") return;`. Overview ka JSON ~17 KB hai, components graph ka ~128 KB (office repo).'),

    h2('B. RepoBlueprint interface ko kaise chalata hai', 'blueprint'),
    p('Blueprint ek validated JSON hai (`blueprint/models.py`): `inventory` (languages, frameworks, dependencies, files), `components`, `entry_points`, `data_stores`, `external_services`, `brokers`, `channels`, `infrastructure`, `symbols`, `relationships`, aur `evidence` (har fact ka file, line, rule). Naya code is analysis ko dobara nahi karta: `overview.py` aur `keyfiles.py` sirf **padhte** hain aur arrange karte hain. Koi LLM call nahi.'),
    code('python', `# api/routers/architecture.py
@router.get("/{repo_key}/overview")
async def get_overview(repo_key: str):
    from architecture.overview import build_overview
    return await _run(repo_key, lambda ix, _: build_overview(ix))`, 'naya endpoint: blueprint padho, page banao'),

    h2('C. Technology detection kaise hoti hai', 'tech'),
    p('`overview.technologies()` in sources se list banata hai, aur har entry ke saath evidence ids rakhta hai: (1) `inventory.languages` (file extensions se gine hue), (2) `inventory.frameworks`, (3) `inventory.dependencies` jinki `technology` pehchani gayi, (4) `data_stores` (engine, jaise PostgreSQL, aur client, jaise node-postgres), (5) `brokers`, (6) `external_services` jinka scope "external" hai, (7) `infrastructure` (Docker, GitHub Actions). Jis technology ke liye evidence nahi, wo dikhti hi nahi. Sirf language ko exception hai, aur wo "file extensions se" likha aata hai.'),
    callout('warn', 'Declared, imported, initialized, used: chaaron alag', 'package.json mein naam hona ("Declared only") ka matlab ye nahi ki code use karta hai. Blueprint har technology ko `usage_level` deta hai: declared < imported < initialized < operation. UI wahi shabd dikhata hai ("Used in an operation" tabhi jab code mein koi observed query ya request mili). Test: `test_declared_is_never_shown_as_used`. Infrastructure ka status hamesha "Configured, not observed running" hai, kyunki Dockerfile hone se container nahi chalta.'),
    table(['Evidence', 'UI mein kya likha aata hai', 'Example (office repo)'],
      ['manifest mein naam', 'Declared only', 'Tailwind CSS: package.json:63'],
      ['kisi file mein import', 'Imported in code', 'React: package.json:39 aur imports'],
      ['client/app ban gaya', 'Initialized', 'Flask in microblog'],
      ['query ya request dikhi', 'Used in an operation', 'PostgreSQL: scripts/supabase/…:56'],
    ),
    p('Duplicate se bachne ke liye: agar dependency ka naam kisi data store ya broker ke client se milta ho (jaise `redis` aur `redis-py`), to alag row nahi banti. Uska manifest evidence store wali row mein jud jaata hai.'),

    h2('D. Import, dependency aur actual usage mein fark', 'usage'),
    ul(
      '**Dependency:** manifest (`requirements.txt`, `package.json`) mein naam. Install hoga, par ye nahi pata ki koi code use karta hai.',
      '**Import:** kisi source file mein `import x`. Code us package tak pahunch sakta hai, par import hone se function chalta nahi.',
      '**Initialized:** client ya app object banta hai (`Flask(__name__)`, `create_engine(...)`).',
      '**Operation:** observed kaam: query, request, queue push. Sabse mazboot, par ye bhi static analysis hai: runtime mein ye line chali ya nahi, hum nahi jaante.',
    ),
    p('healthchecks par `psycopg` "declared" hai: requirements mein hai, par koi import nahi. Overview ke Observations mein likha aata hai "psycopg is declared but nothing uses it". Ye galat nahi, magar ho sakta hai Django use run time par load kare. Isliye hum "unused" nahi, "nothing in the analysed source uses it" likhte hain.'),

    h2('E. Core files kaise pehchani jaati hain', 'core'),
    p('`keyfiles.py` mein ek file ko **role** tabhi milta hai jab blueprint mein us file ke baare mein koi fact ho. Teen cheezein alag rakhi gayi hain: role (file kya karti hai), tier (kitni seedhi tarah application chalati hai, ek fixed table), aur resolution (established ya inferred, evidence se). Koi number wala "importance score" nahi hai.'),
    table(['Role', 'Kaunsa fact deta hai', 'Tier'],
      ['Application entry point', '`entry_points`: application_init, main_module, ui_mount, cli_command', '1'],
      ['API handler', 'verified `http_route` entry points', '1'],
      ['Routing', '`mounts` relationship (file mounts another file\'s routes)', '1'],
      ['Database access / Data model', '`data_stores[].usage.operation / initialized / definition` ke evidence ki file', '2'],
      ['External integration', '`external_services[].calling_symbols` ki file (scope internal nahi)', '2'],
      ['Messaging', 'brokers, channels, worker/consumer/scheduled entry points', '2'],
      ['Configuration', 'manifest se dependency evidence wali file', '3'],
      ['Infrastructure', '`infrastructure[].file`', '3'],
      ['Reached from an entry point', 'entry handler se <= 3 **established** `calls` step door', '4'],
    ),
    code('python', `# architecture/keyfiles.py
ROLES = {"entry": ("Application entry point", 1), "routing": ("Routing", 1), "api": ("API handler", 1), ...}

# order: tier, then application code before helper scripts, then number of evidenced roles, then path.
# No size, no connection counts.
out.sort(key=lambda r: (r["tier"], r["is_script"], -len(r["roles"]), r["path"]))`, 'ranking ka poora order'),
    callout('info', 'Jo role hum nahi dete', '"Core business logic" aur "Application state" blueprint se pehchane nahi ja sakte, isliye ye roles assign hi nahi hote. Page par saaf likha rehta hai. Kai logon ka sawaal hota hai "zyada connected file to important hogi?" Nahi: ek utility jo har jagah import ho wo "connected" hai par application ko chalati nahi. Isliye connection count sirf inspector mein orientation ke liye dikhta hai, ranking mein nahi (`test_ranking_uses_tiers_not_size_or_connections`).'),
    p('Jin files ka koi role nahi (jaise library ki saari source files), unhe "include files with no evidenced role" se dekha ja sakta hai. "No role" ka matlab "unimportant" nahi, matlab "evidence nahi mila".'),

    h2('F. Architectural components kaise bante hain', 'components'),
    p('Component ek directory ya project hai jise blueprint builder (`blueprint/components.py`) ne boundary rules se pehchana (jaise `pyproject.toml` ya `package.json` wali directory). Overview ka "System structure" in components ko `parent_id` se tree mein dikhata hai: path, kind (`guide._kind_of`: traits aur path se), docstring se quote kiya gaya responsibility (agar ho), top files, aur `depends_on` relationships. Responsibility kabhi generate nahi hoti: docstring ho to quote, nahi to khaali.'),

    h2('G. Application flow kaise bante hain', 'flow'),
    p('Application Flow purana `flow_view.py` hai. Ek entry point chuno (route, command, start-up code) aur dekho wahan se static `calls` aur `imports` se kya pahunch sakta hai, database, queue, ya bahari service tak. Naya sirf framing hai: page ke upar saaf likha hai ki arrows **kya call ho sakta hai** dikhate hain, **kis order mein chalta hai** nahi.'),
    ul(
      'Import ya route declaration ye nahi batati ki function chala.',
      'Ambiguous aur unresolved references arrow nahi banti; wo "uncertainties" mein alag listed hain.',
      'Jahan evidence khatam, flow wahin ruk jaati hai. Execution order kabhi invent nahi hota.',
    ),

    h2('H. Established aur inferred', 'resolution'),
    p('**Established:** source ya config file se ek fixed rule se nikla (AST se call, manifest se dependency). **Inferred:** documented heuristic, jaise frontend request ka route se milna ("method aur path ke saare segments exactly ek route se milte hain"). Inferred galat ho sakta hai, isliye UI mein alag likha jaata hai aur filter ho sakta hai. Key Files mein role ki resolution evidence ki confidence se aati hai (`_res`: sab evidence >= 0.85 to established).'),

    h2('I. Evidence UI se kaise judta hai', 'evidence'),
    ul(
      'Technology, component, observation, role: sab ke saath `evidence_ids` aate hain (`ev_...`).',
      'UI mein id par click karo to `GET /api/architecture/{repo}/source?evidence=...` file ki lines laata hai (secrets redacted, `parsing/extractors/redaction.py`).',
      'File inspector `GET .../file?path=` mein path blueprint ki file list mein hona zaroori hai: `../../etc/passwd` jaisa path 404 deta hai (test: `test_file_inspector_refuses_paths_the_analysis_does_not_hold`).',
      'GitHub links `Index.link()` banata hai aur sirf pinned snapshot par, commit SHA ke saath, branch ke saath kabhi nahi.',
      '"Ask about this" Q&A page kholta hai jisme question pehle se likha hota hai (`?view=workspace&q=...`). Retrieval aur citation checks Q&A ke wahi rehte hain.',
    ),

    h2('J. Static analysis ki limits', 'limits'),
    ul(
      'Runtime ki cheezein nahi dikhtin: reflection, dynamic import, computed URL, framework magic. Computed URL wali requests "destination not known" mein ginte hain.',
      'Blueprint ke parsers sab languages ko barabar nahi samajhte; jo file parse nahi hui uska role nahi milta.',
      'Overview ka intro sentence template se bana hai (counts aur detections). "Ye repo kya karti hai" ke liye hum README ka pehla prose paragraph **quote** karte hain (`readme_statement` in `overview.py`): badges, headings, lists aur code skip hote hain, text redact hota hai, kabhi paraphrase nahi. README mein prose na ho to kuch nahi dikhta.',
      'Test files default mein key files mein nahi aatin (ginti hoti hai). "include test files" se list ho sakti hain, bina role ke.',
      'Jo source file parse nahi hui, uska role nahi milta; Observations mein "N source files could not be parsed" likha aata hai.',
    ),

    h2('K. Badi repositories', 'scale'),
    ul(
      'Overview ek request, ~17 KB; graph load hi nahi hota.',
      'Key Files server par filter, sort aur page (`limit` 60) karta hai. Search hone par 250 ms debounce.',
      'Roles ek baar compute hote hain aur `Index` ke saath cache rehte hain (`ix._roles`, `ix._rows`); blueprint badle to naya `Index` banta hai.',
      'Pehli request par healthchecks (619 files) ka overview ~2.8 s laga (blueprint load + calls ka BFS), uske baad ~0.02 s.',
      'Dependency Explorer purani limits ke saath hi chalta hai (node cap, collapsed groups).',
    ),

    h2('L. Interview sawaal', 'interview'),
    qa(
      { level: 'basic', q: 'Architecture tab ka default screen graph kyun nahi?', a: 'Graph structure dikhata hai, par pehle 30 second ke sawaal (technology, bade hisse, important files, start kahan) ka jawab nahi deta. Overview deta hai; graph advanced explorer ban gaya.' },
      { level: 'intermediate', q: 'Kya naya analysis engine banaya?', a: 'Nahi. overview.py aur keyfiles.py sirf validated RepoBlueprint padhte hain. Koi LLM nahi, koi naya parser nahi.' },
      { level: 'intermediate', q: 'package.json mein library hai to technology signature mein kyun?', a: 'Dikhti hai, par "Declared only" ke saath. Use "used" tabhi likhte hain jab blueprint mein operation-level evidence ho.' },
      { level: 'intermediate', q: 'Key file kaise chuni jaati hai?', a: 'Jab blueprint mein us file ke baare mein fact ho: entry point, route, mount, data operation, integration, config, infra, ya entry se established calls se pahunchi. Order: tier, helper scripts baad mein, evidenced roles ki ginti, path.' },
      { level: 'follow-up', q: 'Zyada connections wali file ko upar kyun nahi rakha?', a: 'Connection count popularity batata hai, application chalane mein role nahi. Ek helper har jagah import ho sakta hai. Test confirm karta hai ki degree badalne se order nahi badalta.' },
      { level: 'follow-up', q: '"Business logic" role kyun nahi?', a: 'Koi deterministic evidence nahi hai jo kisi file ko business logic kahe. Ye guess hota. Page par saaf likha hai ki ye role assign nahi hote.' },
      { level: 'follow-up', q: 'Established aur inferred mein kya fark?', a: 'Established: fixed rule se source ya config se. Inferred: documented heuristic, jaise path matching. UI dono alag dikhata hai.' },
      { level: 'follow-up', q: 'File inspector se koi bhi file padhi ja sakti hai?', a: 'Nahi. Path blueprint ki file list mein hona chahiye, resolve karke `files/` ke andar rehna chahiye, aur text redact hota hai.' },
      { level: 'follow-up', q: 'Library repository mein Key Files khaali kyun?', a: 'Library mein entry points ya routes nahi hote. Honest jawab: koi role evidence nahi. Isliye "files with no evidenced role" dikhane ka option aur auto-fallback hai.' },
      { level: 'follow-up', q: 'Overview ka intro sentence kya AI likhta hai?', a: 'Nahi, template hai: file counts, traits, entry point counts, data stores, external services. Page par likha hai "not a description written by a model".' },
    ),
  ],
};
