import { useState, useRef } from "react";
import { uploadDenial } from "../api";
import { Spinner, ErrorBox, SectionHeader } from "./ui";
import { BrandMark } from "./BrandMark";

export default function UploadPanel({ onResult }) {
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [fileName, setFileName] = useState(null);
  const inputRef = useRef(null);

  async function handleFile(file) {
    if (!file || loading) return;
    // Windows often reports no type for PDFs when no reader is installed.
    if (file.type !== "application/pdf" && !/\.pdf$/i.test(file.name)) {
      setError("Please upload a PDF file.");
      return;
    }
    if (file.type !== "application/pdf") {
      file = new File([file], file.name, { type: "application/pdf" });
    }
    setFileName(file.name);
    setError(null);
    setLoading(true);
    try {
      const data = await uploadDenial(file);
      onResult(data);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function onDrop(e) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    handleFile(file);
  }

  return (
    <div className="panel panel--primary">
      <SectionHeader icon="📄" title="Upload Denial" subtitle="Denial letters or EOBs, as text-based PDFs up to 15 MB" />

      <div
        className={`drop-zone ${dragging ? "drop-zone--active" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        role="button"
        tabIndex={0}
        aria-label="Upload a denial PDF"
        onClick={() => !loading && inputRef.current?.click()}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === " ") && !loading) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          style={{ display: "none" }}
          onClick={(e) => e.stopPropagation()}
          onChange={(e) => {
            handleFile(e.target.files[0]);
            e.target.value = "";   // so the same file can be retried
          }}
        />
        {loading ? (
          <div className="drop-inner">
            <Spinner size={28} />
            <span>Processing denial document…</span>
          </div>
        ) : (
          <div className="drop-inner">
            <span className="drop-icon">⬆</span>
            <span className="drop-text">
              {fileName ? fileName : "Drag & drop a PDF, or click to browse"}
            </span>
            <span className="drop-sub">
              <BrandMark /> will extract all claim fields automatically
            </span>
          </div>
        )}
      </div>

      <ErrorBox message={error} />
    </div>
  );
}
