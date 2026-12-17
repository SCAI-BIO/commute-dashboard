import type { OutputBlock } from "../../api";
import { InsightsCard } from "../cards/InsightsCard";
import { JsonOutput } from "./JsonOutput";
import { asRecord, asString } from "./valueUtils";

/** `text_explanation` output: markdown/plain explanation card. */
export function TextExplanationOutput({ block }: { block: OutputBlock }) {
  const text =
    asString(block.value) ??
    asString(asRecord(block.value)?.text) ??
    asString(asRecord(block.value)?.explanation);

  if (text === null) {
    return <JsonOutput block={block} />;
  }

  return <InsightsCard explanation={text} title={block.label} />;
}
