/**
 * api/client.ts — REST API client for FastAPI backend integration
 * 
 * Phase 8: Connects React frontend directly to FastAPI REST gateway.
 *
 * All backend calls go through `apiClient`. `API_BASE` is http://localhost:8000/api unless `VITE_API_BASE` is set at build time;
 * the Docker image sets it to /api, which nginx forwards to the backend.
 * Long-running operations (ingest/parse/chunk/diagram/story) return a `JobResponse`; callers poll
 * `apiClient.pollJob(jobId)` (see hooks/useJobPoller.ts) instead of waiting on the request.
 */

import type { ArchitectureView, Evidence, Excerpt, SearchHit, ViewQuery } from "../architecture/types";
import type { StoryEnvelope } from "../components/Story/types";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000/api";

export interface Link { file: string; start_line: number | null; end_line: number | null; url: string | null }
export interface Technology {
  name: string; version: string | null; category: string; level: string; status: string; rank: number; meaning: string; note: string | null; where: Link[]; evidence_ids: string[]; evidence_total: number; strength: string;
}
export interface StructureNode {
  id: string; name: string; path: string; depth: number; kind: string; type: string; responsibility: string | null; traits: string[]; files: number; symbols: number;
  key_files: { path: string; role: string }[]; systems: string[]; depends_on: { id: string; name: string; resolution: string }[]; why: string; evidence_ids: string[]; strength: string; resolution: string; warnings: string[]; link: Link | null;
}
export interface CorePreview { path: string; language: string; what: string; why: string; tier: number; resolution: string; strength: string; link: Link; role: string }
export interface Observation { id: string; title: string; detail: string; evidence_ids: string[]; tab: 'overview' | 'flow' | 'files' | 'explorer' }
export interface ArchOverview {
  intro: { repo: string; summary: string; commit_sha: string | null; pinned: boolean; url: string; languages: { name: string; files: number }[]; counts: Record<string, number>; status: string; status_reasons: string[]; warning: string | null; summary_note: string; readme: { text: string; source: Link } | null };
  technologies: { items: Technology[]; other_dependencies: { name: string; level: string; status: string }[]; other_dependencies_total: number; rules: string };
  structure: { nodes: StructureNode[]; omitted: number; total_components: number; note: string };
  core_files: { preview: CorePreview[]; total: number };
  observations: Observation[];
}
export interface FileRole { role: string; label: string; why: string[]; resolution: string; evidence_ids: string[]; evidence_total: number }
export interface KeyFile {
  path: string; language: string; component: string; component_id: string; kind: string; tier: number; tier_label: string; is_script: boolean; resolution: string; strength: string; what: string; why: string;
  roles: FileRole[]; symbols: number; link: Link;
}
export interface KeyFiles {
  total: number; matched: number; without_role: number; offset: number; files: KeyFile[]; facets: { role: string; label: string; tier: number; count: number }[]; tiers: Record<string, string>; test_files: number; not_assigned: string;
}
export interface FileNeighbour { path: string; types: Record<string, number>; established: number; inferred: number }
export interface FileDetail {
  path: string; language: string; context: string; kind: string; link: Link; row: KeyFile | null; symbols: { name: string; kind: string; source: Link }[]; symbols_total: number;
  excerpt: { first_line: number; lines: string[]; total_lines: number; truncated: boolean } | null; outgoing: FileNeighbour[]; incoming: FileNeighbour[]; systems: string[]; related: string[];
  evidence: { id: string; rule: string; meaning: string | null; provenance: string; strength: string; source: Link | null }[]; not_a_role: string;
}

export interface JobResponse {
  job_id: string;
  status: string;
  repo_key: string;
}

export interface JobStatusResponse {
  job_id: string;
  phase: string;
  repo_key: string;
  status: string;
  progress_percent: number;
  current_step: string | null;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
}

export interface RepoSummary {
  repo_key: string;
  owner: string;
  name: string;
  total_files: number;
  primary_language: string;
  ingested_at: string;
  phases_complete: string[];
}

export interface RepoDetailResponse {
  repo_key: string;
  owner: string;
  name: string;
  branch: string;
  total_files: number;
  total_bytes: number;
  primary_language: string;
  languages: Record<string, number>;
  ingested_at: string;
  phases_complete: string[];
}

export interface ParseResponse {
  repo_key: string;
  total_functions: number;
  total_classes: number;
  call_edges: number;
  detected_patterns: string[];
  entry_points: string[];
  parse_duration_seconds: number;
  files_parsed: number;
  files_failed: number;
}

