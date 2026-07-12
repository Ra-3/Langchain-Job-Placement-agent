import { useEffect, useRef } from "react";
import { Brain, History, Trash2, X } from "lucide-react";

export default function MemoryChoiceDialog({ fileName, onCancel, onClear, onKeep }) {
  const dialogRef = useRef(null);

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialogRef.current?.focus();

    const handleKeyDown = (event) => {
      if (event.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onCancel]);

  return (
    <div
      className="memory-dialog-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onCancel();
      }}
    >
      <section
        ref={dialogRef}
        className="memory-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="memory-dialog-title"
        aria-describedby="memory-dialog-description"
        tabIndex={-1}
      >
        <button
          className="icon-button ghost memory-dialog-close"
          type="button"
          onClick={onCancel}
          aria-label="Cancel PDF upload"
        >
          <X size={18} />
        </button>

        <span className="memory-dialog-icon" aria-hidden="true">
          <Brain size={24} />
        </span>
        <h2 id="memory-dialog-title">Clear session memory?</h2>
        <p id="memory-dialog-description">
          You’re uploading <strong>{fileName}</strong>. Choose what the agent should remember
          before it reads this PDF.
        </p>

        <div className="memory-dialog-options">
          <div>
            <Trash2 size={18} aria-hidden="true" />
            <span>
              <strong>Start fresh</strong>
              Forget the current role, location, jobs, and agent chat context.
            </span>
          </div>
          <div>
            <History size={18} aria-hidden="true" />
            <span>
              <strong>Keep context</strong>
              Retain previous facts and jobs so the new resume can use them.
            </span>
          </div>
        </div>

        <p className="memory-dialog-note">
          Clearing memory does not hide messages already shown on this screen.
        </p>

        <div className="memory-dialog-actions">
          <button className="button ghost" type="button" onClick={onCancel}>
            Cancel
          </button>
          <button className="button secondary" type="button" onClick={onKeep}>
            Keep previous context
          </button>
          <button className="button memory-dialog-clear" type="button" onClick={onClear}>
            Clear memory &amp; upload
          </button>
        </div>
      </section>
    </div>
  );
}
