import { Component, type ComponentType, type ErrorInfo, type ReactNode } from "react";

import type { OutputBlock } from "../../api";
import { AnomalyOutput } from "./AnomalyOutput";
import { CifCurveOutput, CounterfactualCifCurveOutput } from "./CifCurveOutput";
import { ClassificationOutput } from "./ClassificationOutput";
import { EmbeddingOutput } from "./EmbeddingOutput";
import { IteOutput } from "./IteOutput";
import { JsonOutput } from "./JsonOutput";
import { RegressionOutput } from "./RegressionOutput";
import { ScoreOutput } from "./ScoreOutput";
import { ShapOutput } from "./ShapOutput";
import { TableOutput } from "./TableOutput";
import { TextExplanationOutput } from "./TextExplanationOutput";

export type OutputRendererProps = { block: OutputBlock };

/** The closed output-type registry. Unknown types always use the JSON fallback. */
export const OUTPUT_RENDERERS: Record<string, ComponentType<OutputRendererProps>> = {
  classification: ClassificationOutput,
  regression: RegressionOutput,
  score: ScoreOutput,
  shap: ShapOutput,
  text_explanation: TextExplanationOutput,
  embedding: EmbeddingOutput,
  anomaly: AnomalyOutput,
  table: TableOutput,
  cif_curve: CifCurveOutput,
  counterfactual_cif_curve: CounterfactualCifCurveOutput,
  ite: IteOutput,
  json: JsonOutput
};

interface BoundaryProps {
  block: OutputBlock;
  children: ReactNode;
}

interface BoundaryState {
  failed: boolean;
}

/**
 * A renderer must never take down the shell: if a block's provisional value
 * shape surprises a renderer, show the labeled JSON fallback instead.
 */
class OutputErrorBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { failed: false };

  static getDerivedStateFromError(): BoundaryState {
    return { failed: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Intentionally swallowed; the fallback below is the user-visible result.
  }

  componentDidUpdate(previous: BoundaryProps): void {
    if (this.state.failed && previous.block !== this.props.block) {
      this.setState({ failed: false });
    }
  }

  render(): ReactNode {
    if (this.state.failed) {
      return <JsonOutput block={this.props.block} />;
    }
    return this.props.children;
  }
}

export function OutputBlockView({ block }: OutputRendererProps) {
  const Renderer = OUTPUT_RENDERERS[block.type] ?? JsonOutput;
  return (
    <OutputErrorBoundary block={block}>
      <Renderer block={block} />
    </OutputErrorBoundary>
  );
}
