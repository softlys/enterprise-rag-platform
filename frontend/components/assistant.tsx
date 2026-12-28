import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  BookOpen,
  Check,
  ChevronDown,
  Copy,
  FileSearch,
  Files,
  Link2,
  PanelRightOpen,
  RefreshCcw,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import { api, request } from "../lib/api";
import { locationLabel, textOf } from "../lib/format";
import { useAction, useQuery } from "../lib/hooks";
import { readAnswer } from "../lib/stream";
import type { Base, Doc, Message, Conversation, Source } from "../lib/types";
import { Button, Empty, Failure, FileGlyph, IconButton, Loading, Logo } from "./ui";

type Props = {
  base: Base;
  docs: Doc[];
  conversation: string;
  select: (id: string) => void;
  inspect: (doc: string, chunk: string) => void;
};

export function Assistant(props: Props) {
  return <Chat key={props.conversation} {...props} />;
}

function Chat({ base, docs, conversation, select, inspect }: Props) {
  const history = useQuery<Conversation>(conversation ? "/conversations/" + conversation : null);
  const messages = history.data?.messages || [];
  const [draft, setDraft] = useState("");
  const [filter, setFilter] = useState("");
  const [pending, setPending] = useState("");
  const [partial, setPartial] = useState("");
  const [selected, setSelected] = useState("");
  const [expanded, setExpanded] = useState<number | null>(0);
  const [mobile, setMobile] = useState(false);
  const [error, setError] = useState("");
  const session = useRef<AbortController | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const latest = messages.at(-1);
  const focused = messages.find((m) => m.id === selected) || latest;
  const indexed = docs.filter((d) => d.status === "indexed");
  useEffect(() => () => session.current?.abort(), []);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages.length, partial, pending]);
  function showEvidence(id: string, index: number) {
    setSelected(id);
    setExpanded(index);
    setMobile(true);
    requestAnimationFrame(() =>
      document.getElementById("evidence-" + index)?.scrollIntoView({ block: "nearest" }),
    );
  }
  async function ask(value: string) {
    const question = value.trim();
    if (!question || session.current || history.loading) return;
    const controller = new AbortController();
    session.current = controller;
    setPending(question);
    setDraft("");
    setError("");
    setPartial("");
    try {
      const response = await request(
        "/bases/" + base.id + "/chat",
        "POST",
        {
          question,
          stream: true,
          conversation_id: conversation || undefined,
          document_ids: filter ? [filter] : [],
          top_k: 4,
        },
        controller.signal,
      );
      if (!response.body) throw new Error("Missing response body.");
      const answer = await readAnswer(response.body, (delta) =>
        setPartial((previous) => previous + delta),
      );
      if (controller.signal.aborted) return;
      setSelected(answer.id);
      setExpanded(0);
      if (conversation) history.reload();
      select(answer.conversation_id);
    } catch (e) {
      if (!controller.signal.aborted) {
        setDraft(question);
        setError(textOf(e));
      }
    } finally {
      session.current = null;
      setPending("");
      setPartial("");
    }
  }
  return (
    <div className="chat">
      <div className="chat-center">
        <div className="chat-heading">
          <h2 className="truncate">{history.data?.title || "New conversation"}</h2>
          <button
            className="sources-toggle"
            aria-label="Show sources"
            onClick={() => setMobile(true)}
          >
            <PanelRightOpen />
          </button>
        </div>
        <div className="messages" ref={log}>
          {history.loading && <Loading label="Loading conversation…" />}
          <Failure text={history.error} retry={history.reload} />
          {!conversation && !pending && (
            <div className="chat-intro">
              <Logo />
              <h1>Ask your documents</h1>
              <p>
                {indexed.length
                  ? "Get answers with citations from " + base.name + "."
                  : "Index a document to start asking questions."}
              </p>
              <div className="actions">
                <span className="pill">
                  <Files />
                  {indexed.length} indexed
                </span>
                <span className="pill">
                  <ShieldCheck />
                  Grounded answers
                </span>
              </div>
            </div>
          )}
          {messages.map((m) => (
            <div className="turn" key={m.id}>
              <div className="question">{m.question}</div>
              <div className="byline">
                <Logo small />
                <strong>Folio</strong>
                <span className="pill">
                  {m.diagnostics?.generation_provider || m.diagnostics?.mode}
                </span>
              </div>
              <div className="answer">
                {m.answer.split(/(\[\d+\])/g).map((text, index) => {
                  const n = Number(text.slice(1, -1)) - 1;
                  return index % 2 === 1 && m.sources[n] ? (
                    <button
                      key={index}
                      className="citation"
                      aria-label={"Open source " + (n + 1)}
                      onClick={() => showEvidence(m.id, n)}
                    >
                      {n + 1}
                    </button>
                  ) : (
                    text
                  );
                })}
              </div>
              <ResponseActions
                message={m}
                refresh={history.reload}
                sources={() => showEvidence(m.id, 0)}
                repeat={() => ask(m.question)}
                busy={!!pending}
              />
            </div>
          ))}
          {!!pending && (
            <div className="turn">
              <div className="question">{pending}</div>
              <div className="byline">
                <Logo small />
                <strong>Folio</strong>
              </div>
              <div className="answer" aria-live="polite">
                {partial || "Searching your documents…"}
              </div>
            </div>
          )}
        </div>
        <form
          className="composer-wrap"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(draft);
          }}
        >
          <Failure text={error} />
          <div className="composer">
            <textarea
              ref={input}
              aria-label="Ask a question"
              value={draft}
              maxLength={2000}
              rows={2}
              placeholder={
                conversation ? "Ask a follow-up…" : "Ask a question about your documents…"
              }
              disabled={!!pending || !indexed.length}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  void ask(draft);
                }
              }}
            />
            <div className="flex items-center justify-between">
              <div className="filter-doc">
                <Files />
                <select
                  aria-label="Filter chat by document"
                  disabled={!!pending}
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="">All documents</option>
                  {indexed.map((doc) => (
                    <option key={doc.id} value={doc.id}>
                      {doc.filename}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </div>
              <Button
                icon={ArrowUp}
                type="submit"
                primary
                aria-label="Send question"
                disabled={!draft.trim() || history.loading}
                busy={!!pending}
              />
            </div>
          </div>
          <p>Check cited excerpts before relying on an answer.</p>
        </form>
      </div>
      {mobile && (
        <button
          className="source-scrim"
          aria-label="Dismiss source panel"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={"source-panel " + (mobile ? "visible" : "")}>
        <div className="source-head">
          <BookOpen />
          <h2>Sources</h2>
          <span className="count">{focused?.sources.length || 0}</span>
          <button
            aria-label="Hide sources"
            className="sources-toggle ml-auto"
            onClick={() => setMobile(false)}
          >
            <X />
          </button>
        </div>
        {!focused?.sources.length ? (
          <Empty icon={FileSearch} title="No sources to show">
            <p>Retrieved evidence appears here.</p>
          </Empty>
        ) : (
          <>
            <p className="eyebrow">
              {focused === latest ? "Latest answer" : "Selected answer"} ·{" "}
              {focused.diagnostics?.mode} retrieval
            </p>
            {focused.sources.map((source, i) => (
              <SourceCard
                key={source.chunk_id}
                source={source}
                rank={i}
                open={i === expanded}
                toggle={() => setExpanded(expanded === i ? null : i)}
                inspect={() => inspect(source.document_id, source.chunk_id)}
              />
            ))}
          </>
        )}
      </aside>
    </div>
  );
}

function ResponseActions({
  message,
  refresh,
  sources,
  repeat,
  busy,
}: {
  message: Message;
  refresh: () => void;
  sources: () => void;
  repeat: () => void;
  busy: boolean;
}) {
  const action = useAction();
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (copied) {
      const id = setTimeout(() => setCopied(false), 2000);
      return () => clearTimeout(id);
    }
  }, [copied]);
  return (
    <>
      <div className="answer-actions">
        {message.sources.length > 0 && (
          <button onClick={sources}>
            <Link2 />
            {message.sources.length} sources
          </button>
        )}
        <IconButton
          label="Copy answer"
          icon={copied ? Check : Copy}
          onClick={() =>
            action.run(async () => {
              await navigator.clipboard.writeText(message.answer);
              setCopied(true);
            })
          }
        />
        <IconButton label="Regenerate answer" icon={RefreshCcw} onClick={repeat} disabled={busy} />
        <div className="divider" />
        {([1, -1] as const).map((value) => (
          <IconButton
            key={value}
            label={value === 1 ? "Helpful" : "Unhelpful"}
            icon={value === 1 ? ThumbsUp : ThumbsDown}
            aria-pressed={message.feedback === value}
            disabled={action.busy}
            onClick={() =>
              action.run(async () => {
                await api("/messages/" + message.id + "/feedback", "POST", { value });
                refresh();
              })
            }
          />
        ))}
      </div>
      <Failure text={action.error} />
    </>
  );
}

function SourceCard({
  source,
  rank,
  open,
  toggle,
  inspect,
}: {
  source: Source;
  rank: number;
  open: boolean;
  toggle: () => void;
  inspect: () => void;
}) {
  return (
    <article className={"source-card " + (open ? "open" : "")} id={"evidence-" + rank}>
      <button onClick={toggle} aria-expanded={open}>
        <div className="source-name">
          <span className="citation">{rank + 1}</span>
          <FileGlyph name={source.filename} />
          <strong className="truncate" title={source.filename}>
            {source.filename}
          </strong>
          <ChevronDown className="ml-auto" />
        </div>
        <div className="source-meta">
          <span className="truncate">{locationLabel(source)}</span>
          <span>Score {source.score.toFixed(4)}</span>
        </div>
      </button>
      {open && (
        <div className="source-detail">
          <p className="text-block">{source.excerpt}</p>
          <details>
            <summary>Source identifiers</summary>
            <code>Document · {source.document_id}</code>
            <code>Chunk · {source.chunk_id}</code>
          </details>
          <button className="link" onClick={inspect}>
            <FileSearch />
            Inspect chunk
          </button>
        </div>
      )}
    </article>
  );
}
