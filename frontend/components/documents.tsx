import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Boxes,
  CircleCheck,
  CloudUpload,
  FileStack,
  History,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import type { Base, Doc, Chunk, HistoryItem } from "../lib/types";
import { api } from "../lib/api";
import { fileSize, locationLabel, localDate, parseMetadata, textOf } from "../lib/format";
import { useAction, useQuery } from "../lib/hooks";
import {
  Button,
  Empty,
  Failure,
  FileGlyph,
  Heading,
  IconButton,
  Loading,
  Modal,
  Pages,
  Status,
} from "./ui";

const formats = ".pdf,.docx,.txt,.md,.html,.csv,.xlsx,.pptx";
const perPage = 10;
export function Documents({
  base,
  docs,
  inspect,
  refresh,
}: {
  base: Base;
  docs: Doc[];
  inspect: (id: string) => void;
  refresh: () => void;
}) {
  const [show, setShow] = useState(false);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(0);
  const filtered = docs.filter(
    (d) =>
      (!status || status === d.status) &&
      (d.filename + " " + d.collection).toLowerCase().includes(query.toLowerCase()),
  );
  const count = Math.ceil(filtered.length / perPage);
  const active = Math.max(0, Math.min(count - 1, page));
  const failed = docs.filter((doc) => doc.status === "failed").length;
  const ready = docs.filter((doc) => doc.status === "indexed").length;
  const pending = docs.length - ready - failed;
  return (
    <div className="page">
      <Heading title="Documents" help="Upload source files and inspect how they were indexed.">
        <IconButton icon={RefreshCw} label="Refresh documents" onClick={refresh} />
        {base.role !== "viewer" && (
          <Button primary icon={Upload} onClick={() => setShow(true)}>
            Upload files
          </Button>
        )}
      </Heading>
      <div className="doc-stats">
        <span>
          <FileStack />
          {docs.length} documents
        </span>
        <span>
          <i className="dot" />
          {ready} indexed
        </span>
        <span>
          <i className="dot amber" />
          {pending} pending
        </span>
        <span>
          <i className="dot red" />
          {failed} failed
        </span>
        <span className="ml-auto">
          <Boxes />
          {docs.reduce((n, d) => n + d.chunk_count, 0)} chunks
        </span>
      </div>
      <div className="toolbar">
        <label className="search-field">
          <Search />
          <input
            placeholder="Search files or collections"
            aria-label="Search files or collections"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(0);
            }}
          />
        </label>
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(0);
          }}
        >
          <option value="">All statuses</option>
          {["indexed", "queued", "processing", "uploaded", "failed"].map((s) => (
            <option key={s} value={s}>
              {s[0].toUpperCase() + s.slice(1)}
            </option>
          ))}
        </select>
      </div>
      {filtered.length ? (
        <div className="table-box">
          <table>
            <thead>
              <tr>
                {["File name", "Collection", "Status", "Chunks", "Size", "Uploaded", ""].map(
                  (key) => (
                    <th key={key}>{key}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {filtered.slice(active * perPage, (active + 1) * perPage).map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <button
                      className="filename"
                      title={doc.filename}
                      onClick={() => inspect(doc.id)}
                    >
                      <FileGlyph name={doc.filename} />
                      <span className="truncate">{doc.filename}</span>
                    </button>
                  </td>
                  <td>
                    <span className="block truncate max-w-36">{doc.collection || "—"}</span>
                  </td>
                  <td>
                    <Status value={doc.status} />
                  </td>
                  <td className="numeric">{doc.chunk_count}</td>
                  <td className="numeric">{fileSize(doc.size_bytes)}</td>
                  <td>{localDate(doc.created_at)}</td>
                  <td>
                    <IconButton
                      icon={ArrowRight}
                      label={"Inspect " + doc.filename}
                      onClick={() => inspect(doc.id)}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty icon={FileStack} title={docs.length ? "No matching documents" : "No documents yet"}>
          <p>
            {docs.length
              ? "Try changing the status or search filters."
              : "Add a document to begin indexing this knowledge base."}
          </p>
        </Empty>
      )}
      <Pages page={active} count={count} onPage={setPage} />
      {show && <UploadDialog base={base} close={() => setShow(false)} refresh={refresh} />}
    </div>
  );
}
function UploadDialog({
  base,
  close,
  refresh,
}: {
  base: Base;
  close: () => void;
  refresh: () => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [current, setCurrent] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const action = useAction();
  function add(newFiles: FileList | null) {
    if (newFiles) setFiles((prev) => [...prev, ...Array.from(newFiles)]);
  }
  return (
    <Modal
      title="Upload documents"
      onClose={() => {
        if (!action.busy) close();
      }}
    >
      <div className="stack">
        <button
          className="dropzone"
          onDrop={(e) => {
            e.preventDefault();
            if (!action.busy) add(e.dataTransfer.files);
          }}
          onDragOver={(e) => e.preventDefault()}
          disabled={action.busy}
          onClick={() => input.current?.click()}
        >
          <CloudUpload />
          <strong>Choose files or drop them here</strong>
          <span>PDF, DOCX, TXT, Markdown, HTML, CSV, XLSX or PPTX</span>
        </button>
        <input
          hidden
          ref={input}
          aria-label="Document files"
          type="file"
          multiple
          accept={formats}
          onChange={(e) => {
            add(e.target.files);
            e.target.value = "";
          }}
        />
        {!!files.length && (
          <div className="file-list">
            {files.map((file, i) => (
              <div className="actions" key={i}>
                <FileGlyph name={file.name} />
                <span className="truncate flex-1">{file.name}</span>
                <span className="muted">{fileSize(file.size)}</span>
                <IconButton
                  icon={X}
                  label={"Remove " + file.name}
                  disabled={action.busy}
                  onClick={() => setFiles(files.filter((_, idx) => idx !== i))}
                />
              </div>
            ))}
          </div>
        )}
        <Failure text={action.error} />
        <Button
          primary
          icon={Upload}
          busy={action.busy}
          disabled={!files.length}
          onClick={() =>
            action.run(async () => {
              const errors: string[] = [];
              for (const file of files) {
                setCurrent(file.name);
                const form = new FormData();
                form.set("file", file);
                try {
                  await api("/bases/" + base.id + "/documents", "POST", form);
                  setFiles((list) => list.filter((f) => f !== file));
                } catch (e) {
                  errors.push(file.name + " · " + textOf(e));
                }
              }
              refresh();
              if (errors.length) throw new Error(errors.join("\n"));
              close();
            })
          }
        >
          {action.busy ? "Uploading " + current : "Upload and index"}
        </Button>
      </div>
    </Modal>
  );
}

export function Inspector({
  doc,
  editable,
  chunk,
  refresh,
  close,
}: {
  doc: Doc;
  editable: boolean;
  chunk?: string;
  refresh: () => void;
  close: () => void;
}) {
  const path = "/documents/" + doc.id;
  const moving = !["failed", "indexed"].includes(doc.status);
  const [tab, setTab] = useState(chunk ? "Chunks" : "Processing");
  const [confirm, setConfirm] = useState(false);
  const [filter, setFilter] = useState("");
  const action = useAction();
  const history = useQuery<HistoryItem[]>(
    tab === "Processing" ? path + "/history" : null,
    moving ? 2500 : 0,
  );
  const chunks = useQuery<Chunk[]>(tab === "Chunks" ? path + "/chunks" : null, moving ? 2500 : 0);
  const focus = useRef<HTMLDivElement>(null);
  useEffect(() => {
    focus.current?.scrollIntoView({ block: "center" });
  }, [chunks.data]);
  const shown = chunks.data?.filter((item) =>
    item.text.toLowerCase().includes(filter.toLowerCase()),
  );
  return (
    <Modal title="Document inspector" onClose={close} wide>
      <div className="file-header">
        <FileGlyph name={doc.filename} />
        <div className="min-w-0 flex-1">
          <h3 className="break-all">{doc.filename}</h3>
          <div className="muted text-xs mt-1">
            v{doc.version} &nbsp;·&nbsp; {fileSize(doc.size_bytes)} &nbsp;·&nbsp; {doc.chunk_count}{" "}
            chunks
          </div>
        </div>
        <Status value={doc.status} />
      </div>
      <div className="tabs">
        {["Processing", "Chunks", "Metadata"].map((key) => (
          <button
            key={key}
            aria-pressed={tab === key}
            onClick={() => {
              action.reset();
              setConfirm(false);
              setTab(key);
            }}
          >
            {key}
          </button>
        ))}
      </div>
      <Failure text={action.error} />
      {tab === "Processing" && (
        <>
          <Failure text={doc.error || history.error || ""} />
          {history.loading ? (
            <Loading />
          ) : (
            <div className="timeline">
              {history.data
                ?.slice()
                .sort((a, b) => a.created_at.localeCompare(b.created_at))
                .map((item, i) => (
                  <div key={i} className={"step " + item.status}>
                    <span>{item.status === "indexed" ? <CircleCheck /> : <History />}</span>
                    <div>
                      <h3 className="capitalize">{item.status}</h3>
                      {item.detail && <p>{item.detail}</p>}
                    </div>
                    <time>{localDate(item.created_at, true)}</time>
                  </div>
                ))}
            </div>
          )}
          <div className="actions justify-end">
            <Button icon={Boxes} onClick={() => setTab("Chunks")}>
              Inspect chunks
            </Button>
            {editable && (
              <Button
                icon={RefreshCw}
                busy={action.busy}
                disabled={moving}
                onClick={() =>
                  action.run(async () => {
                    await api(path + "/reindex", "POST");
                    refresh();
                    history.reload();
                  })
                }
              >
                {doc.status === "failed" ? "Retry processing" : "Reindex"}
              </Button>
            )}
          </div>
        </>
      )}
      {tab === "Chunks" && (
        <div className="stack">
          <label className="search-field">
            <Search />
            <input
              aria-label="Search chunks"
              placeholder="Search chunks"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </label>
          <Failure text={chunks.error} retry={chunks.reload} />
          {chunks.loading && <Loading />}
          {chunk && chunks.data && !chunks.data.some((c) => c.id === chunk) && (
            <p className="muted">
              The cited chunk is no longer in this index. The saved source excerpt is available in
              the conversation.
            </p>
          )}
          {shown?.length === 0 && <p className="muted">No matching chunks.</p>}
          {shown?.map((item) => (
            <div
              ref={item.id === chunk ? focus : null}
              className={"chunk " + (item.id === chunk ? "focus" : "")}
              key={item.id}
            >
              <div className="flex items-center justify-between">
                <strong>Chunk {item.position}</strong>
                <span className="muted">{locationLabel(item)}</span>
              </div>
              <code>{item.id}</code>
              <p className="text-block">{item.text}</p>
            </div>
          ))}
        </div>
      )}
      {tab === "Metadata" && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            void action.run(async () => {
              await api(path, "PATCH", {
                collection: form.get("collection"),
                metadata: parseMetadata(String(form.get("metadata"))),
              });
              refresh();
              close();
            });
          }}
        >
          <div>
            Document ID <code>{doc.id}</code>
          </div>
          <label>
            Collection
            <input
              disabled={!editable}
              name="collection"
              defaultValue={doc.collection}
              placeholder="Policies"
            />
          </label>
          <label>
            Metadata · JSON with text values
            <textarea
              disabled={!editable}
              name="metadata"
              rows={6}
              defaultValue={JSON.stringify(doc.metadata || {}, null, 2)}
            />
          </label>
          {editable && (
            <>
              <Button type="submit" primary busy={action.busy}>
                Save metadata
              </Button>
              {confirm ? (
                <div className="actions">
                  <Button onClick={() => setConfirm(false)}>Cancel</Button>
                  <Button
                    className="danger"
                    busy={action.busy}
                    onClick={() =>
                      action.run(async () => {
                        await api(path, "DELETE");
                        refresh();
                        close();
                      })
                    }
                  >
                    Delete permanently
                  </Button>
                </div>
              ) : (
                <Button icon={Trash2} className="danger" onClick={() => setConfirm(true)}>
                  Delete document
                </Button>
              )}
            </>
          )}
        </form>
      )}
    </Modal>
  );
}
