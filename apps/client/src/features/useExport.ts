// "Download my data": fetch the export, then save it the platform's way.
import { useMutation } from "@tanstack/react-query";
import { unwrap } from "../api/errors";
import { useApi } from "../session/SessionProvider";
import { saveExport } from "./saveExport";

export function useDownloadMyData() {
  const api = useApi();
  return useMutation({
    mutationFn: async () => {
      const data = await unwrap(api.GET("/v1/me/export"));
      await saveExport(data);
    },
  });
}
