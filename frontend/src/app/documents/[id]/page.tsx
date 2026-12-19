"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import Image from "next/image";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleAlert,
  Database,
  ExternalLink,
  Eye,
  FileText,
  Info,
  RefreshCw,
  ScanLine,
  ShieldAlert,
  TriangleAlert,
} from "lucide-react";
import { AppShell, useApp } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ApiError,
  approveDocument,
  documentFileUrl,
  documentPreviewUrl,
  errorMessage,
  getDocument,
  reprocessDocument,
  updateDocument,
  type DocumentDetail,
  type FieldValue,
  type Flag,
  type TimelineStep,
} from "@/lib/api";
import {
  FIELD_BY_KEY,
  FIELD_GROUPS,
  draftFromFields,
  fieldToDraft,
  normalizeDraftValue,
  sameDraftValue,
  type FieldDef,
  type FieldGroup,
} from "@/lib/fields";
import {
  formatLatency,
  integer,
  money,
  pluralize,
  relativeTime,
  shortDateTime,
} from "@/lib/format";

function ConfidenceChip({
  field,
  isDirty,
}: {
  field: FieldValue | undefined;
  isDirty: boolean;
}) {
  if (!field || field.value === null || field.value === undefined) {
    return (
      <span className="confidence confidence-missing">
        <span className="conf-dot" aria-hidden="true" />
        Not found
      </span>
    );
  }
  if (isDirty) {
    return (
      <span className="confidence confidence-edited">
        <span className="conf-dot" aria-hidden="true" />
        Edited · not saved
      </span>
    );
  }
  if (field.edited) {
    return (
      <span className="confidence confidence-edited">
        <span className="conf-dot" aria-hidden="true" />
        Edited by reviewer
      </span>
    );
  }
  const score = Math.max(0, Math.min(1, Number(field.confidence ?? 0)));
  const level = score >= 0.85 ? "high" : score >= 0.7 ? "mid" : "low";
  return (
    <span className={`confidence confidence-${level}`}>
      <span className="conf-dot" aria-hidden="true" />
      {Math.round(score * 100)}% match
    </span>
  );
}

function flagIcon(severity: Flag["severity"]) {
  if (severity === "blocking") return <CircleAlert size={17} aria-hidden="true" />;
  if (severity === "warning") return <TriangleAlert size={17} aria-hidden="true" />;
  return <Info size={17} aria-hidden="true" />;
}

