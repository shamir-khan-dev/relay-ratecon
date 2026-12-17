"use client";

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  FileText,
  Inbox,
  Plus,
  RefreshCw,
  Search,
  TriangleAlert,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadge";
import { UploadModal } from "@/components/UploadModal";
import {
  ApiError,
  errorMessage,
  getDashboard,
  listDocuments,
  type DashboardData,
  type DocumentCounts,
  type DocumentListItem,
} from "@/lib/api";
import { CRITICAL_FIELD_COUNT } from "@/lib/fields";
import {
  formatDuration,
  longDate,
  money,
  pluralize,
  relativeTime,
  shortDateTime,
} from "@/lib/format";

type FilterKey = "all" | "needs_review" | "ready" | "approved" | "processing" | "failed";

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "needs_review", label: "Needs review" },
  { key: "ready", label: "Ready" },
  { key: "approved", label: "Approved" },
  { key: "processing", label: "Processing" },
  { key: "failed", label: "Failed" },
];

const EMPTY_COUNTS: DocumentCounts = {
  all: 0,
  needs_review: 0,
  ready: 0,
  approved: 0,
  processing: 0,
  failed: 0,
};

function CheckSummary({ doc }: { doc: DocumentListItem }) {
  if (doc.status === "queued" || doc.status === "processing") {
    return (
      <span className="check-line check-reading">
        <span className="spinner spinner-dark spinner-xs" aria-hidden="true" />
        Reading fields
      </span>
    );
  }
  if (doc.status === "failed") {
    return (
      <span className="check-line check-block">
        <CircleAlert size={14} aria-hidden="true" />
        Extraction failed
      </span>
    );
  }
  if (doc.blocking_count > 0) {
    return (
      <span className="check-line check-block">
        <CircleAlert size={14} aria-hidden="true" />
        <span>{doc.top_flag ?? "Blocking issue"}</span>
        {doc.flag_count > 1 ? <span className="check-more">+{doc.flag_count - 1}</span> : null}
      </span>
    );
  }
  if (doc.flag_count > 0) {
    return (
      <span className="check-line check-warn">
        <TriangleAlert size={14} aria-hidden="true" />
        <span>{doc.top_flag ?? "Needs a look"}</span>
        {doc.flag_count > 1 ? <span className="check-more">+{doc.flag_count - 1}</span> : null}
      </span>
    );
  }
  return (
    <span className="check-line check-clear">
      <CheckCircle2 size={14} aria-hidden="true" />
      All checks passed
    </span>
  );
}

