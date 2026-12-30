// ─────────────────────────────────────────
// Shared lightweight UI components
// ─────────────────────────────────────────

export function Spinner({ size = 20 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.5}
      className="spin"
    >
      <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83" />
    </svg>
  );
}

export function ErrorBox({ message }) {
  if (!message) return null;
  return (
    <div className="error-box">
      <span className="error-icon">⚠</span>
      <span>{message}</span>
    </div>
  );
}

export function Badge({ level }) {
  const map = {
    HIGH: "badge-high",
    MEDIUM: "badge-medium",
    LOW: "badge-low",
    high: "badge-high",
    medium: "badge-medium",
    low: "badge-low",
  };
  return <span className={`badge ${map[level] || "badge-low"}`}>{level ?? "-"}</span>;
}

export function ConfidenceMeter({ score }) {
  const pct = Math.min(100, Math.max(0, score ?? 0));
  const band = pct >= 70 ? "high" : pct >= 40 ? "mid" : pct >= 1 ? "low" : "info";
  return (
    <div className="conf-meter" data-score={band}>
      <div className="conf-bar-bg">
        <div className="conf-bar-fill" style={{ width: `${pct}%` }} />
      </div>
      <span className="conf-label">{pct}%</span>
    </div>
  );
}

export function SectionHeader({ icon, title, subtitle }) {
  return (
    <div className="section-header">
      <span className="section-icon">{icon}</span>
      <div>
        <h2 className="section-title font-ui">{title}</h2>
        {subtitle && <p className="section-sub font-body">{subtitle}</p>}
      </div>
    </div>
  );
}

// Like ConfidenceMeter but with the colors the other way round: high risk is red.
function getRiskBand(riskLevel) {
  const level = String(riskLevel || "").toLowerCase();

  if (level.includes("high") || level.includes("red")) {
    return "high";
  }

  if (level.includes("medium") || level.includes("yellow") || level.includes("mid")) {
    return "medium";
  }

  if (level.includes("low") || level.includes("green")) {
    return "low";
  }

  return "unknown";
}

const RISK_LABEL_COLORS = {
  high: "#fca5a5",
  medium: "#fcd34d",
  low: "#6ee7b7",
  unknown: "var(--text)",
};

const RISK_BAR_COLORS = {
  high: "var(--color-high)",
  medium: "var(--color-medium)",
  low: "var(--color-low)",
  unknown: "var(--color-info)",
};

const RISK_GLOW_COLORS = {
  high: "var(--glow-high)",
  medium: "var(--glow-medium)",
  low: "var(--glow-low)",
  unknown: "var(--glow-info)",
};

export function RiskScoreMeter({ score, riskLevel }) {
  const pct = Math.min(100, Math.max(0, Math.round(score ?? 0)));
  const band = getRiskBand(riskLevel);

  return (
    <div className="conf-meter">
      <div className="conf-bar-bg">
        <div
          className="conf-bar-fill"
          style={{
            width: `${pct}%`,
            background: RISK_BAR_COLORS[band],
            boxShadow: `0 0 6px ${RISK_GLOW_COLORS[band]}`,
          }}
        />
      </div>
      <span
        className="conf-label"
        style={{ color: RISK_LABEL_COLORS[band], fontWeight: 600 }}
      >
        {pct}%
      </span>
    </div>
  );
}
