// Web: download the export as ecorise-export.json (a blob: URL, revoked straight after).
import type { Schemas } from "@ecorise/api-client";

export function saveExport(data: Schemas["Export"]): Promise<void> {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "ecorise-export.json";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 1000);
  return Promise.resolve();
}

/** Web keeps no files (the download is the browser's). */
export function removeStaleExports(): void {
  // Nothing to do.
}
