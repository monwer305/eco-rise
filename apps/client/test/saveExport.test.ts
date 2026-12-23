// The mobile export file: a random folder per export, removed after sharing, stale ones removed
// at launch.
import * as Sharing from "expo-sharing";
import { removeStaleExports, saveExport } from "../src/features/saveExport";

jest.mock("expo-crypto", () => {
  let n = 0;
  return {
    randomUUID: () => {
      n += 1;
      return `random-${String(n)}`;
    },
  };
});

jest.mock("expo-sharing", () => ({
  isAvailableAsync: jest.fn(() => Promise.resolve(true)),
  shareAsync: jest.fn(() => Promise.resolve()),
}));

jest.mock("expo-file-system", () => {
  const paths = new Set<string>();
  const written = new Map<string, string>();
  class Directory {
    readonly path: string;
    constructor(...parts: (string | Directory)[]) {
      this.path = parts.map((part) => (typeof part === "string" ? part : part.path)).join("/");
    }
    get exists() {
      return [...paths].some((path) => path === this.path || path.startsWith(`${this.path}/`));
    }
    create() {
      paths.add(this.path);
    }
    delete() {
      for (const path of [...paths]) if (path === this.path || path.startsWith(`${this.path}/`)) paths.delete(path);
    }
  }
  class File extends Directory {
    get uri() {
      return `file:///${this.path}`;
    }
    write(content: string) {
      written.set(this.path, content);
      return Promise.resolve();
    }
  }
  return { Directory, File, Paths: { cache: new Directory("cache") }, mockState: { paths, written } };
});

const fs = jest.requireMock<{ mockState: { paths: Set<string>; written: Map<string, string> } }>("expo-file-system").mockState;

const data = { user: { id: "u" } } as unknown as Parameters<typeof saveExport>[0];

beforeEach(() => {
  fs.paths.clear();
  fs.written.clear();
  jest.clearAllMocks();
});

describe("saving the export on mobile", () => {
  it("writes to a random folder, shares it with a readable name, then deletes it", async () => {
    let existedWhileSharing = false;
    jest.mocked(Sharing.shareAsync).mockImplementationOnce(() => {
      existedWhileSharing = fs.paths.has("cache/exports/random-1/ecorise-export.json");
      return Promise.resolve();
    });
    await saveExport(data);
    expect(existedWhileSharing).toBe(true);
    expect(Sharing.shareAsync).toHaveBeenCalledWith("file:///cache/exports/random-1/ecorise-export.json", expect.objectContaining({ mimeType: "application/json" }));
    expect(JSON.parse(fs.written.get("cache/exports/random-1/ecorise-export.json") ?? "null")).toEqual(data);
    expect(fs.paths.size).toBe(0);
  });

  it("deletes the file even when sharing fails", async () => {
    jest.mocked(Sharing.shareAsync).mockRejectedValueOnce(new Error("cancelled"));
    await expect(saveExport(data)).rejects.toThrow("cancelled");
    expect(fs.paths.size).toBe(0);
  });

  it("removes exports left by an earlier run at launch", () => {
    fs.paths.add("cache/exports/old/ecorise-export.json");
    fs.paths.add("cache/other.json");
    removeStaleExports();
    expect([...fs.paths]).toEqual(["cache/other.json"]);
  });
});
