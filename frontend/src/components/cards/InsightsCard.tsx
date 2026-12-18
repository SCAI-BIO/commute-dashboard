import { Sparkles } from "lucide-react";
import { renderSummaryMarkdown } from "../../lib/markdown";
import { Card } from "../Card";

interface InsightsCardProps {
  explanation: string;
  isRefreshing?: boolean;
  onRefresh?: () => void;
  error?: string | null;
  /** Generic route-aware override; defaults preserve the legacy card. */
  title?: string;
}

/**
 * Markdown explanation card. The optional refresh action is used by routes that
 * expose an explain endpoint; without it the card is a plain renderer.
 */
export function InsightsCard({
  explanation,
  isRefreshing = false,
  onRefresh,
  error,
  title = "AI Clinical Insights & Literature Review"
}: InsightsCardProps) {
  const pill = onRefresh ? (
    <button
      type="button"
      onClick={onRefresh}
      disabled={isRefreshing}
      title="Regenerate the explanation for the current inputs."
      className="text-[11px] font-medium text-slate-500 dark:text-slate-400 dark:bg-slate-600 dark:hover:bg-slate-500 disabled:opacity-50 px-3 py-1.5 rounded-md transition-colors"
    >
      {isRefreshing ? "Updating…" : "Generate explanation"}
    </button>
  ) : undefined;

  return (
    <Card icon={Sparkles} title={title} action={pill}>
      {explanation ? (
        isRefreshing ? (
          <p className="text-sm text-slate-500 dark:text-slate-400">Updating the explanation…</p>
        ) : (
          renderSummaryMarkdown(explanation)
        )
      ) : (
        <p className="text-sm text-slate-500 dark:text-slate-400 leading-relaxed">
          No explanation was returned for these inputs.
        </p>
      )}
      {error && <p className="text-xs text-red-600 dark:text-red-400 mt-3">{error}</p>}
    </Card>
  );
}
