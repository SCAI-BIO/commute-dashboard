import type { OutputBlock } from "../../api";
import { RiskCard, type ConformalSummary } from "../cards/RiskCard";
import { JsonOutput } from "./JsonOutput";
import { asNumber, asRecord, asString, asStringArray } from "./valueUtils";

const HIGH_RISK_PATTERN = /resist|positive|high|abnormal|fail|risk/i;
const LOWER_RISK_PATTERN = /respons|negative|low|normal|pass|healthy/i;

/** `classification` output: label + score + optional conformal summary. */
export function ClassificationOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value);
  const score = asNumber(value?.score);
  const label = asString(value?.label) ?? undefined;

  if (score === null) {
    return <JsonOutput block={block} />;
  }

  const conformalRecord = asRecord(value?.conformal_prediction);
  const conformal: ConformalSummary | undefined = conformalRecord
    ? {
        confidence_level: asNumber(conformalRecord.confidence_level) ?? undefined,
        label: asString(conformalRecord.label) ?? undefined,
        included_classes: asStringArray(conformalRecord.included_classes)
      }
    : undefined;

  const isHighRisk =
    label !== undefined
      ? HIGH_RISK_PATTERN.test(label) && !LOWER_RISK_PATTERN.test(label)
      : score >= 0.5;

  return (
    <RiskCard
      riskProbability={score}
      isHighRisk={isHighRisk}
      title={block.label}
      label={label}
      caption="Model score for this prediction."
      conformal={conformal}
    />
  );
}
