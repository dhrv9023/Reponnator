import type { Page } from '../types';
import { callout, h2, p, table } from '../h';

export const roadmap: Page = {
  slug: 'roadmap',
  nav: 'Roadmap & status',
  title: 'Engineering Roadmap',
  status: 'implemented',
  summary: 'Saari phases, unki dependencies aur real implementation status — kaunsi baat code mein hai aur kaunsi sirf plan hai.',
  requires: [],
  syncedWith: '2026-12-17',
  blocks: [
    callout('info', 'Rule', 'Ek phase tabhi "Implemented" hai jab uska code repo mein ho, tests chale hon, aur uska Academy page real code se likha gaya ho. Sirf page ban jaana implementation nahi hai.'),
    h2('Phases', 'phases'),
    { t: 'roadmap' },
    h2('Latest verified test run (2026-12-17, after Phase 4)', 'tests'),
    p('Command: `codeautopsy/venv/Scripts/python.exe -m pytest codeautopsy/tests --ignore=codeautopsy/tests/test_phase3.py -k "not Integration"`'),
    table(['File', 'Result'],
      ['**Whole-suite run**', '**674 passed, 9 deselected, 0 failed** (+5 of the 9 run separately: passed)'],
      ['test_phase4_architecture.py (Phase 4)', '107 passed'],
      ['Browser checks, architecture workspace', '108 of 108'],
      ['test_phase3_blueprint.py (Phase 3)', '115 passed'],
      ['test_evidence_extractors.py (Phase 2)', '100 passed'],
      ['test_phase1b_resolution.py / test_phase1b_entrypoints.py', '48 + 23 passed'],
      ['test_phase1a_metrics.py', '50 passed'],
      ['test_phase0_graph.py', '28 passed'],
      ['test_phase4.py::TestRAGPipelineIntegration (4 tests)', '**Not run** — live Gemini API call'],
      ['test_phase3.py (26 tests)', '**Not run** — real `data/repos/pallets__itsdangerous` ko dobara chunk karta hai'],
    ),
    callout('warn', 'Not run, and why', 'Poori suite pass hone ka claim mat karo: 4 tests ko live LLM API chahiye aur test_phase3 real repository data likhta hai. Dhyaan: `test_phase2.py` purani file hai (parser), Phase 2 evidence ke tests `test_evidence_extractors.py` mein hain. Waise hi `test_phase3.py` purani chunking file hai; Phase 3 ke tests `test_phase3_blueprint.py` mein hain. `test_phase4.py` purani RAG file hai; Phase 4 ke tests `test_phase4_architecture.py` mein.'),
    h2('Dependency order', 'order'),
    p('Phase 0 → 1A → 1B → 2 → 3 → (4, 5, 6 parallel ho sakte hain jab 3 ready ho) → 7 → 8. Phase 7 (evaluation) ke bina 4–6 ki quality claim nahi ki ja sakti, isliye har phase mein apne tests hote hain aur 7 unhe benchmark mein jodta hai.'),
  ],
};
