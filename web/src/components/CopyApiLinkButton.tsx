import { useState } from "react";
import { buildApiUrl, type ApiTable } from "../lib/apiLink";

// Set at build time once the API is hosted; without it the button is hidden.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

interface Props {
  table: ApiTable;
  selections: Partial<Record<string, Set<string>>>;
  query: string;
}

export function CopyApiLinkButton({ table, selections, query }: Props) {
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");
  if (!API_BASE_URL) return null;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(buildApiUrl(API_BASE_URL, table, selections, query));
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
    setTimeout(() => setStatus("idle"), 2000);
  };

  return (
    <button
      onClick={copy}
      title="Copy an API URL that returns these rows as JSON"
      className="inline-flex items-center px-3 py-1.5 rounded border border-slate-200 bg-white text-sm text-slate-700 hover:bg-slate-50"
    >
      {status === "copied" ? "Copied" : status === "failed" ? "Copy failed" : "Copy API link"}
    </button>
  );
}