export interface NodeMetadata {
  id: string;
  label: string;
  type: "entry_point" | "core_utility" | "module";
  functions: string[];
  classes: string[];
  call_count: number;
}

export interface DiagramResponse {
  mermaid_syntax: string;
  node_count: number;
  edge_count: number;
  metadata: NodeMetadata[];
}

export interface Citation {
  filename: string;
  line_start: number | null;
  line_end: number | null;
  snippet: string | null;
  symbol?: string | null;
  chunk_id?: string | null;
  commit_sha?: string | null;
  source_url?: string | null;
  /** the answer names this file or symbol; otherwise search found it and it only shares words with the answer */
  named?: boolean;
}

/** Lines of one ingested file. Secrets are masked by the backend. */
export interface SourceWindow { path: string; language: string; commit_sha: string | null; source_url: string | null; first_line: number; lines: string[]; total_lines: number }

/** The repository Overview (architecture/brief.py). `basis`: a rule found it, the README says it, or a convention suggests it. */
export type Basis = 'established' | 'documented' | 'inferred';
export interface StackItem { name: string; basis: string; source: Link | null }
export interface Brief {
  repo: string; url: string; commit_sha: string | null; pinned: boolean;
  about: { description: string | null; readme: { text: string; source: Link } | null; code: string | null };
  stack: { groups: { title: string; items: StackItem[] }[]; more: StackItem[] };
  files: { path: string; role: string; why: string; basis: Basis; source: Link }[];
  how: { steps: { title: string; text: string; basis: Basis; sources: Link[] }[]; trace: { steps: { label: string; kind: 'route' | 'function' | 'store'; source: Link | null }[]; verb: string } | null };
  structure: { path: string; depth: number; files: number; note: string | null }[];
  questions: string[];
  limits: string[];
}

export interface QAResponse {
  answer: string;
  citations: Citation[];
  session_id: string;
  tokens_used: number;
  confidence: "high" | "medium" | "low";
  /** evidence_only: no model answered, so only the places found are returned. clarify: the answer asks what the question refers to. */
  mode?: "answer" | "insufficient" | "evidence_only" | "clarify";
  /** evidence_only: why no model answered */
  reason?: "timeout" | "model_missing" | "model_unavailable" | "key_missing" | "key_refused" | "quota" | "busy" | "bad_answer" | null;
}

/** A backend answer other than 2xx. `status` lets a screen offer the right next step. `cloudModel` (428): agree to it first; nothing was sent. */
export class ApiError extends Error {
  constructor(public status: number, message: string, public cloudModel?: string) { super(message); }
}

/** A failed request with the backend's message and status. */
async function fail(res: Response): Promise<ApiError> {
  const cloud = res.status === 428 ? await res.clone().json().then((b) => b.cloud_model as string, () => undefined) : undefined;
  return new ApiError(res.status, await getErrorMessage(res), cloud);
}

/** The cloud model the reader agreed to use, in this browser tab only. Another model asks again. */
const CONSENT = 'codeautopsy:cloud-consent';
let agreed: string | undefined;
export const agreeToCloud = (model: string) => { agreed = model; try { sessionStorage.setItem(CONSENT, model); } catch { /* kept until the page closes */ } };
const cloudConsent = () => { try { return sessionStorage.getItem(CONSENT) ?? agreed; } catch { return agreed; } };

/** GET with errors that keep their status code. Network failures stay plain errors. */
async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new ApiError(res.status, await getErrorMessage(res));
  return res.json();
}

function architectureParams(q: ViewQuery): URLSearchParams {
  const p = new URLSearchParams({ view: q.view });
  for (const id of q.expanded ?? []) p.append("expanded", id);
  if (q.entry) p.set("entry", q.entry);
  if (q.layer) p.set("layer", q.layer);
  return p;
}

