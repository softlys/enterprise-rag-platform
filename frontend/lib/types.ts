export type User = { id: string; email: string; role: "admin" | "user" };
export type Workspace = { initialized: boolean; requires_token: boolean };
export type Base = {
  id: string;
  name: string;
  description: string;
  strategy: "fixed" | "recursive" | "token" | "paragraph";
  chunk_size: number;
  overlap: number;
  role: "owner" | "editor" | "viewer";
  document_count: number;
  chunk_count: number;
  created_at: string;
};
export type Member = { id: string; email: string; role: Base["role"] };
export type Doc = {
  id: string;
  base_id: string;
  filename: string;
  status: "uploaded" | "queued" | "processing" | "indexed" | "failed";
  size_bytes: number;
  chunk_count: number;
  version: number;
  created_at: string;
  error: string | null;
  collection: string;
  metadata: Record<string, string>;
};
export type Chunk = {
  id: string;
  text: string;
  page: number | null;
  location: string;
  position: number;
};
export type HistoryItem = { status: Doc["status"]; created_at: string; detail: string };
export type Source = {
  chunk_id: string;
  document_id: string;
  filename: string;
  page: number | null;
  location: string;
  excerpt: string;
  score: number;
  dense_score: number | null;
  bm25_score: number | null;
  rerank_score: number | null;
};
export type Settings = {
  mode: "dense" | "bm25" | "hybrid";
  top_k: number;
  candidates: number;
  rerank: boolean;
  threshold: number;
};
export type SearchResult = {
  sources: Source[];
  diagnostics: {
    retrieval_ms: number;
    rerank_ms: number;
    candidates: number;
    mode: string;
    embedding_model: string;
    generation_provider?: string;
  };
};
export type Message = SearchResult & {
  id: string;
  conversation_id: string;
  question: string;
  answer: string;
  feedback: 1 | -1 | null;
  created_at: string;
};
export type Conversation = { id: string; title: string; created_at: string; messages: Message[] };
export type Metric =
  | "recall"
  | "mrr"
  | "ndcg"
  | "context_precision"
  | "context_recall"
  | "faithfulness"
  | "answer_relevance";
export type Case = { question: string; expected_answer: string; expected_document_ids: string[] };
export type Report = {
  id: string;
  name: string;
  created_at: string;
  config: Settings & {
    prompt_version: string;
    embedding_model: string;
    strategy: string;
    chunk_size: number;
    overlap: number;
  };
  metrics: Record<Metric, number>;
  results: (Case & { answer: string; sources: Source[]; metrics: Record<Metric, number> })[];
};
