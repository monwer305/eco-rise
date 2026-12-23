// Mobile: write the export to the app's cache, open the share sheet (save to Files, AirDrop,
// email it to yourself), then remove the file: it's personal data and shouldn't linger. Each
// export goes in its own randomly named folder (the file keeps a readable name for the share
// sheet), and anything left by an earlier run that was killed mid-share is removed at launch.
import type { Schemas } from "@ecorise/api-client";
import { randomUUID } from "expo-crypto";
import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { AppError } from "../api/errors";

const EXPORTS = "exports";

export async function saveExport(data: Schemas["Export"]): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) {
    throw new AppError({ kind: "bad_request", userMessage: "Saving files isn't available on this device." });
  }
  const folder = new Directory(Paths.cache, EXPORTS, randomUUID());
  folder.create({ intermediates: true });
  try {
    const file = new File(folder, "ecorise-export.json");
    file.create();
    await file.write(JSON.stringify(data, null, 2));
    await Sharing.shareAsync(file.uri, { mimeType: "application/json", UTI: "public.json", dialogTitle: "Your EcoRise data" });
  } finally {
    if (folder.exists) folder.delete();
  }
}

/** At launch: remove exports an earlier run didn't get to delete. Never fails the launch. */
export function removeStaleExports(): void {
  try {
    const folder = new Directory(Paths.cache, EXPORTS);
    if (folder.exists) folder.delete();
  } catch {
    // The cache is the system's to clear too; nothing to tell the person.
  }
}
