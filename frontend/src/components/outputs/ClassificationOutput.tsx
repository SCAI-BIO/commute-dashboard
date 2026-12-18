import type { OutputBlock } from "../../api";
import { RiskCard, type ConformalSummary } from "../cards/RiskCard";
import { RiskDifferenceCard } from "../cards/RiskDifferenceCard";
import { JsonOutput } from "./JsonOutput";
import { asNumber, asRecord, asString, asStringArray } from "./valueUtils";

const HIGH_RISK_PATTERN = /resist|positive|high|abnormal|fail|risk/i;
const LOWER_RISK_PATTERN = /respons|negative|low|normal|pass|healthy/i;

/** `classification` output: label + score + optional conformal summary. */
export function ClassificationOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value);
  const score = asNumber(value?.score);
  const riskWithCovid = asNumber(value?.risk_with_covid);
  const riskWithoutCovid = asNumber(value?.risk_without_covid);
  const riskDifference = asNumber(value?.risk_difference);
  const label = asString(value?.label) ?? undefined;
  const direction = asString(value?.direction) ?? undefined;

  if (
    riskWithCovid !== null &&
    riskWithoutCovid !== null &&
    riskDifference !== null
  ) {
    return (
      <RiskDifferenceCard
        title={block.label}
        label={label}
        direction={direction}
        riskWithCovid={riskWithCovid}
        riskWithoutCovid={riskWithoutCovid}
        riskDifference={riskDifference}
      />
    );
  }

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
