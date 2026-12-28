import { useEffect, useId, useRef, type ComponentProps, type ReactNode } from "react";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  FileText,
  LoaderCircle,
  X,
  type LucideIcon,
} from "lucide-react";
import type { Doc } from "../lib/types";

export function Logo({ small = false }: { small?: boolean }) {
  return (
    <span className={small ? "logo mini" : "logo"} aria-hidden="true">
      <svg viewBox="0 0 36 36">
        <path fill="currentColor" d="M8 9h21l-5 5H8zm0 7h15l-5 5H8zm0 7h8l-6 6H8z" />
      </svg>
    </span>
  );
}
export function Button({
  icon: Icon,
  primary,
  busy,
  children,
  className = "",
  ...props
}: ComponentProps<"button"> & { icon?: LucideIcon; primary?: boolean; busy?: boolean }) {
  return (
    <button
      type="button"
      className={"button " + (primary ? "primary " : "") + className}
      {...props}
      disabled={props.disabled || busy}
    >
      {busy ? <LoaderCircle className="animate-spin" /> : Icon && <Icon />}
      {children}
    </button>
  );
}
export function IconButton({
  icon: Icon,
  label,
  ...props
}: ComponentProps<"button"> & { icon: LucideIcon; label: string }) {
  return (
    <button type="button" className="icon-btn" title={label} aria-label={label} {...props}>
      <Icon />
    </button>
  );
}
export function Failure({ text, retry }: { text?: string; retry?: () => void }) {
  if (!text) return null;
  return (
    <div role="alert" className="failure">
      <AlertCircle />
      <span className="flex-1">{text}</span>
      {retry && <Button onClick={retry}>Retry</Button>}
    </div>
  );
}
export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading" role="status">
      <LoaderCircle className="animate-spin" />
      {label}
    </div>
  );
}
export function Empty({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Icon />
      <h3>{title}</h3>
      {children}
    </div>
  );
}
export function Heading({
  title,
  help,
  children,
}: {
  title: string;
  help: string;
  children?: ReactNode;
}) {
  return (
    <div className="heading">
      <div>
        <h1>{title}</h1>
        <p>{help}</p>
      </div>
      <div className="actions">{children}</div>
    </div>
  );
}
export function Modal({
  title,
  children,
  onClose,
  wide = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={wide ? "wide" : ""}
      aria-labelledby={id}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div className="modal-top">
        <h2 id={id}>{title}</h2>
        <IconButton icon={X} label="Close" onClick={onClose} />
      </div>
      <div className="modal-body">{children}</div>
    </dialog>
  );
}
export function FileGlyph({ name }: { name: string }) {
  const ext = name.split(".").at(-1)?.toLowerCase();
  return (
    <span className={"file-glyph " + ext}>
      <FileText />
    </span>
  );
}
export function Status({ value }: { value: Doc["status"] }) {
  return (
    <span className={"badge " + value}>
      <i />
      {value}
    </span>
  );
}
export function Pages({
  page,
  count,
  onPage,
}: {
  page: number;
  count: number;
  onPage: (page: number) => void;
}) {
  if (count < 2) return null;
  return (
    <div className="actions justify-end">
      <IconButton
        icon={ArrowLeft}
        disabled={!page}
        label="Previous page"
        onClick={() => onPage(page - 1)}
      />
      <span className="muted">
        Page {page + 1} of {count}
      </span>
      <IconButton
        icon={ArrowRight}
        disabled={page === count - 1}
        label="Next page"
        onClick={() => onPage(page + 1)}
      />
    </div>
  );
}
