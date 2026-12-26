import type { Page } from '../types';
import { callout, h2, p, qa, table, ul } from '../h';

/** What makes an answer dependable, and where that ends.  Numbers: project-records/evaluation/QA_RELIABILITY_EVALUATION.md. */
export const reliability: Page = {
  slug: 'answer-reliability',
  nav: 'Bharosemand jawab',
  title: 'Bharosemand jawab: citation, follow-up, guard aur Stop',
  status: 'implemented',
  summary: 'Ek galat route se shuru hui kahaani: sahi citation ke saath galat jawab kaise aaya, aur kya theek hua, kya nahi.',
  requires: ['ai-engineering'],
  syncedWith: '2026-12-25',
  blocks: [
    h2('A. Ek asli galti', 'mistake'),
    p('Sawaal tha: "User.follow ko kaunsa route call karta hai?" Model bola `/main/follow/<username>`. Code mein hai `/follow/<username>`, sirf POST. Citation bilkul sahi function par thi.'),
    p('Wajah model nahi, **hum** the: index mein `@bp.route` likha tha, path ke bina. Model ko path kabhi dikha hi nahi, to usne andaaza lagaya. Ab `rag/exact_source.py` chune hue function ko stored file se dobara padhta hai, decorators aur registered route ke saath.'),

    h2('B. Teen alag baatein', 'three'),
    table(['Baat', 'Matlab', 'Guarantee?'],
      ['Citation integrity', 'File aur lines us commit mein sach mein hain', 'Haan, code check karta hai'],
      ['Citation support', 'Wo lines wahi dikhaati hain jo sentence bolta hai', 'Nahi, guard thodi madad karta hai'],
      ['Correctness', 'Baat repo ke baare mein sach hai', 'Nahi, source kholkar dekho'],
    ),
    p('Isliye review **har claim** ka alag hota hai. "Jawab theek lag raha hai" kaafi nahi: paanch sahi sentences ke beech ek galat route chhup jaata hai.'),

    h2('C. Follow-up: "it" ko search kaise karein?', 'follow-up'),
    p('Which route calls it? → Pichhle sawaal ka subject: User.follow → Which route calls User.follow? → Nayi search → Naya code'),
    ul(
      '`rag/followup.py` ye rules se karta hai. Koi extra model call nahi, isliye same baat-cheet se hamesha same query.',
      'Naya subject aaya to purana chhoot jaata hai, warna purani baat nayi search par haavi ho jaati.',
      'Do subject hon ("Compare A and B", phir "What does it return?") to system **poochhta hai**, tukka nahi lagata.',
    ),
    callout('warn', 'Purana jawab saboot nahi hai', 'Pichhla jawab galat ho sakta hai. Agar model use padhe, to galti sach ban kar dohraayi jaati hai. Isliye model ko pichhle **sawaal** milte hain, jawab nahi. Test: `test_a_wrong_earlier_answer_is_not_shown_to_the_model`.'),

    h2('D. Guard kya karta hai, aur kahan chookta hai', 'guard'),
    ul(
      '**Exact check** (`rag/exact_facts.py`): route, naam, number aur quoted code sach mein mile hue code mein likhe hain?',
      '**Entailment model**: kya code ka tukda sentence ko support karta hai? Threshold 0.55, badla nahi gaya.',
      'Na mile to **note** aata hai. Sentence na hatta hai, na chupke se badalta hai.',
    ),
    table(['40 sentences, 14 jawab', 'Pehle', 'Ab'],
      ['Sach sentences jo gayab hue (26 mein se)', '8', '0'],
      ['Galat sentences jo bina kisi nishaan ke dikhe (14 mein se)', '6', '3'],
      ['Galat sentences jinhe naam lekar pakda', '0', '11'],
    ),
    p('Sauda samjho: pehle wala guard 8 galat sentences **hata** deta tha, ab wale dikhte hain, note ke saath. "gzip" ki jagah "zlib" jaisi galti, bina backticks ke, abhi bhi chhoot jaati hai. "Mile hue code mein nahi likha" ka matlab "galat" nahi hai.'),

    h2('E. Stop ka matlab sach mein stop', 'stop'),
    p('Stop button → AbortController → Connection band → Server ka watcher → CancelToken → Ollama ruk gaya'),
    p('Agar sirf browser intezaar chhod de, to GPU purane sawaal par laga rehta hai. Asli test mein Stop ke baad Ollama ki request beech mein tooti aur GPU 97% se 0% par aaya. Code: `rag/cancellation.py`, test: `tests/test_cancellation.py`.'),
    p('**Limit:** jo search ya scoring step shuru ho chuka, wo poora hota hai (sabse lamba 4.6 second).'),

    h2('F. Pehli baar wala test kyun alag hai', 'first-time'),
    p('Developer ke computer par repo, index aur cache pehle se hote hain. Naye user ke paas kuch nahi hota. Isliye khaali data folder, asli GitHub repo aur asli browser se poora safar chalaya, aur beech mein backend band karke "Retry" bhi dabaya. Script: `codeautopsy-web/scripts/journey-check.mjs`.'),

    h2('G. Chhote model ki seema', 'limits'),
    p('3B model sahi code dekhkar bhi galat bol sakta hai: "following" ko "followers" likh diya, aur guard ne use 0.98 score diya. Hallucination khatam nahi hui. Kam hui hai, aur source ek click door hai.'),

    h2('H. Interview sawaal', 'interview'),
    qa(
      { level: 'basic', q: 'Citation sahi hai to jawab sahi hai?', a: 'Nahi. Citation batati hai kahan dekhna hai. Lines asli hain, par model unhe galat samajh sakta hai.' },
      { level: 'intermediate', q: 'Query rewriting LLM se kyun nahi ki?', a: 'Rules ne test matrix paas kar liya. LLM se latency badhti, aur wo khud naam bana sakta tha. Zaroorat dikhegi tab jodenge.' },
      { level: 'intermediate', q: 'Unsupported sentence delete kyun nahi karte?', a: 'Entailment model code par kamzor hai: sach ke aadhe sentences ko bhi low score deta hai. Delete karne se sach gaya aur bache hue sentence ka matlab badla.' },
      { level: 'follow-up', q: 'Cancellation mein BaseException kyun?', a: 'Raaste mein kai `except Exception` retry aur fallback karte hain. `Cancelled` unse nikal jaata hai, warna roka hua sawaal dobara bhej diya jaata.' },
    ),
  ],
};
