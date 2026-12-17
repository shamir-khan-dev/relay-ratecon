import type { DocumentStatus } from "@/lib/api";

export const STATUS_LABEL: Record<DocumentStatus, string> = {
  queued: "Queued",
  processing: "Reading",
  ready: "Ready to approve",
  needs_review: "Needs review",
  approved: "Approved",
  failed: "Extraction failed",
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  return (
    <span className={`status status-${status}`}>
      <span className="status-dot" aria-hidden="true" />
      {STATUS_LABEL[status] ?? status}
    </span>
  );
}
