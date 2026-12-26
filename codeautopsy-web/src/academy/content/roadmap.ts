import type { Page } from '../types';
import { callout, h2, p } from '../h';

export const roadmap: Page = {
  slug: 'roadmap',
  nav: 'Roadmap & status',
  title: 'Engineering Roadmap',
  status: 'implemented',
  summary: 'Saari phases, unki dependencies aur real implementation status — kaunsi baat code mein hai aur kaunsi sirf plan hai.',
  requires: [],
  syncedWith: '2026-12-20',
  blocks: [
    callout('info', 'Rule', 'Ek phase tabhi "Implemented" hai jab uska code repo mein ho, tests chale hon, aur uska Academy page real code se likha gaya ho. Sirf page ban jaana implementation nahi hai.'),
    h2('Phases', 'phases'),
    { t: 'roadmap' },
    h2('Latest verified test run (2026-12-20, after Phase 5)', 'tests'),
    p('Command: `codeautopsy/venv/Scripts/python.exe -m pytest` — **1004 passed, 0 skipped, 0 failed**. Sirf fake LLM; koi test ingested repository nahi maangta.'),
    callout('warn', 'Kya verify nahi hua', 'Real Gemini/Groq story generation current code par validated nahi. Phase 6, 7, 8 **Planned** hain. Application local development ke liye hai, production-ready nahi.'),
    h2('Dependency order', 'order'),
    p('Phase 0 → 1A → 1B → 2 → 3 → (4, 5, 6 parallel ho sakte hain jab 3 ready ho) → 7 → 8. Phase 7 (evaluation) ke bina 4–6 ki quality claim nahi ki ja sakti, isliye har phase mein apne tests hote hain aur 7 unhe benchmark mein jodta hai.'),
  ],
};
