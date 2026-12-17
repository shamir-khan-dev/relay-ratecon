"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  CircleAlert,
  FlaskConical,
  RefreshCw,
  TriangleAlert,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  errorMessage,
  getEvalsLatest,
  type EvalMetrics,
  type EvalRun,
  type EvalRunSummary,
  type EvalsLatestResponse,
} from "@/lib/api";
import {
  clamp01,
  formatLatency,
  integer,
  pct,
  shortDateTime,
} from "@/lib/format";

const METRIC_DEFS: {
  key: keyof EvalMetrics;
  label: string;
  note: (metrics: EvalMetrics) => string;
  kind: "pct" | "latency";
  tone: "rust" | "ink" | "moss";
}[] = [
  {
    key: "critical_field_recall",
    label: "Critical-field recall",
    note: () => "9 money-and-load fields",
    kind: "pct",
    tone: "rust",
  },
  {
    key: "field_accuracy",
    label: "Field accuracy",
    note: () => "all 24 fields, exact match",
    kind: "pct",
    tone: "ink",
  },
  {
    key: "flag_recall",
    label: "Flag recall",
    note: () => "expected rule flags caught",
    kind: "pct",
    tone: "moss",
  },
  {
    key: "flag_precision",
    label: "Flag precision",
    note: () => "raised flags that were right",
    kind: "pct",
    tone: "moss",
  },
  {
    key: "decision_accuracy",
    label: "Decision accuracy",
    note: () => "ready vs needs review",
    kind: "pct",
    tone: "ink",
  },
  {
    key: "avg_latency_ms",
    label: "Avg read time",
    note: (metrics) =>
      `p95 ${formatLatency(metrics.p95_latency_ms)} · ${integer(metrics.total_tokens)} tokens`,
    kind: "latency",
    tone: "rust",
  },
];

function metricNumber(value: number | null | undefined): number | null {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return null;
  return Number(value);
}

function SliceCell({ value }: { value: number | null | undefined }) {
  const numeric = metricNumber(value);
  if (numeric === null) return <span className="slice-cell slice-cell-empty">—</span>;
  const width = clamp01(numeric) * 100;
  return (
    <span className="slice-cell">
      <span className="slice-cell-value">{pct(numeric)}</span>
      <span className="mini-bar" aria-hidden="true">
        <i style={{ width: `${width}%` }} />
      </span>
    </span>
  );
}

function EvalHeader({ run }: { run: EvalRun | null }) {
  return (
    <header className="page-head">
      <div className="page-head-copy">
        <div className="page-head-kicker">
          <span className="eyebrow">Eval lab</span>
          <span className="kicker-sep" aria-hidden="true" />
          <span className="page-date">Versioned checks · synthetic documents only</span>
        </div>
        <h1 className="display">
          Trust the read. <em>Measure it first.</em>
        </h1>
        <p className="lede">
          Relay scores every prompt, model and rule change against the same synthetic freight
          documents. Field accuracy, flag detection and the ready-or-review call are tracked, not
          assumed.
        </p>
      </div>
      {run ? (
        <div className="page-head-aside">
          <span className="eyebrow">Latest run</span>
          <span className="head-aside-value">{run.model}</span>
          <span className="head-aside-sub">
            {run.split} split · {run.total_cases} cases · {run.extractor}
          </span>
        </div>
      ) : null}
    </header>
  );
}

function EvalSkeleton() {
  return (
    <div className="page">
      <EvalHeader run={null} />
      <div className="eval-metrics">
        {Array.from({ length: 6 }).map((_, index) => (
          <div className="eval-metric" key={index}>
            <div className="skeleton skeleton-line skeleton-w40" />
            <div className="skeleton skeleton-metric" />
            <div className="skeleton skeleton-line skeleton-w60" />
          </div>
        ))}
      </div>
      <div className="eval-grid">
        <div className="skeleton skeleton-panel" />
        <div className="skeleton skeleton-panel" />
      </div>
    </div>
  );
}

