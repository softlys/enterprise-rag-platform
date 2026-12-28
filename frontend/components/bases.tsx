import { useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Boxes,
  FileStack,
  FolderPlus,
  Layers3,
  Network,
  Plus,
  Search,
  Settings2,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../lib/api";
import { useAction, useQuery } from "../lib/hooks";
import type { Base, Member } from "../lib/types";
import { Button, Empty, Failure, Heading, IconButton, Loading, Modal } from "./ui";

const art = [Layers3, Network, Boxes, BookOpen];
export function Bases({
  bases,
  open,
  refresh,
}: {
  bases: Base[];
  open: (id: string) => void;
  refresh: () => void;
}) {
  const [edit, setEdit] = useState<Base | "new">();
  const [query, setQuery] = useState("");
  const filtered = bases.filter((base) =>
    (base.name + " " + base.description).toLowerCase().includes(query.toLowerCase()),
  );
  return (
    <div className="page">
      <Heading
        title="Knowledge bases"
        help="Manage document collections, indexing settings and access."
      >
        <Button icon={Plus} primary onClick={() => setEdit("new")}>
          New base
        </Button>
      </Heading>
      {bases.length ? (
        <div className="summary">
          {(
            [
              ["Knowledge bases", bases.length, Layers3],
              ["Documents", bases.reduce((n, b) => n + b.document_count, 0), FileStack],
              ["Indexed chunks", bases.reduce((n, b) => n + b.chunk_count, 0), Boxes],
            ] as const
          ).map(([label, value, Icon]) => (
            <div key={String(label)}>
              <span>
                <Icon />
                {String(label)}
              </span>
              <strong>{value.toLocaleString()}</strong>
            </div>
          ))}
        </div>
      ) : (
        <Empty icon={FolderPlus} title="Create your first knowledge base">
          <p>Each base has its own files, search index and members.</p>
        </Empty>
      )}
      {!!bases.length && (
        <>
          <div className="toolbar">
            <h2>
              All bases <span className="count">{filtered.length}</span>
            </h2>
            <label className="search-field">
              <Search />
              <input
                placeholder="Search knowledge bases"
                aria-label="Search knowledge bases"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          </div>
          <div className="bases">
            {filtered.map((base, index) => {
              const Icon = art[index % art.length];
              return (
                <article className={"base-card tint-" + (index % 4)} key={base.id}>
                  <div className="flex items-center gap-3">
                    <span className="base-art">
                      <Icon />
                    </span>
                    <span className="pill capitalize">{base.role}</span>
                    {base.role === "owner" && (
                      <div className="ml-auto">
                        <IconButton
                          label={"Configure " + base.name}
                          icon={Settings2}
                          onClick={() => setEdit(base)}
                        />
                      </div>
                    )}
                  </div>
                  <button className="base-title" onClick={() => open(base.id)}>
                    {base.name}
                    <ArrowUpRight />
                  </button>
                  <p className="line-clamp-2">{base.description || "No description"}</p>
                  <footer>
                    <span>
                      <FileStack />
                      {base.document_count} {base.document_count === 1 ? "document" : "documents"}
                    </span>
                    <span>
                      <Boxes />
                      {base.chunk_count} chunks
                    </span>
                  </footer>
                </article>
              );
            })}
          </div>
          {!filtered.length && <Empty icon={Search} title="No bases match this search" />}
        </>
      )}
      {edit && (
        <EditBase
          base={edit === "new" ? undefined : edit}
          close={() => setEdit(undefined)}
          saved={(id) => {
            setEdit(undefined);
            refresh();
            if (edit === "new" && id) open(id);
          }}
        />
      )}
    </div>
  );
}

export function EditBase({
  base,
  close,
  saved,
}: {
  base?: Base;
  close: () => void;
  saved: (id?: string) => void;
}) {
  const [tab, setTab] = useState("Indexing");
  const [confirm, setConfirm] = useState(false);
  const [size, setSize] = useState(base?.chunk_size || 640);
  const [strategy, setStrategy] = useState(base?.strategy || "recursive");
  const members = useQuery<Member[]>(
    base && tab === "Access" ? "/bases/" + base.id + "/members" : null,
  );
  const action = useAction();
  const path = "/bases" + (base ? "/" + base.id : "");
  return (
    <Modal title={base ? "Knowledge base settings" : "New knowledge base"} onClose={close}>
      {base && (
        <div className="tabs">
          {["Indexing", "Access"].map((name) => (
            <button
              key={name}
              onClick={() => {
                action.reset();
                setTab(name);
              }}
              aria-pressed={tab === name}
            >
              {name}
            </button>
          ))}
        </div>
      )}
      {tab === "Indexing" ? (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const values = Object.fromEntries(new FormData(e.currentTarget));
            void action.run(async () => {
              const result = await api<Base>(path, base ? "PATCH" : "POST", {
                ...values,
                chunk_size: size,
                overlap: Number(values.overlap),
              });
              saved(result?.id);
            });
          }}
        >
          <label>
            Name
            <input
              name="name"
              required
              maxLength={100}
              defaultValue={base?.name}
              placeholder="Engineering handbook"
            />
          </label>
          <label>
            Description
            <textarea
              name="description"
              rows={2}
              maxLength={500}
              defaultValue={base?.description}
              placeholder="What should this collection cover?"
            />
          </label>
          <label>
            Chunking strategy
            <select
              name="strategy"
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as Base["strategy"])}
            >
              <option value="recursive">Recursive character</option>
              <option value="paragraph">Paragraph aware</option>
              <option value="token">Token aware</option>
              <option value="fixed">Fixed size</option>
            </select>
          </label>
          <div className="pair">
            <label>
              Chunk size
              <input
                type="number"
                required
                min={64}
                max={4096}
                value={size || ""}
                onChange={(e) => setSize(Number(e.target.value))}
              />
            </label>
            <label>
              Overlap
              <input
                required
                type="number"
                name="overlap"
                min={0}
                max={size - 1}
                defaultValue={base?.overlap ?? 80}
              />
            </label>
          </div>
          {base && (
            <p className="muted text-xs">
              Reindex existing documents to apply changes to chunking.
            </p>
          )}
          <Failure text={action.error} />
          <Button primary type="submit" busy={action.busy}>
            {base ? "Save changes" : "Create base"}
          </Button>
          {base && !confirm && (
            <Button className="danger" icon={Trash2} onClick={() => setConfirm(true)}>
              Delete knowledge base
            </Button>
          )}
          {base && confirm && (
            <div className="stack">
              <p>This will permanently delete the knowledge base and its documents.</p>
              <div className="actions">
                <Button onClick={() => setConfirm(false)}>Cancel</Button>
                <Button
                  className="danger"
                  busy={action.busy}
                  onClick={() =>
                    action.run(async () => {
                      await api(path, "DELETE");
                      saved();
                    })
                  }
                >
                  Confirm deletion
                </Button>
              </div>
            </div>
          )}
        </form>
      ) : (
        <div className="stack">
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const form = e.currentTarget;
              const values = Object.fromEntries(new FormData(form));
              void action.run(async () => {
                await api(path + "/members", "PUT", values);
                form.reset();
                members.reload();
              });
            }}
          >
            <label>
              Workspace account
              <input name="email" required type="email" placeholder="colleague@company.com" />
            </label>
            <label>
              Access level
              <select name="role">
                <option value="viewer">Viewer</option>
                <option value="editor">Editor</option>
              </select>
            </label>
            <Failure text={action.error} />
            <Button primary type="submit" busy={action.busy}>
              Grant or update access
            </Button>
          </form>
          {members.loading && <Loading />}
          <Failure text={members.error} retry={members.reload} />
          {members.data?.map((member) => (
            <div key={member.id} className="flex items-center gap-2">
              <strong className="flex-1 truncate">{member.email}</strong>
              <span className="pill capitalize">{member.role}</span>
              {member.role !== "owner" && (
                <IconButton
                  icon={X}
                  label={"Revoke " + member.email}
                  onClick={() =>
                    action.run(async () => {
                      await api(path + "/members/" + member.id, "DELETE");
                      members.reload();
                    })
                  }
                />
              )}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
