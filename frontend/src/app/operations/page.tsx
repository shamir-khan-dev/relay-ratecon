"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Cpu,
  Database,
  GitBranch,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  errorMessage,
  getOperations,
  type OperationsData,
  type OperationsEvent,
} from "@/lib/api";
import {
  formatDuration,
  formatLatency,
  integer,
  pct,
  pluralize,
  relativeTime,
  shortDateTime,
} from "@/lib/format";

type EventTone = "moss" | "rust" | "brick" | "slate" | "ink";

function eventTone(type: string): EventTone {
  const normalized = (type || "").toLowerCase();
  if (normalized.includes("approve") || normalized.includes("export") || normalized.includes("sync")) {
    return "moss";
  }
  if (
    normalized.includes("edit") ||
    normalized.includes("review") ||
    normalized.includes("correct") ||
    normalized.includes("note")
  ) {
    return "rust";
  }
  if (normalized.includes("fail") || normalized.includes("error") || normalized.includes("block")) {
    return "brick";
  }
  if (normalized.includes("queued") || normalized.includes("processing") || normalized.includes("received") || normalized.includes("upload")) {
    return "slate";
  }
  return "ink";
}

function OpsHeader({
  refreshing,
  onRefresh,
}: {
  refreshing: boolean;
  onRefresh: () => void;
}) {
  return (
    <header className="page-head">
      <div className="page-head-copy">
        <div className="page-head-kicker">
          <span className="eyebrow">Operations</span>
          <span className="kicker-sep" aria-hidden="true" />
          <span className="page-date">Run ledger · Northline Freight demo desk</span>
        </div>
        <h1 className="display">
          A calm desk is a <em>measured desk.</em>
        </h1>
        <p className="lede">
          Every model read, reviewer edit and TMS export lands here. Queue counts and throughput
          come from the live demo workspace — this is the handoff view an operations lead would
          watch after rollout.
        </p>
      </div>
      <div className="page-head-actions">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={onRefresh}
          disabled={refreshing}
        >
          <RefreshCw size={15} className={refreshing ? "spin" : ""} aria-hidden="true" />
          {refreshing ? "Refreshing…" : "Refresh ledger"}
        </button>
      </div>
    </header>
  );
}

function EventRow({ event }: { event: OperationsEvent }) {
  const tone = eventTone(event.type);
  return (
    <li className="event-row">
      <span className={`event-dot event-tone-${tone}`} aria-hidden="true" />
      <div className="event-copy">
        <div className="event-top">
          <strong>{event.label}</strong>
          {event.load_number ? <span className="event-load mono">{event.load_number}</span> : null}
        </div>
        <p>{event.detail}</p>
        <span className="event-meta">
          {event.actor} · {relativeTime(event.at)}
        </span>
      </div>
      <span className="event-time mono" title={shortDateTime(event.at)}>
        {relativeTime(event.at)}
      </span>
    </li>
  );
}

