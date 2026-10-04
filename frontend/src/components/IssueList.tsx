"use client";

import type { Issue } from "@/lib/types";
import { Badge, Button } from "./ui";

type Props = {
  issues: Issue[];
  selected?: string | null;
  onSelect?: (id: string | null) => void;
  onFix?: (ids: string[]) => void;
  onIgnore?: (ids: string[], ignored: boolean) => void;
  busy?: boolean;
};

export function IssueList({ issues, selected, onSelect, onFix, onIgnore, busy }: Props) {
  if (!issues.length) {
    return (
      <div className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
        Помилок не знайдено — креслення готове до порізки.
      </div>
    );
  }
  const fixable = issues.filter((i) => i.fix && !i.ignored);
  return (
    <div className="space-y-2">
      {onFix && fixable.length > 1 && (
        <Button variant="primary" size="sm" disabled={busy} onClick={() => onFix(fixable.map((i) => i.id))}>
          Виправити все автоматично ({fixable.length})
        </Button>
      )}
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
        {issues.map((issue) => (
          <li
            key={issue.id}
            className={`flex flex-wrap items-start gap-2 px-3 py-2 text-sm ${
              issue.id === selected ? "bg-amber-50" : ""
            } ${issue.ignored ? "opacity-60" : ""}`}
          >
            <button
              type="button"
              className="flex min-w-0 flex-1 items-start gap-2 text-left disabled:cursor-default"
              disabled={!issue.at || !onSelect}
              onClick={() => onSelect?.(issue.id === selected ? null : issue.id)}
              title={issue.at ? "Показати на кресленні" : undefined}
            >
              <Badge color={issue.ignored ? "slate" : issue.level === "error" ? "red" : "amber"}>
                {issue.ignored ? "ігнор." : issue.level === "error" ? "помилка" : "увага"}
              </Badge>
              <span className="min-w-0 flex-1 text-slate-700">
                {issue.message}
                {issue.at && <span className="ml-1 text-xs text-slate-400">↗</span>}
              </span>
            </button>
            <span className="flex shrink-0 gap-1">
              {onFix && issue.fix && !issue.ignored && (
                <Button size="sm" disabled={busy} onClick={() => onFix([issue.id])}>
                  {issue.fix.action === "join" ? "З'єднати" : "Видалити"}
                </Button>
              )}
              {onIgnore && (
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onIgnore([issue.id], !issue.ignored)}>
                  {issue.ignored ? "Повернути" : "Ігнорувати"}
                </Button>
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
