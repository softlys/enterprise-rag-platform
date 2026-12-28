import { useState } from "react";
import { ChevronDown, Download, FlaskConical, Play, Plus, Trash2 } from "lucide-react";
import { api } from "../lib/api";
import { localDate } from "../lib/format";
import { useAction, useQuery } from "../lib/hooks";
import type { Base, Case, Doc, Metric, Report } from "../lib/types";
import { readControls, SearchControls } from "./retrieval";
import { Button, Empty, Failure, Heading, IconButton, Loading, Modal } from "./ui";

const labels: Record<Metric, string> = {
  recall: "Recall @ K",
  mrr: "MRR",
  ndcg: "nDCG @ K",
  context_precision: "Context precision",
  context_recall: "Context recall",
  faithfulness: "Faithfulness",
  answer_relevance: "Answer relevance",
};
const metrics = Object.keys(labels) as Metric[];
function download(run: Report) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(run, null, 2)], { type: "application/json" }),
  );
  link.download = "evaluation-" + run.id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export function Evaluations({ base, docs }: { base: Base; docs: Doc[] }) {
  const path = "/bases/" + base.id + "/evaluations";
  const runs = useQuery<Report[]>(path);
  const [create, setCreate] = useState(false);
  const [current, setCurrent] = useState("");
  const [baseline, setBaseline] = useState("");
  const list = runs.data || [];
  const run = list.find((r) => r.id === current) || list[0];
  const options = list.filter((r) => r !== run);
  const other = options.find((r) => r.id === baseline) || options[0];
  const indexed = docs.filter((doc) => doc.status === "indexed");
  return (
    <div className="page">
      <Heading
        title="Evaluations"
        help="Compare retrieval settings and answer quality on labeled cases."
      >
        {run && (
          <Button icon={Download} onClick={() => download(run)}>
            Report
          </Button>
        )}
        {base.role !== "viewer" && (
          <Button icon={Plus} primary disabled={!indexed.length} onClick={() => setCreate(true)}>
            New run
          </Button>
        )}
      </Heading>
      {runs.loading && <Loading />}
      <Failure text={runs.error} retry={runs.reload} />
      {run ? (
        <div className="stack">
          <div className="run-pickers">
            <label>
              <span>
                <i className="dot" />
                Selected run
              </span>
              <select
                value={run.id}
                onChange={(e) => {
                  setCurrent(e.target.value);
                  if (other?.id === e.target.value) setBaseline(run.id);
                }}
              >
                {list.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </select>
            </label>
            {other ? (
              <label>
                <span>
                  <i className="dot periwinkle" />
                  Compare with
                </span>
                <select value={other.id} onChange={(e) => setBaseline(e.target.value)}>
                  {options.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <p className="muted self-center">Complete another run to compare results.</p>
            )}
          </div>
          <div className="comparison">
            <section className="panel stack">
              <h3>Quality metrics</h3>
              <div className="metric-list">
                {metrics.map((key) => (
                  <div key={key} className="metric-row">
                    <span>{labels[key]}</span>
                    <div className="bar-stack">
                      <div className="rail">
                        <i style={{ width: run.metrics[key] * 100 + "%" }} />
                      </div>
                      {other && (
                        <div className="rail">
                          <i
                            className="compare"
                            style={{ width: other.metrics[key] * 100 + "%" }}
                          />
                        </div>
                      )}
                    </div>
                    <b>{run.metrics[key].toFixed(3)}</b>
                    {other && <b>{other.metrics[key].toFixed(3)}</b>}
                  </div>
                ))}
              </div>
              <p className="muted text-xs">
                The last three metrics use lexical overlap. Inspect the cases below to assess
                meaning and factual support.
              </p>
            </section>
            <div className="run-info">
              <RunInfo run={run} />
              {other && <RunInfo run={other} />}
            </div>
          </div>
          <h2>
            Test cases <span className="count">{run.results.length}</span>
          </h2>
          <div className="case-list">
            {run.results.map((item, index) => (
              <details key={run.id + index}>
                <summary>
                  <span className="case-num">{String(index + 1).padStart(2, "0")}</span>
                  <strong>{item.question}</strong>
                  <span>Recall {item.metrics.recall.toFixed(2)}</span>
                  <ChevronDown />
                </summary>
                <div className="case-body stack">
                  <p>
                    <b>Expected</b> {item.expected_answer}
                  </p>
                  <p>
                    <b>Answer</b> {item.answer}
                  </p>
                  <p>
                    <b>Expected documents</b>{" "}
                    {item.expected_document_ids
                      .map((id) => docs.find((d) => d.id === id)?.filename || id)
                      .join(", ")}
                  </p>
                  <div className="actions">
                    {metrics.map((key) => (
                      <span className="pill" key={key}>
                        {labels[key]} · {item.metrics[key].toFixed(3)}
                      </span>
                    ))}
                  </div>
                  {item.sources.map((s, i) => (
                    <div className="text-block" key={s.chunk_id}>
                      <b>
                        [{i + 1}] {s.filename} · {s.score.toFixed(4)}
                      </b>
                      <p>{s.excerpt}</p>
                    </div>
                  ))}
                </div>
              </details>
            ))}
          </div>
        </div>
      ) : (
        runs.data && (
          <Empty icon={FlaskConical} title="No completed experiments">
            <p>
              {indexed.length
                ? "Create a run with questions and expected sources."
                : "Index at least one source before running an evaluation."}
            </p>
          </Empty>
        )
      )}
      {create && (
        <NewRun
          path={path}
          docs={indexed}
          seed={run}
          close={() => setCreate(false)}
          saved={(id) => {
            setCreate(false);
            setCurrent(id);
            setBaseline(run?.id || "");
            runs.reload();
          }}
        />
      )}
    </div>
  );
}

function RunInfo({ run }: { run: Report }) {
  const c = run.config;
  return (
    <section className="panel">
      <h3 className="truncate">
        <i className="dot" />
        {run.name}
      </h3>
      <div className="muted text-xs mt-1">
        {localDate(run.created_at, true)} · {run.results.length} cases
      </div>
      <div className="actions mt-3">
        <span className="pill capitalize">
          {c.mode} · K {c.top_k}
        </span>
        <span className="pill">{c.candidates} candidates</span>
        <span className="pill">{c.rerank ? "Reranked" : "No reranking"}</span>
        <span className="pill">Prompt {c.prompt_version}</span>
      </div>
      <code>
        {c.embedding_model} · {c.strategy} {c.chunk_size}/{c.overlap}
      </code>
    </section>
  );
}

function newCase(): Case {
  return { question: "", expected_answer: "", expected_document_ids: [] };
}
function NewRun({
  path,
  docs,
  seed,
  close,
  saved,
}: {
  path: string;
  docs: Doc[];
  seed?: Report;
  close: () => void;
  saved: (id: string) => void;
}) {
  const [cases, setCases] = useState<Case[]>([newCase()]);
  const action = useAction();
  function edit(index: number, change: Partial<Case>) {
    setCases((prev) => prev.map((c, i) => (i === index ? { ...c, ...change } : c)));
  }
  return (
    <Modal
      title="New evaluation"
      onClose={() => {
        if (!action.busy) close();
      }}
      wide
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          void action.run(async () => {
            if (cases.some((c) => !c.expected_document_ids.length))
              throw new Error("Choose an expected source for each test case.");
            const result = await api<Report>(path, "POST", {
              ...readControls(form),
              name: form.get("name"),
              prompt_version: form.get("prompt"),
              cases,
            });
            saved(result.id);
          });
        }}
      >
        <label>
          Run name
          <input name="name" required maxLength={120} placeholder="Hybrid baseline" />
        </label>
        <div className="pair">
          <div className="stack">
            <SearchControls initial={seed?.config} />
          </div>
          <label>
            Prompt version
            <select name="prompt" defaultValue={seed?.config.prompt_version}>
              <option value="v1">v1 · Grounded</option>
              <option value="v2">v2 · Quote evidence</option>
            </select>
            <span className="muted text-xs">
              Prompt versions affect model-backed generation only.
            </span>
          </label>
        </div>
        <hr />
        <div className="flex items-center justify-between gap-2">
          <h3>Dataset · {cases.length}</h3>
          {seed && (
            <Button
              onClick={() =>
                setCases(
                  seed.results.map(({ question, expected_answer, expected_document_ids }) => ({
                    question,
                    expected_answer,
                    expected_document_ids: expected_document_ids.filter((id) =>
                      docs.some((d) => d.id === id),
                    ),
                  })),
                )
              }
            >
              Reuse selected cases
            </Button>
          )}
        </div>
        {cases.map((item, index) => (
          <fieldset key={index} className="panel stack">
            <div className="flex items-center justify-between">
              <strong>Case {index + 1}</strong>
              {cases.length > 1 && (
                <IconButton
                  label="Remove case"
                  icon={Trash2}
                  onClick={() => setCases((prev) => prev.filter((_, i) => i !== index))}
                />
              )}
            </div>
            <label>
              Question
              <input
                required
                maxLength={2000}
                value={item.question}
                onChange={(e) => edit(index, { question: e.target.value })}
              />
            </label>
            <label>
              Expected answer
              <textarea
                rows={2}
                required
                maxLength={4000}
                value={item.expected_answer}
                onChange={(e) => edit(index, { expected_answer: e.target.value })}
              />
            </label>
            <strong>Expected sources</strong>
            <div className="check-list">
              {docs.map((doc) => (
                <label key={doc.id} className="checkbox">
                  <input
                    type="checkbox"
                    checked={item.expected_document_ids.includes(doc.id)}
                    onChange={(e) =>
                      edit(index, {
                        expected_document_ids: e.target.checked
                          ? [...item.expected_document_ids, doc.id]
                          : item.expected_document_ids.filter((id) => id !== doc.id),
                      })
                    }
                  />
                  {doc.filename}
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <Button
          icon={Plus}
          disabled={cases.length === 50 || action.busy}
          onClick={() => setCases((prev) => [...prev, newCase()])}
        >
          Add case
        </Button>
        <Failure text={action.error} />
        <Button type="submit" icon={Play} primary busy={action.busy}>
          {action.busy ? "Running evaluation…" : "Run evaluation"}
        </Button>
      </form>
    </Modal>
  );
}
