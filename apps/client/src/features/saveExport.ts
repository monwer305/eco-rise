// Mobile: write the export to the app's cache, open the share sheet (save to Files, AirDrop,
// email it to yourself), then remove the file: it's personal data and shouldn't linger.
import type { Schemas } from "@ecorise/api-client";
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { AppError } from "../api/errors";

export async function saveExport(data: Schemas["Export"]): Promise<void> {
  if (!(await Sharing.isAvailableAsync())) {
    throw new AppError({ kind: "bad_request", userMessage: "Saving files isn't available on this device." });
  }
  const file = new File(Paths.cache, "ecorise-export.json");
  if (file.exists) file.delete();
  file.create();
  await file.write(JSON.stringify(data, null, 2));
  try {
    await Sharing.shareAsync(file.uri, { mimeType: "application/json", UTI: "public.json", dialogTitle: "Your EcoRise data" });
  } finally {
    if (file.exists) file.delete();
  }
}
