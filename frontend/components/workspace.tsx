"use client";
import { useEffect, useState } from "react";
import {
  BookOpenText,
  ChevronDown,
  ChevronRight,
  Files,
  FlaskConical,
  Layers3,
  LogOut,
  Menu,
  MessagesSquare,
  MessageSquare,
  Plus,
  ScanSearch,
  Settings2,
  Trash2,
  UserPlus,
  X,
} from "lucide-react";
import { api } from "../lib/api";
import { initialLetters } from "../lib/format";
import { useAction, useQuery } from "../lib/hooks";
import type { Base, Conversation, Doc, User, Workspace } from "../lib/types";
import { Button, Failure, IconButton, Loading, Logo, Modal } from "./ui";
import { Bases, EditBase } from "./bases";
import { Documents, Inspector } from "./documents";
import { Assistant } from "./assistant";
import { Retrieval } from "./retrieval";
import { Evaluations } from "./evaluations";

const sections = [
  { id: "library", label: "Knowledge bases", icon: Layers3 },
  { id: "docs", label: "Documents", icon: Files },
  { id: "ask", label: "Assistant", icon: MessagesSquare },
  { id: "search", label: "Retrieval", icon: ScanSearch },
  { id: "eval", label: "Evaluations", icon: FlaskConical },
] as const;
type Section = (typeof sections)[number]["id"];

