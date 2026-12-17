import type { FieldValue } from "./api";

export type FieldInputType = "text" | "number" | "date" | "time";

export interface FieldDef {
  key: string;
  label: string;
  type: FieldInputType;
  critical?: boolean;
  required?: boolean;
  prefix?: string;
  suffix?: string;
  wide?: boolean;
  placeholder?: string;
  highlight?: boolean;
}

export interface FieldGroup {
  id: string;
  index: string;
  title: string;
  caption: string;
  fields: FieldDef[];
}

export const FIELD_GROUPS: FieldGroup[] = [
  {
    id: "parties",
    index: "01",
    title: "Parties & load",
    caption: "Who is on the paperwork, and which load it covers.",
    fields: [
      { key: "load_number", label: "Load number", type: "text", required: true, critical: true, placeholder: "RC-1042" },
      { key: "reference_number", label: "Reference / PO", type: "text", required: true, critical: true, placeholder: "PO-77120" },
      { key: "broker_name", label: "Broker", type: "text", required: true, placeholder: "Northline Freight" },
      { key: "broker_mc", label: "Broker MC", type: "text", required: true, prefix: "MC", placeholder: "441209" },
      { key: "carrier_name", label: "Carrier", type: "text", required: true, critical: true, placeholder: "Cascade Carrier LLC" },
      { key: "carrier_mc", label: "Carrier MC", type: "text", required: true, critical: true, prefix: "MC", placeholder: "884213" },
    ],
  },
  {
    id: "shipment",
    index: "02",
    title: "Shipment & lane",
    caption: "What is moving, from where, and on which dates.",
    fields: [
      { key: "equipment", label: "Equipment", type: "text", required: true, critical: true, placeholder: "53' Dry Van" },
      { key: "commodity", label: "Commodity", type: "text", placeholder: "Paper goods" },
      { key: "weight_lbs", label: "Weight", type: "number", required: true, suffix: "lbs", placeholder: "38000" },
      { key: "pickup_facility", label: "Pickup facility", type: "text", required: true, wide: true, placeholder: "Willamette Paper Works" },
      { key: "pickup_city", label: "Pickup city", type: "text", required: true, placeholder: "Portland" },
      { key: "pickup_state", label: "State", type: "text", required: true, placeholder: "OR" },
      { key: "pickup_date", label: "Pickup date", type: "date", required: true, critical: true, placeholder: "YYYY-MM-DD" },
      { key: "pickup_time", label: "Pickup time", type: "time", placeholder: "HH:MM" },
      { key: "delivery_facility", label: "Delivery facility", type: "text", required: true, wide: true, placeholder: "Capital City Distribution" },
      { key: "delivery_city", label: "Delivery city", type: "text", required: true, placeholder: "Sacramento" },
      { key: "delivery_state", label: "State", type: "text", required: true, placeholder: "CA" },
      { key: "delivery_date", label: "Delivery date", type: "date", required: true, critical: true, placeholder: "YYYY-MM-DD" },
      { key: "delivery_time", label: "Delivery time", type: "time", placeholder: "HH:MM" },
    ],
  },
  {
    id: "rate",
    index: "03",
    title: "Rate & terms",
    caption: "Code checks the sum. You approve the money.",
    fields: [
      { key: "linehaul_usd", label: "Linehaul", type: "number", required: true, critical: true, prefix: "$", placeholder: "2400.00" },
      { key: "fuel_surcharge_usd", label: "Fuel surcharge", type: "number", prefix: "$", placeholder: "300.00" },
      { key: "accessorials_usd", label: "Accessorials", type: "number", prefix: "$", placeholder: "0.00" },
      { key: "total_usd", label: "Total agreed", type: "number", required: true, critical: true, prefix: "$", placeholder: "2700.00", highlight: true },
      { key: "payment_terms", label: "Payment terms", type: "text", wide: true, placeholder: "Net 30" },
    ],
  },
];

export const ALL_FIELDS: FieldDef[] = FIELD_GROUPS.flatMap((group) => group.fields);

export const FIELD_BY_KEY: Record<string, FieldDef> = Object.fromEntries(
  ALL_FIELDS.map((field) => [field.key, field]),
);

export const CRITICAL_FIELD_COUNT = ALL_FIELDS.filter((field) => field.critical).length;

export function fieldToDraft(value: FieldValue | undefined): string {
  if (!value || value.value === null || value.value === undefined) return "";
  return String(value.value);
}

export function draftFromFields(fields: Record<string, FieldValue>): Record<string, string> {
  const draft: Record<string, string> = {};
  for (const field of ALL_FIELDS) {
    draft[field.key] = fieldToDraft(fields[field.key]);
  }
  return draft;
}

export function normalizeDraftValue(
  def: FieldDef,
  raw: string,
): { value: string | number | null; error?: string } {
  const trimmed = raw.trim();
  if (def.type === "number") {
    if (trimmed === "") return { value: null };
    const cleaned = trimmed
      .replace(/[$,\s]/g, "")
      .replace(/lbs?$/i, "");
    const parsed = Number(cleaned);
    if (!Number.isFinite(parsed)) return { value: null, error: "Enter a valid number." };
    return { value: parsed };
  }
  return { value: trimmed === "" ? null : trimmed };
}

export function sameDraftValue(def: FieldDef, a: string, b: string): boolean {
  if (a.trim() === b.trim()) return true;
  if (def.type === "number") {
    const left = normalizeDraftValue(def, a);
    const right = normalizeDraftValue(def, b);
    return !left.error && !right.error && left.value === right.value;
  }
  return false;
}
