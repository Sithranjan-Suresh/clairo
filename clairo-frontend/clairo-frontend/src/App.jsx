import { Suspense, lazy, useEffect, useState } from "react";
import { WovenLightHero } from "@/components/ui/woven-light-hero";
import AuthScreen from "./auth/AuthScreen";
import { Spinner } from "./components/ui";
import { useAuth } from "./auth/AuthContext";
import { claimToWorkspace, getViability, updateClaim } from "./api";
import { normalizeAppealConfidence } from "./utils/appealConfidence";
import "./index.css";

// Charts and the dashboard are most of the bundle; the landing page needs neither.
const ClairoExperience = lazy(() => import("./components/ClairoExperience"));

function formatLetterText(text) {
  return (text ?? "").replace(/\\n/g, "\n");
}

export default function App() {
  const [showShader, setShowShader] = useState(false);
  const [activeTab, setActiveTab] = useState("Clairo.AI");
  const [uploadResult, setUploadResult] = useState(null);
  const [appealData, setAppealData] = useState(null);
  const [appealViability, setAppealViability] = useState(null);
  const [appealLetterText, setAppealLetterText] = useState(null);
  const { user } = useAuth();

  // Never let one user's working data linger in memory for the next sign-in.
  useEffect(() => {
    if (user) return;
    setUploadResult(null);
    setAppealData(null);
    setAppealViability(null);
    setAppealLetterText(null);
    setActiveTab("Clairo.AI");
  }, [user]);

  function resetAppealSession() {
    setAppealData(null);
    setAppealViability(null);
    setAppealLetterText(null);
  }

  function handleUploadResult(data) {
    resetAppealSession();
    setUploadResult({
      ...data,
      policy_retrieved: false,
      policy_matches_count: 0,
      appeal_generated: false,
      export_completed: false,
      appeal_confidence: null,
    });
  }

  async function handleUpdateClaim(fields) {
    // Saved on the server first: that copy is what the appeal letter is written from.
    if (uploadResult?.claim_id && !uploadResult.read_only) {
      await updateClaim(uploadResult.claim_id, fields);
    }
    setUploadResult((prev) =>
      prev ? { ...prev, structured_claim: { ...prev.structured_claim, ...fields } } : prev,
    );
  }

  function handlePolicyRetrieved(count, source) {
    setUploadResult((prev) =>
      prev
        ? {
            ...prev,
            policy_matches_count: count,
            policy_retrieved: true,
            policy_source: source ?? prev.policy_source,
          }
        : prev,
    );
  }

  function handleAppealGenerated(result, viability) {
    const letter = formatLetterText(result?.appeal_letter);
    setAppealData(result);
    setAppealViability(viability ?? null);
    setAppealLetterText(letter);
    setUploadResult((prev) =>
      prev
        ? {
            ...prev,
            appeal_generated: true,
            export_completed: false,
            appeal_confidence:
              result?.confidence_score != null
                ? normalizeAppealConfidence(result.confidence_score)
                : prev.appeal_confidence,
          }
        : prev,
    );
  }

  function handleAppealLetterChange(text) {
    const formatted = formatLetterText(text);
    setAppealLetterText(formatted);
    setAppealData((prev) => (prev ? { ...prev, appeal_letter: formatted } : prev));
  }

  async function handleLoadClaim(claim) {
    handleUploadResult(claimToWorkspace(claim));
    const latest = claim.appeals?.[0];
    setActiveTab("Appeal Letter");
    if (latest) {
      handleAppealGenerated(
        {
          appeal_letter: latest.letter_text,
          confidence_score: latest.confidence_score,
          confidence_rationale: latest.confidence_rationale,
        },
        null,
      );
      try {
        setAppealViability(
          await getViability(latest.confidence_score, claim.classification, claim.payer ?? "Unknown"),
        );
      } catch { /* the letter is still usable without the rating */ }
    }
  }

  function handleExportCompleted() {
    setUploadResult((prev) =>
      prev ? { ...prev, export_completed: true } : prev,
    );
  }

  function handleResetAppeal() {
    resetAppealSession();
    setUploadResult((prev) =>
      prev
        ? {
            ...prev,
            appeal_generated: false,
            export_completed: false,
            appeal_confidence: null,
          }
        : prev,
    );
  }

  return (
    <>
      {!showShader ? (
        <WovenLightHero onExplore={() => setShowShader(true)} />
      ) : !user ? (
        <AuthScreen />
      ) : (
        <Suspense fallback={<div className="auth-screen"><Spinner size={28} /></div>}>
        <ClairoExperience
          activeTab={activeTab}
          setActiveTab={setActiveTab}
          uploadResult={uploadResult}
          onUploadResult={handleUploadResult}
          onUpdateClaim={handleUpdateClaim}
          onPolicyRetrieved={handlePolicyRetrieved}
          appealData={appealData}
          appealViability={appealViability}
          appealLetterText={appealLetterText}
          onAppealGenerated={handleAppealGenerated}
          onAppealLetterChange={handleAppealLetterChange}
          onExportCompleted={handleExportCompleted}
          onResetAppeal={handleResetAppeal}
          onLoadClaim={handleLoadClaim}
        />
        </Suspense>
      )}
    </>
  );
}
