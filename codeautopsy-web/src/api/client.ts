/**
 * api/client.ts — REST API client for FastAPI backend integration
 * 
 * Phase 8: Connects React frontend directly to FastAPI REST gateway.
 *
 * All backend calls go through `apiClient`. `API_BASE` is hard-coded to http://localhost:8000/api
 * (no environment override), so a deployed frontend needs this constant changed.
 * Long-running operations (ingest/parse/chunk/diagram/story) return a `JobResponse`; callers poll
 * `apiClient.pollJob(jobId)` (see hooks/useJobPoller.ts) instead of waiting on the request.
 */

import type { ArchitectureView, Evidence, Excerpt, SearchHit, ViewQuery } from "../architecture/types";
import type { StoryEnvelope } from "../components/Story/types";

const API_BASE = "http://localhost:8000/api";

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
}

export interface QAResponse {
  answer: string;
  citations: Citation[];
  session_id: string;
  tokens_used: number;
  confidence: "high" | "medium" | "low";
}

/** A backend answer other than 2xx. `status` lets a screen offer the right next step. */
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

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

  searchArchitecture: (repoKey: string, q: string) =>
    get<{ hits: SearchHit[] }>(`/architecture/${encodeURIComponent(repoKey)}/search?${new URLSearchParams({ q })}`),

  // Phase 1: Ingestion
  ingestRepo: async (githubUrl: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/repos/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ github_url: githubUrl, force }),
    });
    if (!res.ok) throw new Error(await getErrorMessage(res));
    return res.json();
  },

  listRepos: async (): Promise<{ repos: RepoSummary[] }> => {
    const res = await fetch(`${API_BASE}/repos`);
    if (!res.ok) throw new Error("Failed to fetch repositories.");
    return res.json();
  },

  getRepoDetail: async (repoKey: string): Promise<RepoDetailResponse> => {
    const res = await fetch(`${API_BASE}/repos/${repoKey}`);
    if (!res.ok) throw new Error("Failed to fetch repository details.");
    return res.json();
  },

  // Phase 2: Parsing
  parseRepo: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/parse`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw new Error(await getErrorMessage(res));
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
    if (!res.ok) throw new Error(await getErrorMessage(res));
    return res.json();
  },

  // Phase 4: RAG Q&A
  askQuestion: async (repoKey: string, question: string, sessionId?: string): Promise<QAResponse> => {
    const res = await fetch(`${API_BASE}/qa`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, question, session_id: sessionId }),
    });
    if (!res.ok) throw new Error(await getErrorMessage(res));
    return res.json();
  },

  // Phase 6: Diagram
  generateDiagram: async (repoKey: string, force = false): Promise<JobResponse> => {
    const res = await fetch(`${API_BASE}/diagram`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw new Error(await getErrorMessage(res));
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
      body: JSON.stringify({ repo_key: repoKey, force }),
    });
    if (!res.ok) throw new Error(await getErrorMessage(res));
    return res.json();
  },

  /** The stored story and whether it still describes the current analysis (`available: false` when there is none). */
  getStory: (repoKey: string) => get<StoryEnvelope>(`/story/${encodeURIComponent(repoKey)}`),

  // Jobs Manager Status Polling
  pollJob: async (jobId: string): Promise<JobStatusResponse> => {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`);
    if (!res.ok) throw new Error("Job polling request failed.");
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