export const apiClient = {
  // Architecture views (Phase 4): projections of the validated RepoBlueprint
  getArchitecture: (repoKey: string, q: ViewQuery) =>
    get<ArchitectureView>(`/architecture/${encodeURIComponent(repoKey)}?${architectureParams(q)}`),

  getArchitectureEvidence: (repoKey: string, q: ViewQuery, item: string, offset: number) => {
    const p = architectureParams(q);
    p.set("item", item);
    p.set("offset", String(offset));
    return get<{ total: number; evidence: Evidence[] }>(`/architecture/${encodeURIComponent(repoKey)}/evidence?${p}`);
  },

  getArchitectureSource: (repoKey: string, evidence: string) =>
    get<Excerpt>(`/architecture/${encodeURIComponent(repoKey)}/source?${new URLSearchParams({ evidence })}`),

  getBrief: (repoKey: string) => get<Brief>(`/architecture/${encodeURIComponent(repoKey)}/brief`),

  getSource: (repoKey: string, path: string, start?: number | null, end?: number | null) => {
    const p = new URLSearchParams({ path });
    if (start) p.set('start', String(start));
    if (end) p.set('end', String(end));
    return get<SourceWindow>(`/repos/${encodeURIComponent(repoKey)}/source?${p}`);
  },

  getArchOverview: (repoKey: string) => get<ArchOverview>(`/architecture/${encodeURIComponent(repoKey)}/overview`),
  getKeyFiles: (repoKey: string, o: { q?: string; role?: string; sort?: string; offset?: number; limit?: number; everything?: boolean; tests?: boolean }) => {
    const p = new URLSearchParams();
    if (o.q) p.set('q', o.q);
    if (o.role) p.set('role', o.role);
    if (o.sort) p.set('sort', o.sort);
    if (o.offset) p.set('offset', String(o.offset));
    if (o.limit) p.set('limit', String(o.limit));
    if (o.everything) p.set('everything', 'true');
    if (o.tests) p.set('tests', 'true');
    return get<KeyFiles>(`/architecture/${encodeURIComponent(repoKey)}/key-files?${p}`);
  },
  getArchFile: (repoKey: string, path: string) => get<FileDetail>(`/architecture/${encodeURIComponent(repoKey)}/file?${new URLSearchParams({ path })}`),

  searchArchitecture: (repoKey: string, q: string) =>
    get<{ hits: SearchHit[] }>(`/architecture/${encodeURIComponent(repoKey)}/search?${new URLSearchParams({ q })}`),

  // Phase 1: Ingestion
  ingestRepo: async (githubUrl: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/repos/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ github_url: githubUrl, force }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  listRepos: async (): Promise<{ repos: RepoSummary[] }> => {
    const res = await fetch(`${API_BASE}/repos`);
    if (!res.ok) throw new Error("Failed to fetch repositories.");
    return res.json();
  },

  getRepoDetail: (repoKey: string) => get<RepoDetailResponse>(`/repos/${encodeURIComponent(repoKey)}`),

  /** Jobs of one repository, or of all of them. */
  listJobs: (repoKey?: string) => get<JobStatusResponse[]>(`/jobs${repoKey ? `?${new URLSearchParams({ repo_key: repoKey })}` : ''}`),

  // Phase 2: Parsing
  parseRepo: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/parse`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  getParseDetail: async (repoKey: string): Promise<ParseResponse> => {
    const res = await fetch(`${API_BASE}/parse/${repoKey}`);
    if (!res.ok) throw new Error("Failed to fetch parse summary.");
    return res.json();
  },

  // Phase 3: Chunking & Embeddings
  chunkRepo: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/chunk`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  // Help chat: the backend calls the language model
  askHelp: async (question: string): Promise<{ answer: string }> => {
    const res = await fetch(`${API_BASE}/help/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  // Phase 4: RAG Q&A
  askQuestion: async (repoKey: string, question: string, sessionId?: string, signal?: AbortSignal): Promise<QAResponse> => {
    const res = await fetch(`${API_BASE}/qa`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, question, session_id: sessionId, cloud_consent: cloudConsent() }),
      signal,
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  // Phase 6: Diagram
  generateDiagram: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/diagram`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  getDiagramDetail: async (repoKey: string): Promise<DiagramResponse> => {
    const res = await fetch(`${API_BASE}/diagram/${repoKey}`);
    if (!res.ok) throw new Error("Failed to fetch diagram.");
    return res.json();
  },

  // Phase 5: evidence-backed story (claims tied to facts and evidence; replaces the Phase 7 narrative)
  generateStory: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/story`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force, cloud_consent: cloudConsent() }),
    });
    if (!res.ok) throw await fail(res);
    return res.json();
  },

  /** The stored story and whether it still describes the current analysis (`available: false` when there is none). */
  getStory: (repoKey: string) => get<StoryEnvelope>(`/story/${encodeURIComponent(repoKey)}`),

  // Jobs Manager Status Polling
  pollJob: async (jobId: string): Promise<JobStatusResponse> => {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`);
    if (!res.ok) throw await fail(res);
    return res.json();
  },
};

// Extractor helper for API error descriptions
async function getErrorMessage(response: Response): Promise<string> {
  try {
    const err = await response.json();
    return err.message || err.detail || response.statusText;
  } catch {
    return `HTTP ${response.status}: ${response.statusText}`;
  }
}
