import { useState } from "react";
import {
  ArrowRight,
  Boxes,
  Clock,
  FileSearch,
  ScanSearch,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { api } from "../lib/api";
import { locationLabel, parseMetadata } from "../lib/format";
import { useAction } from "../lib/hooks";
import type { Base, Doc, SearchResult, Settings } from "../lib/types";
import { Button, Empty, Failure, FileGlyph, Heading } from "./ui";

export function SearchControls({ initial }: { initial?: Partial<Settings> }) {
  const [mode, setMode] = useState(initial?.mode || "hybrid");
  return (
    <>
      <label>
        Retrieval strategy
        <select
          name="mode"
          value={mode}
          onChange={(e) => setMode(e.target.value as Settings["mode"])}
        >
          <option value="hybrid">Hybrid · RRF</option>
          <option value="dense">Dense vector</option>
          <option value="bm25">BM25 keyword</option>
        </select>
      </label>
      <div className="pair">
        <label>
          Top K
          <input
            name="top_k"
            type="number"
            defaultValue={initial?.top_k ?? 5}
            min={1}
            max={20}
            required
          />
        </label>
        <label>
          Candidates
          <input
            name="candidates"
            type="number"
            min={1}
            max={100}
            defaultValue={initial?.candidates ?? 20}
            required
          />
        </label>
      </div>
      {mode !== "bm25" && (
        <label>
          Minimum cosine similarity
          <input
            required
            name="threshold"
            type="number"
            min={0}
            max={1}
            step={0.01}
            defaultValue={initial?.threshold ?? 0}
          />
        </label>
      )}
      <label className="checkbox">
        <input type="checkbox" name="rerank" defaultChecked={initial?.rerank} />
        Cross-encoder reranking
      </label>
    </>
  );
}
export function readControls(form: FormData): Settings {
  const top_k = Number(form.get("top_k")),
    candidates = Number(form.get("candidates"));
  if (candidates < top_k) throw new Error("Candidates must be at least Top K.");
  return {
    mode: form.get("mode") as Settings["mode"],
    top_k,
    candidates,
    rerank: form.has("rerank"),
    threshold: Number(form.get("threshold")),
  };
}
export function Retrieval({
  base,
  docs,
  inspect,
}: {
  base: Base;
  docs: Doc[];
  inspect: (id: string, chunk: string) => void;
}) {
  const [result, setResult] = useState<SearchResult>();
  const [query, setQuery] = useState("");
  const action = useAction();
  const diag = result?.diagnostics;
  const collections = [...new Set(docs.map((doc) => doc.collection).filter(Boolean))];
  return (
    <div className="page">
      <Heading
        title="Retrieval lab"
        help="Test queries against your index and inspect ranking scores before generation."
      />
      <form
        className="lab"
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          void action.run(async () => {
            setResult(undefined);
            const document = data.get("document");
            const question = String(data.get("question"));
            const response = await api<SearchResult>("/bases/" + base.id + "/search", "POST", {
              ...readControls(data),
              question,
              document_ids: document ? [document] : [],
              collection: data.get("collection") || "",
              metadata: parseMetadata(String(data.get("metadata"))),
            });
            setResult(response);
            setQuery(question);
          });
        }}
      >
        <div className="search-bar">
          <Search />
          <input
            required
            name="question"
            maxLength={2000}
            aria-label="Retrieval query"
            placeholder="Enter a search query…"
          />
          <Button icon={ArrowRight} primary type="submit" busy={action.busy}>
            Search
          </Button>
        </div>
        <section className="panel stack">
          <h3 className="icon-title">
            <SlidersHorizontal />
            Parameters
          </h3>
          <SearchControls />
          <hr />
          <h3 className="icon-title">
            <FileSearch />
            Filters
          </h3>
          <label>
            Source document
            <select name="document">
              <option value="">All documents</option>
              {docs
                .filter((d) => d.status === "indexed")
                .map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.filename}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Collection
            <select name="collection">
              <option value="">All collections</option>
              {collections.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
          <label>
            Metadata filter
            <input name="metadata" placeholder={'{"team": "platform"}'} />
          </label>
        </section>
        <div className="results">
          <Failure text={action.error} />
          {diag && (
            <div className="diag">
              <span>
                <ScanSearch />
                {diag.mode}
              </span>
              <span>
                <Boxes />
                {diag.candidates} candidates
              </span>
              <span>
                <Clock />
                {diag.retrieval_ms.toFixed(2)} ms retrieval
              </span>
              {diag.rerank_ms > 0 && <span>{diag.rerank_ms.toFixed(2)} ms rerank</span>}
              <code>{diag.embedding_model}</code>
            </div>
          )}
          {result?.sources.length ? (
            <>
              <h3 title={query} className="truncate">
                Ranked chunks <span className="count">{result.sources.length}</span>
              </h3>
              {result.sources.map((source, i) => (
                <article key={source.chunk_id} className="result panel">
                  <div className="file-header">
                    <span className="citation">{i + 1}</span>
                    <FileGlyph name={source.filename} />
                    <strong className="truncate" title={source.filename}>
                      {source.filename}
                    </strong>
                    <span className="muted text-xs truncate">{locationLabel(source)}</span>
                    <button
                      type="button"
                      className="link ml-auto"
                      onClick={() => inspect(source.document_id, source.chunk_id)}
                    >
                      Inspect <ArrowRight />
                    </button>
                  </div>
                  <p className="line-clamp-3 text-block">{source.excerpt}</p>
                  <footer>
                    <span>
                      {diag?.mode === "hybrid" ? "RRF" : "Score"} <b>{source.score.toFixed(5)}</b>
                    </span>
                    {source.dense_score != null && (
                      <span>
                        Cosine <b>{source.dense_score.toFixed(4)}</b>
                      </span>
                    )}
                    {source.bm25_score != null && (
                      <span>
                        BM25 <b>{source.bm25_score.toFixed(4)}</b>
                      </span>
                    )}
                    {source.rerank_score != null && (
                      <span>
                        Rerank <b>{source.rerank_score.toFixed(4)}</b>
                      </span>
                    )}
                  </footer>
                </article>
              ))}
            </>
          ) : (
            !action.error && (
              <Empty
                icon={ScanSearch}
                title={
                  action.busy ? "Searching…" : result ? "No matching chunks" : "Ready to search"
                }
              >
                <p>
                  {result
                    ? "Check document filters and similarity settings."
                    : "Choose your parameters and submit a query."}
                </p>
              </Empty>
            )
          )}
        </div>
      </form>
    </div>
  );
}
