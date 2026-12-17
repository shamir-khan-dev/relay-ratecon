"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import { ArrowRight, FileText, Upload, X } from "lucide-react";
import {
  ApiError,
  errorMessage,
  uploadDocument,
  type DocumentDetail,
  type SampleInfo,
  type SampleManifest,
} from "@/lib/api";
import { formatBytes } from "@/lib/format";

const MAX_BYTES = 8 * 1024 * 1024;

function validateFile(file: File): string | null {
  const looksLikePdf =
    file.type === "application/pdf" ||
    file.type === "application/x-pdf" ||
    file.type === "application/octet-stream" ||
    file.name.toLowerCase().endsWith(".pdf");
  if (!looksLikePdf) return "Only PDF rate confirmations are accepted.";
  if (file.size > MAX_BYTES) return "That PDF is larger than 8 MB. Split it or attach a smaller file.";
  if (file.size === 0) return "That file is empty.";
  return null;
}

export function UploadModal({
  open,
  onClose,
  onUploaded,
}: {
  open: boolean;
  onClose: () => void;
  onUploaded: (doc: DocumentDetail) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [samples, setSamples] = useState<SampleInfo[]>([]);
  const [samplesLoaded, setSamplesLoaded] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [busyKind, setBusyKind] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;

    setFile(null);
    setError(null);
    setBusyKind(null);
    setDragActive(false);
    setSamplesLoaded(false);
    if (inputRef.current) inputRef.current.value = "";

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusTimer = window.setTimeout(() => closeRef.current?.focus(), 30);

    let alive = true;
    fetch("/samples/manifest.json", { cache: "no-store" })
      .then(async (response) => {
        if (!response.ok) throw new Error("no manifest");
        const data = (await response.json()) as SampleManifest;
        return Array.isArray(data.samples) ? data.samples : [];
      })
      .then((items) => {
        if (!alive) return;
        setSamples(items);
        setSamplesLoaded(true);
      })
      .catch(() => {
        if (!alive) return;
        setSamples([]);
        setSamplesLoaded(true);
      });

    return () => {
      alive = false;
      window.clearTimeout(focusTimer);
      document.body.style.overflow = previousOverflow;
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busyKind) onCloseRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busyKind]);

  if (!open) return null;

  const pickFile = (candidate: File | null | undefined) => {
    if (!candidate) return;
    const problem = validateFile(candidate);
    if (problem) {
      setFile(null);
      setError(problem);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    setFile(candidate);
    setError(null);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    if (busyKind) return;
    pickFile(event.dataTransfer.files?.[0]);
  };

  const failWith = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) {
      window.location.assign("/login");
      return;
    }
    setError(errorMessage(err));
    setBusyKind(null);
  };

  const startUpload = async (chosen: File, kind: string) => {
    const problem = validateFile(chosen);
    if (problem) {
      setError(problem);
      return;
    }
    setBusyKind(kind);
    setError(null);
    try {
      const doc = await uploadDocument(chosen);
      onUploaded(doc);
    } catch (err) {
      failWith(err);
    }
  };

  const uploadSample = async (sample: SampleInfo) => {
    setBusyKind(`sample:${sample.id}`);
    setError(null);
    try {
      const response = await fetch(`/samples/${encodeURIComponent(sample.file)}`, {
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Sample file is not available. Upload your own PDF instead.");
      const blob = await response.blob();
      const sampleFile = new File([blob], sample.file, { type: "application/pdf" });
      const doc = await uploadDocument(sampleFile);
      onUploaded(doc);
    } catch (err) {
      failWith(err);
    }
  };

  const anyBusy = busyKind !== null;
  const uploadingFile = busyKind === "file";

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !anyBusy) onClose();
      }}
    >
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-title"
      >
        <div className="modal-head">
          <div>
            <span className="eyebrow">New intake</span>
            <h2 id="upload-title" className="modal-title">
              Add a rate confirmation
            </h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            className="icon-btn"
            onClick={onClose}
            disabled={anyBusy}
            aria-label="Close upload dialog"
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        <div className="modal-body">
          <div
            className={`dropzone${dragActive ? " is-dragging" : ""}${anyBusy ? " is-busy" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              if (!anyBusy) setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
          >
            <span className="dropzone-icon" aria-hidden="true">
              <Upload size={20} strokeWidth={1.7} />
            </span>
            <div className="dropzone-copy">
              <p className="dropzone-title">
                {dragActive ? "Drop the PDF to add it" : "Drop a PDF here, or choose a file"}
              </p>
              <p className="dropzone-hint">
                Text-based PDF, up to 8 MB. Scanned images need OCR and are not enabled in this
                demo.
              </p>
              <label className={`btn btn-secondary btn-sm file-picker${anyBusy ? " is-disabled" : ""}`}>
                <FileText size={14} aria-hidden="true" />
                Choose PDF
                <input
                  ref={inputRef}
                  className="sr-only"
                  type="file"
                  accept="application/pdf,.pdf"
                  disabled={anyBusy}
                  onChange={(event) => pickFile(event.target.files?.[0])}
                />
              </label>
            </div>
          </div>

          {file ? (
            <div className="picked-file">
              <span className="picked-file-icon" aria-hidden="true">
                <FileText size={16} />
              </span>
              <span className="picked-file-copy">
                <strong>{file.name}</strong>
                <span>{formatBytes(file.size)} · ready to read</span>
              </span>
              <button
                type="button"
                className="icon-btn icon-btn-sm"
                onClick={() => {
                  setFile(null);
                  if (inputRef.current) inputRef.current.value = "";
                }}
                disabled={anyBusy}
                aria-label="Remove chosen file"
              >
                <X size={15} aria-hidden="true" />
              </button>
            </div>
          ) : null}

          {error ? (
            <div className="notice notice-error" role="alert">
              <span>{error}</span>
            </div>
          ) : null}

          <div className="modal-divider">
            <span>or try a sample</span>
          </div>

          <div className="sample-list">
            {!samplesLoaded ? (
              <>
                <div className="sample-skeleton" />
                <div className="sample-skeleton" />
              </>
            ) : samples.length === 0 ? (
              <p className="sample-empty">
                The sample pack is not available right now. Upload any text-based rate
                confirmation PDF.
              </p>
            ) : (
              samples.map((sample) => {
                const sampleBusy = busyKind === `sample:${sample.id}`;
                return (
                  <button
                    key={sample.id}
                    type="button"
                    className="sample-row"
                    onClick={() => uploadSample(sample)}
                    disabled={anyBusy}
                    aria-busy={sampleBusy}
                  >
                    <span className="sample-row-icon" aria-hidden="true">
                      <FileText size={17} strokeWidth={1.7} />
                    </span>
                    <span className="sample-row-copy">
                      <strong>{sample.title}</strong>
                      <span>{sample.description}</span>
                    </span>
                    <span className="sample-tag">{sample.tag}</span>
                    <span className="sample-row-action" aria-hidden="true">
                      {sampleBusy ? (
                        <span className="spinner spinner-dark" />
                      ) : (
                        <ArrowRight size={16} />
                      )}
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>

        <div className="modal-foot">
          <p className="modal-foot-note">
            Documents stay in this demo workspace. Nothing is sent to a real TMS.
          </p>
          <div className="modal-foot-actions">
            <button type="button" className="btn btn-ghost" onClick={onClose} disabled={anyBusy}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => file && startUpload(file, "file")}
              disabled={!file || anyBusy}
            >
              {uploadingFile ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  Reading document…
                </>
              ) : (
                <>
                  Read document
                  <ArrowRight size={15} aria-hidden="true" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
