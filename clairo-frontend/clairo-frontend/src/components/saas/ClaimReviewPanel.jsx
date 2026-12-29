import { useEffect, useState } from "react";
import { ErrorBox, SectionHeader } from "../ui";

const FIELDS = [
  { key: "payer", label: "Payer" },
  { key: "patient_id", label: "Patient ID" },
  { key: "cpt_codes", label: "CPT Codes", isCpt: true },
  { key: "denial_reason", label: "Denial Reason" },
  { key: "service_date", label: "Service Date" },
  { key: "billed_amount", label: "Billed Amount" },
  { key: "denied_amount", label: "Denied Amount" },
];

function toFormState(claim = {}) {
  const cpt = claim.cpt_codes;
  return {
    payer: claim.payer ?? "",
    patient_id: claim.patient_id ?? "",
    cpt_codes: Array.isArray(cpt) ? cpt.join(", ") : (cpt ?? ""),
    denial_reason: claim.denial_reason ?? "",
    service_date: claim.service_date ?? "",
    billed_amount: claim.billed_amount ?? "",
    denied_amount: claim.denied_amount ?? "",
  };
}

function toStructuredClaim(form) {
  const text = (value) => String(value ?? "").trim() || null;   // null clears the field
  return {
    payer: text(form.payer),
    patient_id: text(form.patient_id),
    cpt_codes: form.cpt_codes.split(/[,\s]+/).filter(Boolean),
    denial_reason: text(form.denial_reason),
    service_date: text(form.service_date),
    billed_amount: text(form.billed_amount),
    denied_amount: text(form.denied_amount),
  };
}

export default function ClaimReviewPanel({ uploadResult, onUpdateClaim }) {
  const [form, setForm] = useState(() =>
    toFormState(uploadResult?.structured_claim),
  );
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    setForm(toFormState(uploadResult?.structured_claim));
  }, [uploadResult?.structured_claim]);

  if (!uploadResult?.structured_claim) return null;

  function handleChange(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }));
    setSaved(false);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await onUpdateClaim?.(toStructuredClaim(form));
      setSaved(true);
      window.setTimeout(() => setSaved(false), 2500);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="panel claim-review-panel">
      <SectionHeader
        icon="✎"
        title="Review Claim Details"
        subtitle="Confirm extracted fields before generating an appeal"
      />

      <form className="claim-review-form" onSubmit={handleSubmit}>
        {FIELDS.map(({ key, label }) => (
          <label key={key} className="claim-review-field">
            <span className="claim-review-field__label">{label}</span>
            <input
              className="claim-review-field__input"
              type="text"
              value={form[key]}
              onChange={(e) => handleChange(key, e.target.value)}
              placeholder="-"
            />
          </label>
        ))}

        <ErrorBox message={error} />
        <div className="btn-row claim-review-panel__actions">
          <button type="submit" className="btn-saas" disabled={saving}>
            {saving ? "Saving…" : saved ? "✓ Details Updated" : "Update Claim Details"}
          </button>
        </div>
      </form>
    </div>
  );
}