function FlagsPanel({
  flags,
  validation,
}: {
  flags: Flag[];
  validation: DocumentDetail["validation"];
}) {
  if (!flags || flags.length === 0) {
    return (
      <div className="flag-clear" role="status">
        <span className="flag-clear-icon" aria-hidden="true">
          <CheckCircle2 size={19} />
        </span>
        <div>
          <strong>All checks passed.</strong>
          <span>
            {validation.passed_rules} of {validation.total_rules} rules clear. This document can be
            approved as read.
          </span>
        </div>
      </div>
    );
  }

  const blocking = validation.blocking;
  const headCopy =
    blocking > 0
      ? `${blocking} blocking ${pluralize(blocking, "issue")} ${blocking === 1 ? "stops" : "stop"} sync`
      : `${validation.warnings} ${pluralize(validation.warnings, "warning")} ${validation.warnings === 1 ? "needs" : "need"} a look`;

  return (
    <section className="flag-panel" aria-label="Validation flags">
      <header className={`flag-head ${blocking > 0 ? "is-blocking" : "is-warning"}`}>
        <span className="flag-head-icon" aria-hidden="true">
          {blocking > 0 ? <CircleAlert size={17} /> : <TriangleAlert size={17} />}
        </span>
        <div className="flag-head-copy">
          <strong>{headCopy}</strong>
          <span>
            {validation.passed_rules} of {validation.total_rules} rules clear.{" "}
            {blocking > 0
              ? "Fix the field and save to re-run the checks."
              : "Warnings do not block approval."}
          </span>
        </div>
      </header>
      <div className="flag-list">
        {flags.map((flag, index) => {
          const fieldDef = flag.field ? FIELD_BY_KEY[flag.field] : undefined;
          return (
            <article
              key={`${flag.code}-${flag.field ?? "general"}-${index}`}
              className={`flag-row flag-${flag.severity}`}
            >
              <span className="flag-row-icon" aria-hidden="true">
                {flagIcon(flag.severity)}
              </span>
              <div className="flag-row-copy">
                <div className="flag-row-top">
                  <strong>{flag.title}</strong>
                  {fieldDef ? <span className="flag-field-chip">{fieldDef.label}</span> : null}
                  <span className="flag-code">{flag.code}</span>
                </div>
                <p>{flag.detail}</p>
                {flag.expected || flag.actual ? (
                  <div className="flag-compare">
                    {flag.expected ? (
                      <span className="compare-pill compare-expected">
                        <em>Expected</em> {flag.expected}
                      </span>
                    ) : null}
                    {flag.actual ? (
                      <span className="compare-pill compare-actual">
                        <em>On document</em> {flag.actual}
                      </span>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}

function FieldSections({
  doc,
  draft,
  dirty,
  fieldErrors,
  disabled,
  onChange,
}: {
  doc: DocumentDetail;
  draft: Record<string, string>;
  dirty: Set<string>;
  fieldErrors: Record<string, string>;
  disabled: boolean;
  onChange: (key: string, value: string) => void;
}) {
  return (
    <>
      <div className="form-legend">
        <Info size={13} aria-hidden="true" />
        <span>
          A rust dot marks a critical field. Quotes come from the source PDF. Every edit is written
          to the audit log.
        </span>
      </div>

      {FIELD_GROUPS.map((group: FieldGroup) => (
        <section className="form-section" key={group.id} aria-labelledby={`section-${group.id}`}>
          <header className="section-head">
            <div className="section-head-copy">
              <span className="eyebrow">
                {group.index} / {group.title}
              </span>
              <h2 id={`section-${group.id}`}>{group.caption}</h2>
            </div>
            <span className="section-count">{group.fields.length} fields</span>
          </header>

          <div className="field-grid">
            {group.fields.map((field: FieldDef) => {
              const value = doc.fields[field.key];
              const isDirty = dirty.has(field.key);
              const error = fieldErrors[field.key];
              const inputId = `field-${field.key}`;
              const hasValue = value?.value !== null && value?.value !== undefined;
              const quote = value?.quote?.trim();
              return (
                <div
                  key={field.key}
                  className={`field${field.wide ? " wide" : ""}${field.highlight ? " is-total" : ""}`}
                >
                  <div className="field-label-row">
                    <label className="field-label" htmlFor={inputId}>
                      {field.label}
                      {field.critical ? (
                        <span className="crit-dot" title="Critical field — a mistake can block payment">
                          <span className="sr-only"> (critical)</span>
                        </span>
                      ) : null}
                    </label>
                    {isDirty ? (
                      <span className="mini-tag unsaved">unsaved</span>
                    ) : value?.edited ? (
                      <span className="mini-tag edited">edited</span>
                    ) : null}
                  </div>

                  <div className={`input-wrap${field.prefix ? " has-prefix" : ""}${field.suffix ? " has-suffix" : ""}`}>
                    {field.prefix ? (
                      <span className="input-affix input-prefix" aria-hidden="true">
                        {field.prefix}
                      </span>
                    ) : null}
                    <input
                      id={inputId}
                      className={`input${field.highlight ? " input-total" : ""}${error ? " has-error" : ""}${field.type === "number" ? " input-num" : ""}`}
                      type="text"
                      inputMode={field.type === "number" ? "decimal" : undefined}
                      autoComplete="off"
                      spellCheck={field.type === "text"}
                      value={draft[field.key] ?? ""}
                      onChange={(event) => onChange(field.key, event.target.value)}
                      disabled={disabled}
                      placeholder={field.placeholder}
                      aria-invalid={error ? true : undefined}
                      aria-describedby={error ? `${inputId}-error` : undefined}
                    />
                    {field.suffix ? (
                      <span className="input-affix input-suffix" aria-hidden="true">
                        {field.suffix}
                      </span>
                    ) : null}
                  </div>

                  {error ? (
                    <span className="field-error" id={`${inputId}-error`}>
                      {error}
                    </span>
                  ) : (
                    <div className="field-meta">
                      <ConfidenceChip field={value} isDirty={isDirty} />
                      {quote ? (
                        <span className="evidence" title={quote}>
                          p.{value?.page ?? "?"} · “{quote}”
                        </span>
                      ) : (
                        <span className="evidence evidence-none">
                          {hasValue ? "No quote captured" : "No source value"}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      ))}
    </>
  );
}

function TimelinePanel({ steps, processingMs }: { steps: TimelineStep[]; processingMs: number | null }) {
  return (
    <section className="timeline-panel" aria-label="Document timeline">
      <header className="timeline-head">
        <div>
          <span className="eyebrow">Run timeline</span>
          <h2>What happened to this document</h2>
        </div>
        {processingMs ? (
          <span className="timeline-total">Read in {formatLatency(processingMs)}</span>
        ) : null}
      </header>
      <ol className="timeline">
        {steps.map((step) => (
          <li key={step.step} className={`tl-item tl-${step.state}`}>
            <span className="tl-dot" aria-hidden="true">
              {step.state === "done" ? (
                <Check size={11} strokeWidth={2.6} />
              ) : step.state === "failed" ? (
                <CircleAlert size={11} />
              ) : null}
            </span>
            <div className="tl-copy">
              <strong>{step.label}</strong>
              <span>{step.detail}</span>
            </div>
            <span className="tl-at" title={step.at ? shortDateTime(step.at) : undefined}>
              {step.at ? shortDateTime(step.at) : "—"}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function ProcessingPanel({ doc }: { doc: DocumentDetail }) {
  return (
    <div className="state-panel processing-panel" role="status" aria-live="polite">
      <span className="state-icon state-icon-live" aria-hidden="true">
        <ScanLine size={24} />
      </span>
      <span className="eyebrow">Extraction in progress</span>
      <h2>Reading the rate confirmation.</h2>
      <p>
        Relay is pulling 24 fields with page quotes and confidence, then running the rule pack
        against the TMS load record. This page updates itself.
      </p>
      <div className="scan-track" aria-hidden="true">
        <span />
      </div>
      <ul className="processing-steps">
        {doc.timeline.map((step) => (
          <li key={step.step} className={`process-step tl-${step.state}`}>
            <span className="tl-dot" aria-hidden="true">
              {step.state === "done" ? <Check size={11} strokeWidth={2.6} /> : null}
            </span>
            <span>{step.label}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function FailedPanel({
  doc,
  busy,
  onRetry,
}: {
  doc: DocumentDetail;
  busy: boolean;
  onRetry: () => void;
}) {
  return (
    <div className="state-panel failed-panel" role="alert">
      <span className="state-icon state-icon-failed" aria-hidden="true">
        <ShieldAlert size={24} />
      </span>
      <span className="eyebrow">Extraction failed</span>
      <h2>Relay could not read this document.</h2>
      <p>{doc.error ?? "The extractor did not return usable fields for this PDF."}</p>
      <div className="state-actions">
        <button type="button" className="btn btn-primary" onClick={onRetry} disabled={busy}>
          {busy ? <span className="spinner" aria-hidden="true" /> : <RefreshCw size={15} aria-hidden="true" />}
          {busy ? "Queueing another read…" : "Try extraction again"}
        </button>
        <Link href="/" className="btn btn-secondary">
          Back to intake desk
        </Link>
      </div>
    </div>
  );
}

function ReviewSkeleton() {
  return (
    <div className="page review-page">
      <div className="skeleton skeleton-back" />
      <div className="skeleton skeleton-title" />
      <div className="review-grid">
        <div className="skeleton skeleton-doc" />
        <div className="review-pane">
          <div className="skeleton skeleton-banner" />
          <div className="skeleton skeleton-section" />
          <div className="skeleton skeleton-section skeleton-tall" />
        </div>
      </div>
    </div>
  );
}

function cityState(doc: DocumentDetail, prefix: "pickup" | "delivery"): string {
  const city = doc.fields[`${prefix}_city`]?.value;
  const state = doc.fields[`${prefix}_state`]?.value;
  if (!city && !state) return "";
  return [city, state].filter(Boolean).join(", ");
}

function DocumentWorkbench() {
  const params = useParams();
  const rawId = params?.id;
  const id = Array.isArray(rawId) ? rawId[0] : rawId ?? "";
  const router = useRouter();
  const { session } = useApp();

  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set<string>());
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<{ message: string; status: number | null } | null>(
    null,
  );
  const [actionError, setActionError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [approving, setApproving] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [showSource, setShowSource] = useState(false);
  const dirtyRef = useRef(false);
  const docStatus = doc?.status;

  useEffect(() => {
    dirtyRef.current = dirty.size > 0;
  }, [dirty]);

  const applyDoc = useCallback((next: DocumentDetail, forceDraft = false) => {
    setDoc(next);
    if (forceDraft || !dirtyRef.current) {
      setDraft(draftFromFields(next.fields));
      setDirty(new Set<string>());
      dirtyRef.current = false;
    }
  }, []);

  useEffect(() => {
    if (!id) return;
    let alive = true;
    setLoading(true);
    setLoadError(null);
    setDoc(null);
    setDraft({});
    setDirty(new Set<string>());
    setNote("");
    setActionError(null);
    setSuccessMsg(null);
    setFieldErrors({});
    setShowSource(false);

    getDocument(id)
      .then((next) => {
        if (!alive) return;
        applyDoc(next, true);
        setLoading(false);
      })
      .catch((err) => {
        if (!alive) return;
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login");
          return;
        }
        setLoadError({
          message: errorMessage(err),
          status: err instanceof ApiError ? err.status : null,
        });
        setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [id, applyDoc, router]);

  useEffect(() => {
    if (!id || !docStatus || (docStatus !== "queued" && docStatus !== "processing")) return;
    const timer = window.setInterval(() => {
      getDocument(id)
        .then((next) => applyDoc(next))
        .catch((err) => {
          if (err instanceof ApiError && err.status === 401) {
            router.replace("/login");
          }
        });
    }, 1800);
    return () => window.clearInterval(timer);
  }, [id, docStatus, applyDoc, router]);

  const handleFieldChange = (key: string, value: string) => {
    if (!doc) return;
    setDraft((previous) => ({ ...previous, [key]: value }));
    setFieldErrors((previous) => {
      if (!(key in previous)) return previous;
      const next = { ...previous };
      delete next[key];
      return next;
    });
    setActionError(null);
    setSuccessMsg(null);
    const def = FIELD_BY_KEY[key];
    const original = fieldToDraft(doc.fields[key]);
    const unchanged = def ? sameDraftValue(def, value, original) : value === original;
    setDirty((previous) => {
      const next = new Set(previous);
      if (unchanged) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const buildPatch = () => {
    const fields: Record<string, string | number | null> = {};
    const errors: Record<string, string> = {};
    for (const key of Array.from(dirty)) {
      const def = FIELD_BY_KEY[key];
      if (!def) continue;
      const result = normalizeDraftValue(def, draft[key] ?? "");
      if (result.error) errors[key] = result.error;
      else fields[key] = result.value;
    }
    return { fields, errors };
  };

  const handleSave = async () => {
    if (!doc || saving || approving || !doc.can_edit || (dirty.size === 0 && !note.trim())) return;
    const { fields, errors } = buildPatch();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setActionError("Fix the highlighted field before saving.");
      return;
    }
    setSaving(true);
    setActionError(null);
    setSuccessMsg(null);
    setFieldErrors({});
    const beforeBlocking = doc.validation.blocking;
    try {
      const next = await updateDocument(doc.id, fields, note);
      applyDoc(next, true);
      setNote("");
      if (dirty.size === 0) {
        setSuccessMsg("Review note saved to the audit log.");
      } else {
        const cleared = beforeBlocking - next.validation.blocking;
        if (cleared > 0) {
          setSuccessMsg(
            `Changes saved. ${cleared} blocking ${pluralize(cleared, "issue")} cleared and the checks were re-run.`,
          );
        } else {
          setSuccessMsg("Changes saved. Checks were re-run on the new values.");
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleApprove = async () => {
    if (!doc || approving || saving || dirty.size > 0 || note.trim()) return;
    setApproving(true);
    setActionError(null);
    setSuccessMsg(null);
    try {
      const next = await approveDocument(doc.id, session.user.name);
      applyDoc(next, true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(errorMessage(err));
      if (err instanceof ApiError && err.status === 409) {
        try {
          const fresh = await getDocument(doc.id);
          applyDoc(fresh, true);
        } catch {
          // Keep the current view; the 409 message still explains the block.
        }
      }
    } finally {
      setApproving(false);
    }
  };

  const handleReprocess = async () => {
    if (!doc || reprocessing) return;
    setReprocessing(true);
    setActionError(null);
    setSuccessMsg(null);
    try {
      const next = await reprocessDocument(doc.id);
      applyDoc(next, true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(errorMessage(err));
    } finally {
      setReprocessing(false);
    }
  };

  const laneSummary = useMemo(() => {
    if (!doc) return "";
    const pickup = cityState(doc, "pickup");
    const delivery = cityState(doc, "delivery");
    if (!pickup && !delivery) return "";
    return `${pickup || "Origin"} → ${delivery || "Destination"}`;
  }, [doc]);

  if (loading) {
    return <ReviewSkeleton />;
  }

  if (loadError || !doc) {
    const notFound = loadError?.status === 404;
    return (
      <div className="page review-page">
        <Link href="/" className="back-link">
          <ArrowLeft size={14} aria-hidden="true" />
          Intake desk
        </Link>
        <div className="state-panel notfound-panel">
          <span className="state-icon" aria-hidden="true">
            <FileText size={24} />
          </span>
          <span className="eyebrow">{notFound ? "Not on the desk" : "Could not load"}</span>
          <h2>{notFound ? "That document is not on this desk." : "The document could not be loaded."}</h2>
          <p>
            {notFound
              ? "It may belong to another workspace, or the demo data was reset. Head back to the intake desk and pick another load."
              : loadError?.message ?? "The Relay API did not answer."}
          </p>
          <div className="state-actions">
            <Link href="/" className="btn btn-primary">
              Back to intake desk
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const title =
    String(doc.fields.load_number?.value ?? "").trim() || doc.filename.replace(/\.pdf$/i, "");
  const isProcessing = doc.status === "queued" || doc.status === "processing";
  const isFailed = doc.status === "failed";
  const isApproved = doc.status === "approved";
  const inputsDisabled = !doc.can_edit || saving || approving;
  const blocking = doc.validation.blocking;
  const warnings = doc.validation.warnings;

  const hasNote = note.trim().length > 0;
  let actionSummary = "";
  if (dirty.size > 0) {
    actionSummary = `${dirty.size} unsaved ${pluralize(dirty.size, "change")}. Save to re-run the checks${hasNote ? " and log the note" : ""}.`;
  } else if (hasNote) {
    actionSummary = "Review note is ready to save to the audit log.";
  } else if (blocking > 0) {
    actionSummary = `${blocking} blocking ${pluralize(blocking, "issue")} ${blocking === 1 ? "stops" : "stop"} sync. Fix the flag, then save.`;
  } else if (warnings > 0) {
    actionSummary = `${warnings} ${pluralize(warnings, "warning")} remain — a judgment call. Approve when you are satisfied.`;
  } else {
    actionSummary = "All checks passed. Approve to create one TMS export.";
  }

  const approveDisabled =
    approving ||
    saving ||
    dirty.size > 0 ||
    hasNote ||
    blocking > 0 ||
    !(doc.status === "ready" || doc.status === "needs_review");
  const approveTitle =
    dirty.size > 0
      ? `Save ${dirty.size} unsaved ${pluralize(dirty.size, "change")} first.`
      : hasNote
        ? "Save the review note first."
        : blocking > 0
        ? `Resolve ${blocking} blocking ${pluralize(blocking, "issue")} before syncing.`
        : isProcessing
          ? "Wait for extraction to finish."
          : "Approve and create one idempotent TMS export.";

  return (
    <div className="page review-page">
      <div className="workbench-top">
        <div className="workbench-top-left">
          <Link href="/" className="back-link">
            <ArrowLeft size={14} aria-hidden="true" />
            Intake desk
          </Link>
          <div className="workbench-title-row">
            <h1 className="workbench-title">{title}</h1>
            <StatusBadge status={doc.status} />
          </div>
          <div className="workbench-subline">
            <span>{doc.filename}</span>
            {doc.fields.carrier_name?.value ? (
              <>
                <span className="sub-dot" aria-hidden="true" />
                <span>{String(doc.fields.carrier_name.value)}</span>
              </>
            ) : null}
            {laneSummary ? (
              <>
                <span className="sub-dot" aria-hidden="true" />
                <span>{laneSummary}</span>
              </>
            ) : null}
          </div>
        </div>
        <div className="workbench-facts">
          <div className="fact">
            <span className="fact-label">Model read</span>
            <span className="fact-value mono">{doc.extractor.model}</span>
          </div>
          <div className="fact">
            <span className="fact-label">Prompt</span>
            <span className="fact-value mono">{doc.extractor.prompt_version}</span>
          </div>
          <div className="fact">
            <span className="fact-label">Received</span>
            <span className="fact-value">{relativeTime(doc.created_at)}</span>
          </div>
        </div>
      </div>

      <div className="review-grid">
        <aside className="doc-pane" aria-label="Source document">
          <div className="doc-pane-head">
            <div className="doc-pane-title">
              <span className="doc-pane-icon" aria-hidden="true">
                <FileText size={16} />
              </span>
              <div>
                <strong>{doc.filename}</strong>
                <span>Original source · PDF</span>
              </div>
            </div>
            <a
              className="btn btn-secondary btn-sm"
              href={documentFileUrl(doc.id)}
              target="_blank"
              rel="noreferrer"
            >
              <ExternalLink size={14} aria-hidden="true" />
              Open PDF
            </a>
          </div>

          <div className="doc-viewer">
            {isFailed ? (
              <div className="doc-viewer-fallback">
                The source PDF stays attached, but the review opens after extraction succeeds.
              </div>
            ) : (
              <Image
                key={doc.id}
                src={documentPreviewUrl(doc.id)}
                alt={`Source PDF preview: ${doc.filename}`}
                width={979}
                height={1267}
                priority
                unoptimized
                className="doc-frame"
              />
            )}
          </div>

          {doc.source_text ? (
            <div className="doc-source">
              <button
                type="button"
                className="doc-source-toggle"
                onClick={() => setShowSource((value) => !value)}
                aria-expanded={showSource}
              >
                <span>
                  <Eye size={14} aria-hidden="true" />
                  {showSource ? "Hide extracted text" : "Show extracted text"}
                </span>
                <span className="mono-muted">{integer(doc.source_text.length)} chars</span>
              </button>
              {showSource ? <pre className="source-text">{doc.source_text}</pre> : null}
            </div>
          ) : null}

          <div className="lr-panel">
            <div className="lr-head">
              <span className="eyebrow">Load record on file</span>
              <span className="lr-tag">
                <Database size={12} aria-hidden="true" />
                TMS snapshot
              </span>
            </div>
            {doc.load_record ? (
              <div className="lr-grid">
                <div>
                  <span className="lr-label">Load</span>
                  <span className="lr-value mono">{doc.load_record.load_number}</span>
                </div>
                <div>
                  <span className="lr-label">Total on record</span>
                  <span className="lr-value mono">{money(doc.load_record.total_usd)}</span>
                </div>
                <div>
                  <span className="lr-label">Carrier</span>
                  <span className="lr-value">{doc.load_record.carrier_name ?? "—"}</span>
                </div>
                <div>
                  <span className="lr-label">Equipment</span>
                  <span className="lr-value">{doc.load_record.equipment ?? "—"}</span>
                </div>
                <div>
                  <span className="lr-label">Pickup</span>
                  <span className="lr-value mono">{doc.load_record.pickup_date ?? "—"}</span>
                </div>
                <div>
                  <span className="lr-label">Delivery</span>
                  <span className="lr-value mono">{doc.load_record.delivery_date ?? "—"}</span>
                </div>
              </div>
            ) : (
              <p className="lr-empty">
                No TMS load record matches this load number yet. Confirm the details before
                approving.
              </p>
            )}
          </div>
        </aside>

        <div className="review-pane">
          {isApproved ? (
            <div className="approved-panel" role="status">
              <span className="approved-icon" aria-hidden="true">
                <CheckCircle2 size={21} />
              </span>
              <div className="approved-copy">
                <span className="eyebrow">Closed loop</span>
                <strong>Approved and synced to the TMS adapter.</strong>
                <span>
                  {doc.reviewer_name ?? session.user.name} · {shortDateTime(doc.approved_at)}
                  {doc.human_edits > 0
                    ? ` · ${doc.human_edits} field ${pluralize(doc.human_edits, "edit")} logged`
                    : " · no field edits needed"}
                </span>
              </div>
              {doc.export ? (
                <div className="tms-ref">
                  <span>TMS reference</span>
                  <strong>{doc.export.tms_reference}</strong>
                </div>
              ) : null}
            </div>
          ) : null}

          {doc.extractor.fallback_used ? (
            <div className="notice notice-warn">
              <span>
                The free model pool was unavailable, so the labeled offline parser read this
                document. Review the fields closely.
              </span>
            </div>
          ) : null}

          {isProcessing ? <ProcessingPanel doc={doc} /> : null}

          {isFailed ? (
            <>
              {actionError ? (
                <div className="notice notice-error" role="alert">
                  <span>{actionError}</span>
                </div>
              ) : null}
              <FailedPanel doc={doc} busy={reprocessing} onRetry={handleReprocess} />
            </>
          ) : null}

          {!isProcessing && !isFailed ? (
            <>
              {actionError ? (
                <div className="notice notice-error notice-with-action" role="alert">
                  <span>{actionError}</span>
                </div>
              ) : null}
              {successMsg ? (
                <div className="notice notice-success" role="status">
                  <span>{successMsg}</span>
                </div>
              ) : null}

              <FlagsPanel flags={doc.flags} validation={doc.validation} />

              <FieldSections
                doc={doc}
                draft={draft}
                dirty={dirty}
                fieldErrors={fieldErrors}
                disabled={inputsDisabled}
                onChange={handleFieldChange}
              />

              {!isApproved ? (
                <div className="review-note">
                  <label htmlFor="review-note">Review note <span>optional · saved to the audit log</span></label>
                  <input
                    id="review-note"
                    className="input"
                    type="text"
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="e.g. Confirmed corrected total with carrier rate con RC-1043."
                    disabled={inputsDisabled}
                    autoComplete="off"
                  />
                </div>
              ) : null}

              <TimelinePanel steps={doc.timeline} processingMs={doc.processing_ms} />

              {!isApproved ? (
                <div className="action-bar">
                  <div className="action-state">
                    <span className="action-state-kicker">Reviewer · {session.user.name}</span>
                    <span className="action-state-line">{actionSummary}</span>
                  </div>
                  <div className="action-buttons">
                    <button
                      type="button"
                      className="btn btn-on-dark"
                      onClick={() => void handleSave()}
                      disabled={(!hasNote && dirty.size === 0) || saving || approving || !doc.can_edit}
                    >
                      {saving ? (
                        <>
                          <span className="spinner" aria-hidden="true" />
                          Saving…
                        </>
                      ) : (
                        "Save changes"
                      )}
                    </button>
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => void handleApprove()}
                      disabled={approveDisabled}
                      title={approveTitle}
                    >
                      {approving ? (
                        <>
                          <span className="spinner" aria-hidden="true" />
                          Syncing…
                        </>
                      ) : (
                        <>
                          Approve &amp; sync
                          <ArrowRight size={15} aria-hidden="true" />
                        </>
                      )}
                    </button>
                  </div>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function DocumentPage() {
  return (
    <AppShell active="inbox">
      <DocumentWorkbench />
    </AppShell>
  );
}
