import type { OutputBlock } from "../../api";
import { Card } from "../Card";
import { JsonOutput } from "./JsonOutput";
import { asRecord, asString, stringifyValue } from "./valueUtils";

type Column = { key: string; label: string };

function cellText(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return stringifyValue(value);
}

function extractColumns(record: Record<string, unknown>, rows: unknown[]): Column[] {
  if (Array.isArray(record.columns)) {
    return record.columns.map((column, index) => {
      if (typeof column === "string") return { key: column, label: column };
      const columnRecord = asRecord(column);
      const label =
        asString(columnRecord?.label) ?? asString(columnRecord?.name) ?? `Column ${index + 1}`;
      return {
        key: asString(columnRecord?.key) ?? asString(columnRecord?.id) ?? label,
        label
      };
    });
  }

  const firstObjectRow = rows.find((row) => asRecord(row) !== null);
  if (firstObjectRow) {
    return Object.keys(asRecord(firstObjectRow) ?? {}).map((key) => ({ key, label: key }));
  }

  const firstArrayRow = rows.find((row) => Array.isArray(row));
  if (Array.isArray(firstArrayRow)) {
    return firstArrayRow.map((_, index) => ({ key: String(index), label: `Column ${index + 1}` }));
  }
  return [];
}

/** `table` output: an accessible table with a screen-reader caption. */
export function TableOutput({ block }: { block: OutputBlock }) {
  const value = asRecord(block.value);
  if (!value || !Array.isArray(value.rows)) {
    return <JsonOutput block={block} />;
  }

  const rows = value.rows;
  const columns = extractColumns(value, rows);

  return (
    <Card title={block.label}>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{block.label}</caption>
          {columns.length > 0 && (
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-700">
                {columns.map((column) => (
                  <th
                    key={column.key}
                    scope="col"
                    className="px-3 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400"
                  >
                    {column.label}
                  </th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {rows.map((row, rowIndex) => {
              const rowRecord = asRecord(row);
              return (
                <tr key={rowIndex} className="border-b border-slate-100 dark:border-slate-800">
                  {columns.length > 0 ? (
                    columns.map((column, columnIndex) => (
                      <td
                        key={column.key}
                        className="px-3 py-2 text-slate-700 dark:text-slate-200"
                      >
                        {cellText(rowRecord ? rowRecord[column.key] : Array.isArray(row) ? row[columnIndex] : row)}
                      </td>
                    ))
                  ) : (
                    <td className="px-3 py-2 text-slate-700 dark:text-slate-200">{cellText(row)}</td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
        {rows.length === 0 && (
          <p className="text-sm text-slate-500 dark:text-slate-400">No table rows were returned.</p>
        )}
      </div>
    </Card>
  );
}
