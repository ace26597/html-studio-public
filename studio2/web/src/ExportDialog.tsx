// Export: take a page or an app out of the studio (CONTRACT.md, "Export").

import { useEffect, useState } from "react";
import { api } from "./api";
import { EXPORT_STARTS, exportWays, hasSwitch, type ExportOptions, type ExportStart, type ExportWay } from "./exportInfo";
import { errorMessage } from "./api";
import { Icon, Spinner } from "./icons";
import { Modal } from "./Modal";

export function ExportWays({ ways, href }: { ways: ExportWay[]; href: (key: ExportWay["key"]) => string }) {
  return (
    <ul className="export-ways">
      {ways.map((way) => (
        <li key={way.key} className={`export-way${way.available ? "" : " is-unavailable"}`}>
          <div className="export-way-text">
            <h3>{way.title}</h3>
            <p>{way.what}</p>
            {way.facts && <p className="export-facts">{way.facts}</p>}
            {way.notes.map((note) => (
              <p key={note} className="export-note">
                {note}
              </p>
            ))}
            {!way.available && way.reason && <p className="export-reason">Not available: {way.reason}</p>}
          </div>
          {way.available && (
            <a className="btn export-get" href={href(way.key)} download>
              <Icon name="download" size={14} /> {way.button}
            </a>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Where the exported file starts: the device's setting, light or dark (CONTRACT.md, "The light and dark switch"). */
export function ExportStartChoice({ start, onChange }: { start: ExportStart; onChange: (start: ExportStart) => void }) {
  const move = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const step = ["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const at = EXPORT_STARTS.findIndex((option) => option.value === start);
    const next = EXPORT_STARTS[(at + step + EXPORT_STARTS.length) % EXPORT_STARTS.length].value;
    onChange(next);
    (event.currentTarget.parentElement?.querySelector(`[data-start="${next}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <div className="export-start">
      <span id="export-start-label" className="export-start-label">
        Opens in
      </span>
      <div className="seg" role="radiogroup" aria-labelledby="export-start-label">
        {EXPORT_STARTS.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={start === option.value}
            tabIndex={start === option.value ? 0 : -1}
            className={`seg-item${start === option.value ? " is-on" : ""}`}
            data-start={option.value}
            onClick={() => onChange(option.value)}
            onKeyDown={move}
          >
            {option.label}
          </button>
        ))}
      </div>
      <p className="export-start-hint">{EXPORT_STARTS.find((option) => option.value === start)?.hint}</p>
    </div>
  );
}

export function ExportDialog({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const [options, setOptions] = useState<ExportOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [start, setStart] = useState<ExportStart>("auto");

  useEffect(() => {
    let live = true;
    api.exportOptions(projectId).then(
      (found) => live && setOptions(found),
      (cause) => live && setError(errorMessage(cause)),
    );
    return () => {
      live = false;
    };
  }, [projectId]);

  const href = (key: ExportWay["key"]) =>
    key === "html" ? api.exportPageUrl(projectId, start) : key === "folder" ? api.exportFolderUrl(projectId, start) : api.downloadUrl(projectId);

  return (
    <Modal title="Export" onClose={onClose} wide>
      <p className="dialog-body export-lead">
        Take this out of the studio. You get a file; nothing is published, and where it goes is up to you.
      </p>
      {error && <p className="dialog-body" role="alert">{error}</p>}
      {!options && !error && (
        <p className="dialog-body">
          <Spinner /> Looking at what the page needs…
        </p>
      )}
      {options && hasSwitch(options) && <ExportStartChoice start={start} onChange={setStart} />}
      {options && <ExportWays ways={exportWays(options)} href={href} />}
    </Modal>
  );
}
