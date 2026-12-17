import type { PredictionEnvelope, PredictionRoute } from "../../api";
import { Card } from "../Card";
import { OutputBlockView } from "./OutputRenderer";

function UnavailableOutput({ label }: { label: string }) {
  return (
    <Card title={label}>
      <p role="status" className="text-sm text-slate-500 dark:text-slate-400">
        This output was not returned by the route.
      </p>
    </Card>
  );
}

/**
 * Renders exactly the outputs a route declared, in discovery order. Required
 * outputs are always present (with an explicit unavailable state if missing);
 * optional outputs appear only when the envelope contains them.
 */
export function OutputList({
  route,
  envelope
}: {
  route: PredictionRoute;
  envelope: PredictionEnvelope | null;
}) {
  if (!envelope) return null;

  const byId = new Map(envelope.outputs.map((block) => [block.id, block]));
  const descriptors = route.outputs ?? [];

  if (descriptors.length === 0) {
    if (envelope.outputs.length === 0) return null;
    return (
      <div className="space-y-4">
        {envelope.outputs.map((block) => (
          <OutputBlockView key={block.id} block={block} />
        ))}
      </div>
    );
  }

  const rendered = descriptors.flatMap((descriptor) => {
    const block = byId.get(descriptor.id);
    if (block) {
      return [
        <OutputBlockView
          key={descriptor.id}
          block={{ ...block, label: block.label || descriptor.label }}
        />
      ];
    }
    if (descriptor.required !== false) {
      return [<UnavailableOutput key={descriptor.id} label={descriptor.label} />];
    }
    return [];
  });

  if (rendered.length === 0) return null;
  return <div className="space-y-4">{rendered}</div>;
}
