"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, Check } from "lucide-react";
import { BrandCore } from "@/components/Brand";
import { errorMessage, getMe, loginDemo } from "@/lib/api";

const FLOW_STEPS = [
  { n: "01", title: "Upload", copy: "Drop in the signed rate confirmation. No template needed." },
  { n: "02", title: "Read + check", copy: "24 fields with page quotes. Math and load record checked by code." },
  { n: "03", title: "Human review", copy: "Blocking issues stop sync. Warnings ask for a second look." },
  { n: "04", title: "Sync", copy: "One approval, one idempotent export to the TMS adapter." },
];

export default function LoginPage() {
  const router = useRouter();
  const [checking, setChecking] = useState(true);
  const [entering, setEntering] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    getMe()
      .then(() => {
        if (alive) {
          router.replace("/");
        }
      })
      .catch(() => {
        if (alive) setChecking(false);
      });
    return () => {
      alive = false;
    };
  }, [router]);

  const enterDesk = async () => {
    if (entering || checking) return;
    setEntering(true);
    setError(null);
    try {
      await loginDemo();
      router.replace("/");
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setEntering(false);
    }
  };

  return (
    <div className="login-shell">
      <section className="login-left">
        <div className="login-top">
          <BrandCore />
          <span className="login-edition">Field deployment · 01</span>
        </div>

        <div className="login-hero">
          <span className="login-eyebrow">
            <span className="eyebrow-bar" aria-hidden="true" />
            Freight intake, human approved
          </span>
          <h1 className="login-title">
            Freight paperwork,
            <br />
            <em>checked</em> before it
            <br />
            hits the TMS.
          </h1>
          <p className="login-lede">
            Relay reads signed rate confirmations, checks the math and the load record, and puts
            one clear review in front of your team. The judgment stays with a person.
          </p>
        </div>

        <div className="login-flow" aria-label="How Relay works">
          {FLOW_STEPS.map((step) => (
            <div className="login-flow-step" key={step.n}>
              <span className="login-flow-num">{step.n}</span>
              <strong>{step.title}</strong>
              <p>{step.copy}</p>
            </div>
          ))}
        </div>

        <div className="login-foot">
          <span>Northline Freight · demo workspace</span>
          <span>Free local model pool</span>
          <span>Deterministic checks</span>
        </div>
      </section>

      <section className="login-right">
        <div className="login-right-inner">
          <div className="specimen-wrap">
            <div className="specimen" aria-hidden="true">
              <div className="specimen-top">
                <span>Rate confirmation</span>
                <span>Original · page 1 / 1</span>
              </div>
              <div className="specimen-rule" />
              <div className="specimen-row">
                <div>
                  <span className="specimen-label">Load no.</span>
                  <strong>RC-1042</strong>
                </div>
                <div>
                  <span className="specimen-label">Reference / PO</span>
                  <strong>PO-77120</strong>
                </div>
                <div>
                  <span className="specimen-label">Equipment</span>
                  <strong>53&apos; Dry Van</strong>
                </div>
              </div>
              <div className="specimen-lane">
                <div>
                  <span className="specimen-label">Pickup</span>
                  <strong>Portland, OR</strong>
                  <small>Dec 18 · 08:00</small>
                </div>
                <span className="specimen-arrow">
                  <ArrowRight size={18} />
                </span>
                <div>
                  <span className="specimen-label">Delivery</span>
                  <strong>Sacramento, CA</strong>
                  <small>Dec 19 · 14:00</small>
                </div>
              </div>
              <div className="specimen-charges">
                <div>
                  <span>Linehaul</span>
                  <span>$2,400.00</span>
                </div>
                <div>
                  <span>Fuel surcharge</span>
                  <span>$300.00</span>
                </div>
                <div className="specimen-total">
                  <span>Total agreed</span>
                  <span>$2,700.00</span>
                </div>
              </div>
              <div className="specimen-foot">
                <span>Cascade Carrier LLC · MC 884213</span>
                <span>38,000 lb · Net 30</span>
              </div>
              <span className="specimen-stamp">
                <Check size={13} strokeWidth={2.4} aria-hidden="true" />
                Checked
              </span>
            </div>
            <span className="specimen-caption">Specimen · clean rate con, ready for one-click approval</span>
          </div>

          <div className="login-access">
            <div className="login-access-head">
              <span className="eyebrow">Sandbox access</span>
              <span className="free-chip">
                <span className="pulse-dot" aria-hidden="true" />
                Free pool
              </span>
            </div>
            <h2>Step onto the Northline Freight desk.</h2>
            <p>
              Sign in as <strong>Dana Okafor</strong>, operations lead. Upload a rate
              confirmation or start from a sample, resolve an exception, and sync it to the fake
              TMS.
            </p>

            {error ? (
              <div className="notice notice-error" role="alert">
                <span>{error}</span>
              </div>
            ) : null}

            <button
              type="button"
              className="btn btn-primary btn-lg login-btn"
              onClick={enterDesk}
              disabled={entering || checking}
            >
              {entering ? (
                <>
                  <span className="spinner" aria-hidden="true" />
                  Opening the desk…
                </>
              ) : (
                <>
                  {checking ? "Checking session…" : "Enter demo workspace"}
                  {!checking ? <ArrowRight size={17} aria-hidden="true" /> : null}
                </>
              )}
            </button>

            <div className="login-meta">
              <span>No signup</span>
              <span>No real customer data</span>
              <span>No real TMS writes</span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