export function Session({ hasCookie }: { hasCookie: boolean }) {
  const [user, setUser] = useState<User>();
  const [check, setCheck] = useState(hasCookie);
  const [expired, setExpired] = useState(false);
  const workspace = useQuery<Workspace>(!user ? "/auth/status" : null);
  const action = useAction();
  useEffect(() => {
    function signOut() {
      setUser(undefined);
      setExpired(true);
    }
    window.addEventListener("folio:expired", signOut);
    return () => window.removeEventListener("folio:expired", signOut);
  }, []);
  useEffect(() => {
    if (!check) return;
    const controller = new AbortController();
    api<User>("/auth/me", "GET", undefined, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setUser(data);
      })
      .catch(() => {})
      .finally(() => {
        if (!controller.signal.aborted) setCheck(false);
      });
    return () => controller.abort();
  }, [check]);
  if (user)
    return (
      <Console
        user={user}
        logout={() => {
          setUser(undefined);
          setExpired(false);
          workspace.reload();
        }}
      />
    );
  const setup = workspace.data?.initialized === false;
  return (
    <main className="login">
      <div className="login-panel">
        <div className="brand">
          <Logo />
          Folio
        </div>
        {!workspace.data || check ? (
          workspace.error ? (
            <Failure text={workspace.error} retry={workspace.reload} />
          ) : (
            <Loading />
          )
        ) : (
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const data = Object.fromEntries(new FormData(e.currentTarget));
              void action.run(async () => {
                setUser(await api<User>(setup ? "/auth/setup" : "/auth/login", "POST", data));
              });
            }}
          >
            <div>
              <h1>{setup ? "Create your workspace" : "Sign in to Folio"}</h1>
              <p className="muted mt-2">
                {setup
                  ? "Set up the first administrator for this deployment."
                  : expired
                    ? "Your session has expired. Sign in again."
                    : "Access your knowledge bases and conversations."}
              </p>
            </div>
            <Credentials setup={setup} />
            {setup && workspace.data.requires_token && (
              <label>
                Setup token
                <input required name="setup_token" type="password" autoComplete="off" />
              </label>
            )}
            <Failure text={action.error} />
            <Button type="submit" primary busy={action.busy}>
              {setup ? "Create administrator" : "Sign in"}
            </Button>
          </form>
        )}
      </div>
    </main>
  );
}
function Credentials({ setup }: { setup: boolean }) {
  return (
    <>
      <label>
        Email
        <input
          type="email"
          name="email"
          required
          autoComplete="username"
          placeholder="you@company.com"
        />
      </label>
      <label>
        Password
        <input
          type="password"
          name="password"
          autoComplete={setup ? "new-password" : "current-password"}
          required
          minLength={setup ? 12 : 1}
          maxLength={128}
          placeholder={setup ? "At least 12 characters" : "Enter your password"}
        />
      </label>
    </>
  );
}
function Console({ user, logout }: { user: User; logout: () => void }) {
  const [section, setSection] = useState<Section>("library");
  const [selected, setSelected] = useState("");
  const [conversation, setConversation] = useState("");
  const [inspect, setInspect] = useState<{ id: string; chunk?: string }>();
  const [dialog, setDialog] = useState<"user" | "base" | "remove">();
  const [mobile, setMobile] = useState(false);
  const bases = useQuery<Base[]>("/bases");
  const base = bases.data?.find((b) => b.id === selected) || bases.data?.[0];
  const path = base ? "/bases/" + base.id : null;
  const docs = useQuery<Doc[]>(path && path + "/documents", section === "docs" ? 6000 : 0);
  const chats = useQuery<Conversation[]>(path && path + "/conversations");
  const action = useAction();
  const visible = base ? section : "library";
  function go(page: Section) {
    setSection(page);
    setMobile(false);
  }
  function select(id: string) {
    setSelected(id);
    setConversation("");
    setInspect(undefined);
  }
  function refresh() {
    bases.reload();
    docs.reload();
  }
  const inspected = docs.data?.find((d) => d.id === inspect?.id);
  const title = sections.find((s) => s.id === visible)?.label;
  const active = chats.data?.find((c) => c.id === conversation);
  return (
    <div className="shell">
      {mobile && (
        <button aria-label="Close navigation" className="scrim" onClick={() => setMobile(false)} />
      )}
      <aside className={mobile ? "sidebar open" : "sidebar"}>
        <div className="brand">
          <Logo />
          Folio<span className="product">RAG</span>
          <button
            aria-label="Hide menu"
            className="mobile-only ml-auto"
            onClick={() => setMobile(false)}
          >
            <X />
          </button>
        </div>
        <div className="nav-scroll">
          <nav>
            <h4>Workspace</h4>
            {sections.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                className={visible === id ? "selected" : ""}
                aria-current={visible === id ? "page" : undefined}
                onClick={() => go(id)}
                disabled={!base && id !== "library"}
              >
                <Icon />
                {label}
              </button>
            ))}
          </nav>
          {base && (
            <div className="history">
              <div className="flex items-center justify-between">
                <h4>Conversations</h4>
                <IconButton
                  icon={Plus}
                  label="New chat"
                  onClick={() => {
                    setConversation("");
                    go("ask");
                  }}
                />
              </div>
              <Failure text={chats.error} retry={chats.reload} />
              {chats.data?.length === 0 && <p>No conversations yet</p>}
              {chats.data?.map((c) => (
                <button
                  className={
                    visible === "ask" && conversation === c.id ? "thread current" : "thread"
                  }
                  key={c.id}
                  onClick={() => {
                    setConversation(c.id);
                    go("ask");
                  }}
                  title={c.title}
                >
                  <MessageSquare />
                  <span className="truncate">{c.title}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="account">
          {user.role === "admin" && (
            <button
              className="thread"
              onClick={() => {
                action.reset();
                setDialog("user");
                setMobile(false);
              }}
            >
              <UserPlus />
              Add user
            </button>
          )}
          <div className="profile">
            <span className="avatar">{initialLetters(user.email)}</span>
            <div className="min-w-0 flex-1">
              <div className="truncate" title={user.email}>
                {user.email}
              </div>
              <span className="muted capitalize">
                {user.role === "admin" ? "Administrator" : user.role}
              </span>
            </div>
            <IconButton
              icon={LogOut}
              label="Sign out"
              onClick={() =>
                action.run(async () => {
                  await api("/auth/logout", "POST");
                  logout();
                })
              }
            />
          </div>
        </div>
      </aside>
      <main className="workspace">
        <header>
          <button aria-label="Show menu" className="mobile-only" onClick={() => setMobile(true)}>
            <Menu />
          </button>
          <BookOpenText className="desktop-only muted" />
          {visible !== "library" && base ? (
            <div className="base-picker">
              <select
                aria-label="Active knowledge base"
                value={base.id}
                onChange={(e) => select(e.target.value)}
              >
                {bases.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
              <ChevronDown />
            </div>
          ) : (
            <span className="muted">Workspace</span>
          )}
          <ChevronRight className="muted" />
          <strong>{title}</strong>
          <div className="actions ml-auto">
            {visible === "ask" && active && (
              <IconButton
                label="Delete conversation"
                icon={Trash2}
                onClick={() => {
                  action.reset();
                  setDialog("remove");
                }}
              />
            )}
            {base && base.role === "owner" && visible !== "library" && (
              <IconButton
                icon={Settings2}
                label="Knowledge base settings"
                onClick={() => setDialog("base")}
              />
            )}
          </div>
        </header>
        <div className="workspace-alerts">
          <Failure text={bases.error} retry={bases.reload} />
          <Failure text={docs.error} retry={docs.reload} />
          <Failure text={!dialog ? action.error : ""} />
        </div>
        <div className="stage" key={base?.id || "new"}>
          {bases.loading ? (
            <Loading />
          ) : bases.data && visible === "library" ? (
            <Bases
              bases={bases.data}
              refresh={refresh}
              open={(id) => {
                select(id);
                go("docs");
              }}
            />
          ) : base && docs.data ? (
            <>
              {visible === "docs" && (
                <Documents
                  base={base}
                  docs={docs.data}
                  refresh={refresh}
                  inspect={(id) => setInspect({ id })}
                />
              )}
              {visible === "ask" && (
                <Assistant
                  base={base}
                  docs={docs.data}
                  conversation={conversation}
                  select={(id) => {
                    setConversation(id);
                    chats.reload();
                  }}
                  inspect={(id, chunk) => setInspect({ id, chunk })}
                />
              )}
              {visible === "search" && (
                <Retrieval
                  base={base}
                  docs={docs.data}
                  inspect={(id, chunk) => setInspect({ id, chunk })}
                />
              )}
              {visible === "eval" && <Evaluations base={base} docs={docs.data} />}
            </>
          ) : (
            docs.loading && <Loading />
          )}
        </div>
      </main>
      {base &&
        inspect &&
        (inspected ? (
          <Inspector
            doc={inspected}
            editable={base.role !== "viewer"}
            chunk={inspect.chunk}
            refresh={refresh}
            close={() => setInspect(undefined)}
          />
        ) : (
          <Modal title="Document unavailable" onClose={() => setInspect(undefined)}>
            This document may have been removed since the answer was saved.
          </Modal>
        ))}
      {base && dialog === "base" && (
        <EditBase
          base={base}
          close={() => setDialog(undefined)}
          saved={() => {
            refresh();
            setDialog(undefined);
          }}
        />
      )}
      {dialog === "user" && (
        <Modal
          title="Add workspace user"
          onClose={() => {
            action.reset();
            setDialog(undefined);
          }}
        >
          <form
            className="stack"
            onSubmit={(e) => {
              e.preventDefault();
              const data = Object.fromEntries(new FormData(e.currentTarget));
              void action.run(async () => {
                await api("/users", "POST", data);
                setDialog(undefined);
              });
            }}
          >
            <p className="muted">Share individual knowledge bases from their access settings.</p>
            <Credentials setup />
            <label>
              Role
              <select name="role">
                <option value="user">User</option>
                <option value="admin">Administrator</option>
              </select>
            </label>
            <Failure text={action.error} />
            <Button primary type="submit" busy={action.busy}>
              Create account
            </Button>
          </form>
        </Modal>
      )}
      {dialog === "remove" && (
        <Modal title="Delete conversation?" onClose={() => setDialog(undefined)}>
          <div className="stack">
            <p>This permanently removes the messages in “{active?.title}”.</p>
            <Failure text={action.error} />
            <Button
              className="danger"
              busy={action.busy}
              onClick={() =>
                action.run(async () => {
                  await api("/conversations/" + conversation, "DELETE");
                  setConversation("");
                  chats.reload();
                  setDialog(undefined);
                })
              }
            >
              Delete permanently
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
