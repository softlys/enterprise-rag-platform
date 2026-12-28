import type { Source } from "./types";
export function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / 1048576).toFixed(1) + " MB";
}
export function localDate(utc: string, time = false) {
  const date = new Date(/(Z|[+-]\d\d:\d\d)$/i.test(utc) ? utc : utc + "Z");
  return date.toLocaleString(
    "en-US",
    time
      ? {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        }
      : { month: "short", day: "numeric", year: "numeric" },
  );
}
export function locationLabel(source: Pick<Source, "page" | "location">) {
  if (source.page && source.location === "Page " + source.page) return source.location;
  return [source.page ? "p. " + source.page : "", source.location].filter(Boolean).join(" · ");
}
export function parseMetadata(value: string) {
  const data: unknown = JSON.parse(value || "{}");
  if (
    !data ||
    Array.isArray(data) ||
    typeof data !== "object" ||
    Object.values(data).some((item) => typeof item !== "string")
  )
    throw new Error("Use a JSON object with text values.");
  return data as Record<string, string>;
}
export function initialLetters(email: string) {
  const parts = email.split("@")[0].split(/[._-]/).filter(Boolean);
  return (parts.length >= 2 ? parts[0][0] + parts[1][0] : email.slice(0, 2)).toUpperCase();
}
export function textOf(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}
