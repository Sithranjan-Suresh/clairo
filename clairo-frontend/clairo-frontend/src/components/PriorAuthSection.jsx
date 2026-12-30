import PriorAuthPanel from "./PriorAuthPanel";

export default function PriorAuthSection({ uploadResult, onGoToIntake }) {
  return (
    <div className="section-stack section-fade">
      <PriorAuthPanel
        uploadResult={uploadResult}
        onGoToIntake={onGoToIntake}
      />
    </div>
  );
}