function InboxDesk() {
  const router = useRouter();
  const [docs, setDocs] = useState<DocumentListItem[]>([]);
  const [counts, setCounts] = useState<DocumentCounts>(EMPTY_COUNTS);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);

  const load = useCallback(
    async (mode: "initial" | "silent" | "manual" = "silent") => {
      if (mode === "initial") setLoading(true);
      if (mode === "manual") setRefreshing(true);
      try {
        const [nextDashboard, nextList] = await Promise.all([getDashboard(), listDocuments()]);
        setDashboard(nextDashboard);
        setDocs(nextList.items);
        setCounts(nextList.counts);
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
    void load("initial");
  }, [load]);

  useEffect(() => {
    if (counts.processing <= 0) return;
    const timer = window.setInterval(() => {
      void load("silent");
    }, 2500);
    return () => window.clearInterval(timer);
  }, [counts.processing, load]);

  const visibleDocs = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return docs.filter((doc) => {
      const matchesFilter =
        filter === "all"
          ? true
          : filter === "processing"
            ? doc.status === "queued" || doc.status === "processing"
            : doc.status === filter;
      if (!matchesFilter) return false;
      if (!needle) return true;
      return [doc.load_number, doc.filename, doc.carrier_name, doc.pickup, doc.delivery]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(needle));
    });
  }, [docs, filter, query]);

  const stats = dashboard?.stats;
  const needs = stats?.needs_review ?? counts.needs_review;
  const ready = stats?.ready_to_approve ?? counts.ready;

  let headline: ReactNode;
  if (!loading && counts.all === 0) {
    headline = (
      <>
        No rate cons on the desk <em>yet.</em>
      </>
    );
  } else if (needs > 0) {
    headline = (
      <>
        {needs} {needs === 1 ? "load needs" : "loads need"} a <em>human eye.</em>
      </>
    );
  } else if (ready > 0) {
    headline = (
      <>
        {ready} {ready === 1 ? "load is" : "loads are"} <em>ready to clear.</em>
      </>
    );
  } else if (counts.processing > 0) {
    headline = (
      <>
        Paperwork is <em>moving through.</em>
      </>
    );
  } else if (!loading) {
    headline = (
      <>
        The desk is <em>clear.</em>
      </>
    );
  } else {
    headline = (
      <>
        Opening the <em>intake desk.</em>
      </>
    );
  }

  const summaryParts: string[] = [];
  if (needs > 0) summaryParts.push(`${needs} flagged for review`);
  if (ready > 0) summaryParts.push(`${ready} clean and waiting`);
  if (counts.processing > 0) summaryParts.push(`${counts.processing} being read`);
  if (counts.approved > 0) summaryParts.push(`${counts.approved} synced to the TMS adapter`);
  const summaryLine =
    summaryParts.length > 0
      ? `${summaryParts.join(" · ")}.`
      : "Upload a signed rate confirmation to start the intake loop.";

  const clearFilters = () => {
    setFilter("all");
    setQuery("");
  };

  return (
    <div className="page">
      <header className="page-head">
        <div className="page-head-copy">
          <div className="page-head-kicker">
            <span className="eyebrow">Intake desk</span>
            <span className="kicker-sep" aria-hidden="true" />
            <span className="page-date" suppressHydrationWarning>
              {longDate(new Date())}
            </span>
          </div>
          <h1 className="display">{headline}</h1>
          <p className="lede">
            {summaryLine} Relay reads the paperwork, checks the math, and leaves the call to you.
          </p>
        </div>
        <div className="page-head-actions">
          <button type="button" className="btn btn-primary btn-lg" onClick={() => setUploadOpen(true)}>
            <Plus size={17} aria-hidden="true" />
            Add document
          </button>
        </div>
      </header>

      <section className="stat-strip" aria-label="Desk summary">
        <div className="stat-cell stat-tone-amber">
          <span className="stat-kicker">Needs review</span>
          <span className="stat-value">{loading && !dashboard ? "—" : needs}</span>
          <span className="stat-sub">Blocking or warning flags</span>
        </div>
        <div className="stat-cell stat-tone-moss">
          <span className="stat-kicker">Ready to approve</span>
          <span className="stat-value">{loading && !dashboard ? "—" : ready}</span>
          <span className="stat-sub">Clean checks, waiting on a person</span>
        </div>
        <div className="stat-cell stat-tone-ink">
          <span className="stat-kicker">Approved this week</span>
          <span className="stat-value">
            {loading && !dashboard ? "—" : (stats?.approved_this_week ?? 0)}
          </span>
          <span className="stat-sub">Synced in the last 7 days</span>
        </div>
        <div className="stat-cell stat-tone-rust">
          <span className="stat-kicker">Median touch time</span>
          <span className="stat-value stat-value-small">
            {loading && !dashboard ? "—" : formatDuration(stats?.median_touch_seconds ?? null)}
          </span>
          <span className="stat-sub">Extraction to human approval</span>
        </div>
      </section>

      {error ? (
        <div className="notice notice-error notice-with-action" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void load("manual")}
          >
            Try again
          </button>
        </div>
      ) : null}

      <section className="ledger" aria-label="Rate confirmation queue">
        <div className="ledger-band">
          <span className="eyebrow">Intake ledger</span>
          <span className="ledger-band-meta">
            {counts.all} {pluralize(counts.all, "document")} · latest first
            {dashboard ? ` · refreshed ${relativeTime(dashboard.generated_at)}` : ""}
          </span>
        </div>

        <div className="ledger-toolbar">
          <div className="tabs" role="tablist" aria-label="Filter documents">
            {FILTERS.map((tab) => {
              const active = filter === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`tab${active ? " is-active" : ""}`}
                  onClick={() => setFilter(tab.key)}
                >
                  {tab.label}
                  <span className="tab-count">{counts[tab.key]}</span>
                </button>
              );
            })}
          </div>
          <div className="toolbar-right">
            <label className="search-box">
              <Search size={15} aria-hidden="true" />
              <span className="sr-only">Search documents</span>
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search load, carrier, lane…"
              />
            </label>
            <button
              type="button"
              className="icon-btn bordered"
              onClick={() => void load("manual")}
              disabled={refreshing || loading}
              aria-label="Refresh desk"
              title="Refresh desk"
            >
              <RefreshCw size={16} className={refreshing ? "spin" : ""} aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="doc-table">
            <thead>
              <tr>
                <th scope="col">Load / document</th>
                <th scope="col">Carrier</th>
                <th scope="col">Lane</th>
                <th scope="col" className="num">
                  Total
                </th>
                <th scope="col">Checks</th>
                <th scope="col">Status</th>
                <th scope="col">Updated</th>
              </tr>
            </thead>
            <tbody>
              {loading && docs.length === 0
                ? Array.from({ length: 4 }).map((_, index) => (
                    <tr key={`skeleton-${index}`} className="doc-row skeleton-tr">
                      <td colSpan={7}>
                        <div className="skeleton skeleton-row" />
                      </td>
                    </tr>
                  ))
                : visibleDocs.map((doc) => {
                    const href = `/documents/${doc.id}`;
                    return (
                      <tr
                        key={doc.id}
                        className="doc-row"
                        onClick={(event) => {
                          if ((event.target as HTMLElement).closest("a,button,input")) return;
                          router.push(href);
                        }}
                      >
                        <td>
                          <Link href={href} className="doc-id-link" onClick={(event) => event.stopPropagation()}>
                            {doc.load_number ?? "Unread load"}
                          </Link>
                          <span className="doc-file">
                            <FileText size={12} aria-hidden="true" />
                            <span>{doc.filename}</span>
                          </span>
                        </td>
                        <td>
                          <span className="cell-strong">{doc.carrier_name ?? "—"}</span>
                        </td>
                        <td>
                          {doc.pickup || doc.delivery ? (
                            <span className="lane">
                              <span>{doc.pickup ?? "—"}</span>
                              <ArrowRight size={13} aria-hidden="true" />
                              <span>{doc.delivery ?? "—"}</span>
                            </span>
                          ) : (
                            <span className="cell-muted">—</span>
                          )}
                        </td>
                        <td className="num">
                          <span className="money-cell">{money(doc.total_usd)}</span>
                        </td>
                        <td>
                          <CheckSummary doc={doc} />
                        </td>
                        <td>
                          <StatusBadge status={doc.status} />
                        </td>
                        <td>
                          <span className="cell-time" title={shortDateTime(doc.updated_at)}>
                            {relativeTime(doc.updated_at || doc.created_at)}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
            </tbody>
          </table>
        </div>

        {!loading && visibleDocs.length === 0 ? (
          <div className="ledger-empty">
            <span className="empty-icon" aria-hidden="true">
              {docs.length === 0 ? <Inbox size={22} /> : <Search size={22} />}
            </span>
            {docs.length === 0 ? (
              <>
                <h3>No documents on the desk yet.</h3>
                <p>
                  Add a signed rate confirmation. Relay will read it, check it against the load
                  record, and bring you only the exceptions.
                </p>
                <button type="button" className="btn btn-primary" onClick={() => setUploadOpen(true)}>
                  <Plus size={16} aria-hidden="true" />
                  Add the first document
                </button>
              </>
            ) : (
              <>
                <h3>Nothing matches this view.</h3>
                <p>Try a different tab, or clear the search to see the whole desk.</p>
                <button type="button" className="btn btn-secondary" onClick={clearFilters}>
                  Clear filters
                </button>
              </>
            )}
          </div>
        ) : null}

        <div className="ledger-foot">
          <span>
            <strong>Rule pack</strong> fr-ratecon-v1 · {CRITICAL_FIELD_COUNT} critical fields guarded
          </span>
          <span className="ledger-legend">
            <span>
              <i className="legend-dot legend-block" aria-hidden="true" />
              Blocking stops sync
            </span>
            <span>
              <i className="legend-dot legend-warn" aria-hidden="true" />
              Warning needs a look
            </span>
            <span>
              <i className="legend-dot legend-clear" aria-hidden="true" />
              Clean goes to approval
            </span>
          </span>
        </div>
      </section>

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={(doc) => {
          setUploadOpen(false);
          router.push(`/documents/${doc.id}`);
        }}
      />
    </div>
  );
}

export default function Page() {
  return (
    <AppShell active="inbox">
      <InboxDesk />
    </AppShell>
  );
}
