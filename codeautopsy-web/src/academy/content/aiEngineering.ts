import type { Page } from '../types';
import { callout, h2, p, qa, table, ul } from '../h';

/** Same twelve topics as project-records/AI_ENGINEERING_OVERVIEW.md, in simple Roman Hinglish. */
export const aiEngineering: Page = {
  slug: 'ai-engineering',
  nav: 'AI engineering overview',
  title: 'Sawaal se jawab tak: poora AI system',
  status: 'implemented',
  summary: 'Ingestion se citation tak baarah hisse: har ek kya karta hai, kyun hai, aur kis baat ki guarantee nahi deta.',
  requires: ['product-journey'],
  syncedWith: '2026-12-25',
  blocks: [
    h2('A. Ek line mein', 'short'),
    p('Code ko ek fixed commit par download karo, function ke hisaab se tukde karo, sawaal se milte tukde dhoondho, model ko **sirf wahi** dikhao, aur jawab ke saath asli lines do. Isi ko **RAG** (Retrieval-Augmented Generation) kehte hain.'),

    h2('B. Taiyaari: sawaal se pehle', 'prepare'),
    table(['Hissa', 'Kya aur kyun', 'Limit'],
      ['1. Ingestion', 'Ek commit ki files, SHA ke saath. Sab ek hi version dekhein tabhi citation check ho sakti hai. `ingestion/`', 'Badi aur binary files chhoot jaati hain'],
      ['2. Parsing', 'Tree-sitter se functions, calls, routes. Rule se mila fact dobara check ho sakta hai. `parsing/`, `blueprint/`', 'Code chalta nahi; kuch calls sirf andaaza hain aur waise hi likhe jaate hain'],
      ['3. Chunking', 'Function aur class par kaatna, line numbers ke saath. `chunking/`', 'README index mein nahi hai'],
      ['4. Embeddings', 'Matlab ko numbers mein badalna: alag shabd, same matlab bhi mil jaata hai. `chunking/embedder.py`', 'Chhota general model, code par train nahi hua'],
    ),

    h2('C. Dhoondhna', 'search'),
    ul(
      '**5. Keyword search (BM25)**: developer exact naam likhta hai. Tokenizer `getUserName` ko get, user, name mein todta hai.',
      '**6. Fusion (RRF)**: do lists ko **rank** se milaate hain, score se nahi, kyunki dono ke score alag scale par hain. Reranker bana hua hai par band hai: wo pehle se likhe rule ko paar nahi kar paya aur 0.7 second jodta tha.',
    ),
    callout('info', 'Measured, guess nahi', 'Reranker band karne se held-out score thoda **kam** hua, aur ye docs mein likha hai. Speed ke liye quality ka trade-off chhupana nahi chahiye: project-records/evaluation/RETRIEVAL_BENCHMARK.md.'),

    h2('D. Jawab likhna', 'answer'),
    ul(
      '**7. Context aur conversation**: chune hue tukde aur pichhle turns, token budget ke andar. "Ye kya return karta hai?" bina pichhle sawaal ke samajh nahi aata, isliye search se pehle uska subject likh diya jaata hai.',
      '**8. Model**: Ollama, Gemini ya Groq. Local chuna to sawaal cloud par **kabhi** nahi jaata, chahe local model band ho.',
      '**9. Grounding**: citation retrieved chunk se banti hai, model ke likhe text se nahi. Routes, naam aur numbers code se literally milaaye jaate hain; jo na mile uske liye note aata hai, sentence chupke se badalta nahi. Mana karne par koi source nahi dikhta.',
    ),
    callout('warn', 'Citation proof nahi hai', 'File aur lines asli hain, ye pakka hai. Jawab ne unhe sahi samjha, ye pakka nahi. Isliye source panel jawab ke bilkul bagal mein khulta hai.'),

    h2('E. Jahan model ki zaroorat hi nahi', 'no-model'),
    p('**10. Overview** bina LLM ke banta hai (`architecture/brief.py`): stack, important files aur flow analysis mein pehle se hain. "Ye project kya karta hai?" ka jawab README ka quote hai, uski line ke saath. Jo cheez pata hai use model se dobara puchhna sirf galti ka mauka hai.'),
    p('**11. Evaluation aur safety**: settings development questions par tune hoti hain, held-out par nahi, aur rule result dekhne se **pehle** likha jaata hai. Repo ka text hamesha untrusted hai: screen par plain text, secrets masked, file path manifest se check.'),

    p('**12. Stop**: browser se Ollama tak request sach mein band hoti hai. Follow-ups, guard aur Stop ka poora kissa agle page par hai: **Bharosemand jawab**.'),

    h2('F. Interview sawaal', 'interview'),
    qa(
      { level: 'basic', q: 'RAG kyun, poora repo model ko kyun nahi de dete?', a: 'Context limit, cost aur dhyaan bhatakna. Kam aur sahi tukde behtar jawab dete hain, aur unhi se citation milti hai.' },
      { level: 'intermediate', q: 'Hybrid search kyun?', a: 'Embeddings matlab pakadte hain par exact naam dhundhla kar dete hain; BM25 ulta. Rank fusion dono ka fayda deta hai bina score calibrate kiye.' },
      { level: 'intermediate', q: 'Hallucination kaise kam karte ho?', a: 'Sirf retrieved code, citations code se bani hui, exact naam aur routes ki literal check, aur saaf refusal. Khatam nahi hoti, isliye user ko source dikhate hain.' },
      { level: 'follow-up', q: 'Follow-up sawaal mein ab bhi kya kamzor hai?', a: 'Subject rules se nikalta hai, aur sirf English mein. Do subject hon to system poochh leta hai. Aur sahi query ke baad bhi search sahi code chhod sakta hai.' },
    ),
  ],
};