function OperationsLedger() {
  const router = useRouter();
  const [data, setData] = useState<OperationsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (manual = false) => {
      if (manual) setRefreshing(true);
      try {
        const next = await getOperations();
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
    return (
      <div className="page">
        <OpsHeader refreshing={false} onRefresh={() => void load(true)} />
        <div className="stat-strip">
          {Array.from({ length: 4 }).map((_, index) => (
            <div className="stat-cell" key={index}>
              <div className="skeleton skeleton-line skeleton-w40" />
              <div className="skeleton skeleton-metric" />
              <div className="skeleton skeleton-line skeleton-w60" />
            </div>
          ))}
        </div>
        <div className="ops-grid">
          <div className="skeleton skeleton-panel skeleton-tall" />
          <div className="skeleton skeleton-panel skeleton-tall" />
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="page">
        <OpsHeader refreshing={refreshing} onRefresh={() => void load(true)} />
        <div className="notice notice-error notice-with-action" role="alert">
          <span>{error ?? "The operations ledger could not be loaded."}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load(true)}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  const { metrics, model_usage: modelUsage, exports, events, routing_policy: policy, jobs } = data;
  const visibleEvents = events.slice(0, 18);

  return (
    <div className="page">
      <OpsHeader refreshing={refreshing} onRefresh={() => void load(true)} />

      {error ? (
        <div className="notice notice-error notice-with-action" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load(true)}>
            Try again
          </button>
        </div>
      ) : null}

      <section className="stat-strip" aria-label="Operational metrics">
        <div className="stat-cell stat-tone-moss">
          <span className="stat-kicker">Straight-through rate</span>
          <span className="stat-value">{pct(metrics.straight_through_rate)}</span>
          <span className="stat-sub">Approved with zero field edits</span>
        </div>
        <div className="stat-cell stat-tone-rust">
          <span className="stat-kicker">Median touch time</span>
          <span className="stat-value stat-value-small">
            {formatDuration(metrics.median_touch_seconds)}
          </span>
          <span className="stat-sub">Extraction to human approval</span>
        </div>
        <div className="stat-cell stat-tone-ink">
          <span className="stat-kicker">Approved total</span>
          <span className="stat-value">{integer(metrics.approved_total)}</span>
          <span className="stat-sub">
            {metrics.approved_7d} in the last 7 days · {metrics.human_edits_total}{" "}
            {pluralize(metrics.human_edits_total, "edit")} logged
          </span>
        </div>
        <div className="stat-cell stat-tone-amber">
          <span className="stat-kicker">Blocked flags now</span>
          <span className="stat-value">{integer(metrics.blocked_flags_current)}</span>
          <span className="stat-sub">Stop sync until a reviewer clears them</span>
        </div>
      </section>

      <div className="ops-grid">
        <section className="panel ops-panel">
          <header className="panel-head">
            <div>
              <span className="eyebrow">Routing policy</span>
              <h2>How a document moves</h2>
            </div>
            <span className="panel-chip">
              <GitBranch size={13} aria-hidden="true" />
              Human-in-the-loop
            </span>
          </header>

          <div className="flow-list">
            <div className="flow-step">
              <span className="flow-num">01</span>
              <div className="flow-body">
                <div className="flow-top">
                  <strong>Read</strong>
                  <span className="flow-code flow-code-primary">{policy.primary}</span>
                </div>
                <p>
                  The free model pool extracts 24 fields with page quotes and confidence. It gets
                  no tools and no write access.
                </p>
              </div>
            </div>
            <div className="flow-step">
              <span className="flow-num">02</span>
              <div className="flow-body">
                <div className="flow-top">
                  <strong>Fallback</strong>
                  <span className="flow-code">{policy.fallback}</span>
                </div>
                <p>
                  If the model pool is unavailable, a labeled offline parser keeps the desk moving
                  and the document shows a downgrade notice.
                </p>
              </div>
            </div>
            <div className="flow-step">
              <span className="flow-num">03</span>
              <div className="flow-body">
                <div className="flow-top">
                  <strong>Gate</strong>
                  <span className="flow-code">human approval</span>
                </div>
                <p>
                  {policy.review_gate.charAt(0).toUpperCase() + policy.review_gate.slice(1)}.
                  Warnings stay approvable; the reviewer owns the judgment call.
                </p>
              </div>
            </div>
            <div className="flow-step">
              <span className="flow-num">04</span>
              <div className="flow-body">
                <div className="flow-top">
                  <strong>Escalate</strong>
                  <span className="flow-code">confidence &lt; 70%</span>
                </div>
                <p>
                  {policy.escalation.charAt(0).toUpperCase() + policy.escalation.slice(1)}, with a
                  model flag and the source quote beside the field.
                </p>
              </div>
            </div>
            <div className="flow-step">
              <span className="flow-num">05</span>
              <div className="flow-body">
                <div className="flow-top">
                  <strong>Sync</strong>
                  <span className="flow-code">idempotent export</span>
                </div>
                <p>
                  Approval writes exactly one TMS export per document. Retries return the same
                  reference instead of creating a duplicate.
                </p>
              </div>
            </div>
          </div>

          <div className="queue-row" aria-label="Job queue">
            <div className="queue-cell">
              <span className="queue-label">Queued</span>
              <strong>{jobs.queued}</strong>
            </div>
            <div className="queue-cell">
              <span className="queue-label">Processing</span>
              <strong>{jobs.processing}</strong>
            </div>
            <div className={`queue-cell${jobs.failed_24h > 0 ? " is-alert" : ""}`}>
              <span className="queue-label">Failed · 24h</span>
              <strong>{jobs.failed_24h}</strong>
            </div>
            <div className="queue-note">
              <Clock3 size={13} aria-hidden="true" />
              Avg read{" "}
              <span className="mono">{formatLatency(metrics.average_processing_ms)}</span>
            </div>
          </div>
        </section>

        <div className="ops-side">
          <section className="panel ops-panel">
            <header className="panel-head">
              <div>
                <span className="eyebrow">Fleet usage</span>
                <h2>Who read the paperwork</h2>
              </div>
              <span className="panel-chip">
                <Cpu size={13} aria-hidden="true" />
                Free pool
              </span>
            </header>
            {modelUsage.length === 0 ? (
              <div className="panel-empty">
                <span className="panel-empty-icon" aria-hidden="true">
                  <Cpu size={20} />
                </span>
                <strong>No model reads yet.</strong>
                <p>Add a document and the extractor usage will show up here.</p>
              </div>
            ) : (
              <div className="usage-list">
                <div className="usage-row usage-head">
                  <span>Model</span>
                  <span className="num">Docs</span>
                  <span className="num">Avg read</span>
                  <span className="num">Tokens</span>
                </div>
                {modelUsage.map((row) => (
                  <div className="usage-row" key={row.model}>
                    <span className="usage-model mono" title={row.model}>
                      {row.model}
                    </span>
                    <span className="num">{row.documents}</span>
                    <span className="num">{formatLatency(row.avg_processing_ms)}</span>
                    <span className="num usage-tokens">
                      {integer(row.tokens_in)} / {integer(row.tokens_out)}
                    </span>
                  </div>
                ))}
              </div>
            )}
            <div className="usage-foot">
              <span>Tokens shown as input / output from stored extractions.</span>
              <span className="mono">{metrics.human_edits_total} edits</span>
            </div>
          </section>

          <section className="panel ops-panel">
            <header className="panel-head">
              <div>
                <span className="eyebrow">Export ledger</span>
                <h2>TMS adapter</h2>
              </div>
              <span className="panel-meta">
                {exports.length} {pluralize(exports.length, "export")}
              </span>
            </header>
            {exports.length === 0 ? (
              <div className="panel-empty">
                <span className="panel-empty-icon" aria-hidden="true">
                  <Database size={20} />
                </span>
                <strong>Nothing exported yet.</strong>
                <p>Approve a clean or corrected document to write the first TMS reference.</p>
              </div>
            ) : (
              <ul className="export-list">
                {exports.map((item) => (
                  <li className="export-row" key={item.id}>
                    <span className="export-check" aria-hidden="true">
                      <CheckCircle2 size={16} />
                    </span>
                    <div className="export-copy">
                      <strong className="mono">{item.tms_reference}</strong>
                      <span>
                        {item.load_number} · approved by {item.approved_by}
                      </span>
                    </div>
                    <span className="export-time" title={shortDateTime(item.created_at)}>
                      {relativeTime(item.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      <section className="panel ops-panel events-panel">
        <header className="panel-head">
          <div>
            <span className="eyebrow">Event stream</span>
            <h2>Latest activity on the desk</h2>
          </div>
          <span className="panel-meta">
            {events.length} {pluralize(events.length, "event")} · newest first
          </span>
        </header>
        {visibleEvents.length === 0 ? (
          <div className="panel-empty">
            <span className="panel-empty-icon" aria-hidden="true">
              <Activity size={20} />
            </span>
            <strong>No events recorded yet.</strong>
            <p>Upload a document and every handoff will appear in this ledger.</p>
          </div>
        ) : (
          <ul className="event-list">
            {visibleEvents.map((event) => (
              <EventRow event={event} key={event.id} />
            ))}
          </ul>
        )}
        {events.length > visibleEvents.length ? (
          <div className="events-foot">
            <ShieldAlert size={13} aria-hidden="true" />
            Showing the newest {visibleEvents.length} of {events.length} recorded events.
          </div>
        ) : null}
      </section>

      <div className="ops-footnote">
        <ArrowRight size={13} aria-hidden="true" />
        <span>
          Counts refresh from the live database. A demo seed resets the desk to seven documents,
          two approved exports and one corrected total.
        </span>
      </div>
    </div>
  );
}

export default function OperationsPage() {
  return (
    <AppShell active="operations">
      <OperationsLedger />
    </AppShell>
  );
}