function RunHistory({
  runs,
  currentId,
}: {
  runs: EvalRunSummary[];
  currentId: string;
}) {
  if (!runs.length) return null;
  return (
    <section className="panel eval-panel">
      <header className="panel-head">
        <div>
          <span className="eyebrow">Run history</span>
          <h2>Every scored pass</h2>
        </div>
        <span className="panel-meta">{runs.length} {runs.length === 1 ? "run" : "runs"}</span>
      </header>
      <div className="history-list">
        {runs.map((item) => {
          const current = item.id === currentId;
          return (
            <div className={`history-row${current ? " is-current" : ""}`} key={item.id}>
              <div className="history-main">
                <strong>
                  {item.name}
                  {current ? <span className="history-now">latest</span> : null}
                </strong>
                <span className="history-sub">
                  {item.model} · {item.split} · {item.total_cases} cases · {shortDateTime(item.created_at)}
                </span>
              </div>
              <div className="history-scores">
                <span>
                  <em>critical</em>
                  {pct(item.metrics.critical_field_recall)}
                </span>
                <span>
                  <em>flags</em>
                  {pct(item.metrics.flag_recall)}
                </span>
                <span>
                  <em>decision</em>
                  {pct(item.metrics.decision_accuracy)}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function EvalsLab() {
  const router = useRouter();
  const [data, setData] = useState<EvalsLatestResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (manual = false) => {
      if (manual) setRefreshing(true);
      try {
        const next = await getEvalsLatest();
        setData(next);
        setError(null);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login");
          return;
        }
        setError(errorMessage(err));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [router],
  );

  useEffect(() => {
    void load();
  }, [load]);

  if (loading && !data) {
    return <EvalSkeleton />;
  }

  const run = data?.run ?? null;
  const runs = data?.runs ?? [];

  if (!run) {
    return (
      <div className="page">
        <EvalHeader run={null} />
        {error ? (
          <div className="notice notice-error notice-with-action" role="alert">
            <span>{error}</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load(true)}>
              Try again
            </button>
          </div>
        ) : null}
        <section className="empty-stage">
          <span className="empty-stage-icon" aria-hidden="true">
            <FlaskConical size={26} />
          </span>
          <span className="eyebrow">No eval runs imported yet</span>
          <h2>Give the desk a yardstick.</h2>
          <p>
            Run the eval harness against the synthetic rate-confirmation set, then import the
            result. The lab fills with real scores, failure cases and slice breakdowns — never
            placeholder numbers.
          </p>
          <pre className="code-block">
            <code>{`cd backend
../.venv/Scripts/python -m app.evals.runner --dataset ../evals/dataset.jsonl \\
  --provider freellmapi --model gemini-3.5-flash-lite \\
  --name "Free model check" --import-db`}</code>
          </pre>
          <div className="empty-stage-actions">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void load(true)}
              disabled={refreshing}
            >
              <RefreshCw size={15} className={refreshing ? "spin" : ""} aria-hidden="true" />
              {refreshing ? "Checking…" : "Refresh lab"}
            </button>
          </div>
        </section>
      </div>
    );
  }

  const metrics = run.metrics;
  const failures = run.failures ?? [];
  const slices = run.slices ?? [];
  const failedCases = metrics.failed_cases ?? 0;

  return (
    <div className="page">
      <EvalHeader run={run} />

      {error ? (
        <div className="notice notice-error notice-with-action" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load(true)}>
            Try again
          </button>
        </div>
      ) : null}

      <div className="run-bar">
        <div className="run-bar-main">
          <span className="run-bar-label">Latest run</span>
          <strong>{run.name}</strong>
          <span className="run-chip run-chip-model">{run.model}</span>
          <span className="run-chip">{run.extractor}</span>
          <span className="run-chip">{run.split}</span>
          <span className="run-chip">{run.total_cases} cases</span>
          <span className="run-date">{shortDateTime(run.created_at)}</span>
        </div>
        <button
          type="button"
          className="icon-btn bordered"
          onClick={() => void load(true)}
          disabled={refreshing}
          aria-label="Refresh eval lab"
          title="Refresh eval lab"
        >
          <RefreshCw size={16} className={refreshing ? "spin" : ""} aria-hidden="true" />
        </button>
      </div>

      <section className="eval-metrics" aria-label="Headline metrics">
        {METRIC_DEFS.map((definition) => {
          const raw = metricNumber(metrics[definition.key]);
          const display =
            raw === null
              ? "—"
              : definition.kind === "latency"
                ? formatLatency(raw)
                : pct(raw);
          return (
            <div className={`eval-metric eval-tone-${definition.tone}`} key={definition.key}>
              <div className="eval-metric-top">
                <span className="stat-kicker">{definition.label}</span>
                <span className="eval-metric-note">{definition.note(metrics)}</span>
              </div>
              <span className="eval-metric-value">{display}</span>
              <span className="metric-bar" aria-hidden="true">
                <i
                  style={{
                    width: definition.kind === "pct" && raw !== null ? `${clamp01(raw) * 100}%` : "0%",
                  }}
                />
              </span>
            </div>
          );
        })}
      </section>

      {failedCases > 0 || (metrics.clean_pass_rate ?? 1) < 1 ? (
        <div className="eval-flagline">
          <CircleAlert size={14} aria-hidden="true" />
          <span>
            {failedCases > 0
              ? `${failedCases} ${failedCases === 1 ? "case" : "cases"} failed to complete in this run.`
              : "Some clean documents did not pass all checks."}
          </span>
        </div>
      ) : null}

      <div className="eval-grid">
        <section className="panel eval-panel">
          <header className="panel-head">
            <div>
              <span className="eyebrow">Where it breaks</span>
              <h2>Failure review</h2>
            </div>
            <span className="panel-meta">
              {failures.length} {failures.length === 1 ? "case" : "cases"} shown
            </span>
          </header>

          {failures.length === 0 ? (
            <div className="panel-empty panel-empty-good">
              <span className="panel-empty-icon" aria-hidden="true">
                <CheckCircle2 size={22} />
              </span>
              <strong>No failures on this split.</strong>
              <p>
                Every case matched its expected fields and rule flags. Add harder documents before
                calling the workflow solved.
              </p>
            </div>
          ) : (
            <div className="failure-list">
              {failures.map((failure, index) => (
                <article className="failure-item" key={`${failure.case_id}-${index}`}>
                  <div className="failure-top">
                    <span className="failure-case mono">{failure.case_id}</span>
                    <strong>{failure.title}</strong>
                  </div>
                  {failure.tags?.length ? (
                    <div className="tag-row">
                      {failure.tags.map((tag) => (
                        <span className="tag-chip" key={tag}>
                          {tag}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <div className="compare-grid">
                    <div className="compare-box compare-box-expected">
                      <span className="compare-label">Expected</span>
                      <p>{failure.expected || "—"}</p>
                    </div>
                    <div className="compare-box compare-box-actual">
                      <span className="compare-label">Actual</span>
                      <p>{failure.actual || "—"}</p>
                    </div>
                  </div>
                  {failure.detail ? <p className="failure-detail">{failure.detail}</p> : null}
                </article>
              ))}
            </div>
          )}
        </section>

        <div className="eval-side">
          <section className="panel eval-panel">
            <header className="panel-head">
              <div>
                <span className="eyebrow">By segment</span>
                <h2>Slices</h2>
              </div>
              <span className="panel-meta">{slices.length} groups</span>
            </header>
            {slices.length === 0 ? (
              <p className="panel-empty-copy">No slice breakdown was stored with this run.</p>
            ) : (
              <div className="slice-table">
                <div className="slice-row slice-head">
                  <span>Slice</span>
                  <span className="num">n</span>
                  <span>Field</span>
                  <span>Critical</span>
                  <span>Flags</span>
                  <span>Decision</span>
                </div>
                {slices.map((slice) => (
                  <div className="slice-row" key={slice.name}>
                    <span className="slice-name">{slice.name}</span>
                    <span className="num slice-total">{slice.total}</span>
                    <SliceCell value={slice.field_accuracy} />
                    <SliceCell value={slice.critical_field_recall} />
                    <SliceCell value={slice.flag_recall} />
                    <SliceCell value={slice.decision_accuracy} />
                  </div>
                ))}
              </div>
            )}
          </section>

          <RunHistory runs={runs} currentId={run.id} />
        </div>
      </div>

      <section className="method-grid" aria-label="How scoring works">
        <div className="method-item">
          <span className="method-num">01</span>
          <div>
            <strong>Field accuracy</strong>
            <p>Normalized exact match on every canonical field, 24 per case. Money, dates and MC numbers are compared after normalization.</p>
          </div>
        </div>
        <div className="method-item">
          <span className="method-num">02</span>
          <div>
            <strong>Rule flags</strong>
            <p>Recall and precision on deterministic rule codes. Model-confidence warnings are excluded so the rule pack is scored fairly.</p>
          </div>
        </div>
        <div className="method-item">
          <span className="method-num">03</span>
          <div>
            <strong>Decisions</strong>
            <p>Ready versus needs-review, using rule flags only. A clean document that gets flagged fails the decision check.</p>
          </div>
        </div>
      </section>

      {run.notes ? (
        <div className="run-note">
          <TriangleAlert size={14} aria-hidden="true" />
          <span>
            <strong>Run note:</strong> {run.notes}
          </span>
        </div>
      ) : null}
    </div>
  );
}

export default function EvalsPage() {
  return (
    <AppShell active="evals">
      <EvalsLab />
    </AppShell>
  );
}
