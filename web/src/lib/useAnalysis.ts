import { useState } from "react";
import { readAnalysisStream } from "./analysisStream";

export type AnalysisType = "resources" | "publications" | "code" | "cellular_models" | "pub_datasets" | "cross_table";

export function useAnalysis() {
  const [text, setText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const analyze = async (
    type: AnalysisType,
    rows: object[],
    filteredCount: number,
    totalCount: number,
  ) => {
    setLoading(true);
    setError(null);
    setText("");

    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ type, rows, filteredCount, totalCount }),
      });

      if (!response.ok) {
        // The host's rate limiter answers 429 without our JSON body.
        const fallback = response.status === 429 ? "Too many requests. Please wait a minute and try again." : response.statusText;
        const err = await response.json().catch(() => ({ error: fallback }));
        throw new Error(err.error ?? "Analysis failed");
      }

      await readAnalysisStream(response.body!, (chunk) => setText((prev) => prev + chunk));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setLoading(false);
    }
  };

  return { text, loading, error, analyze };
}
