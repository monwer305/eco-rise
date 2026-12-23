// The mobile queue storage: encrypted in an app-private file, its key in the secure store (this
// device only), written aside then moved over, and removed when it can't be read back.
import * as SecureStore from "expo-secure-store";
import { queueStorage } from "../src/offline/queueStorage";

const mockFiles = new Map<string, Uint8Array>();
const mockSecure = new Map<string, string>();
const mockGenerated: number[] = [];
const mockOrder: string[] = [];
let mockFailDelete = false;

jest.mock("expo-secure-store", () => ({
  AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: "afterFirstUnlockThisDeviceOnly",
  getItemAsync: jest.fn((name: string) => Promise.resolve(mockSecure.get(name) ?? null)),
  setItemAsync: jest.fn((name: string, value: string) => {
    mockSecure.set(name, value);
    return Promise.resolve();
  }),
  deleteItemAsync: jest.fn((name: string) => {
    mockOrder.push("key");
    mockSecure.delete(name);
    return Promise.resolve();
  }),
}));

jest.mock("expo-file-system", () => {
  class File {
    path: string;
    constructor(dir: string, name: string) {
      this.path = `${dir}/${name}`;
    }
    get exists() {
      return mockFiles.has(this.path);
    }
    bytes() {
      const bytes = mockFiles.get(this.path);
      return bytes ? Promise.resolve(bytes) : Promise.reject(new Error("missing"));
    }
    write(bytes: Uint8Array) {
      mockFiles.set(this.path, bytes);
      return Promise.resolve();
    }
    moveSync(to: File, options: { overwrite?: boolean }) {
      if (to.exists && !options.overwrite) throw new Error("exists");
      const bytes = mockFiles.get(this.path);
      if (!bytes) throw new Error("missing");
      mockFiles.set(to.path, bytes);
      mockFiles.delete(this.path);
      this.path = to.path;
    }
    delete() {
      mockOrder.push("file");
      if (mockFailDelete) throw new Error("busy");
      mockFiles.delete(this.path);
    }
  }
  return { File, Paths: { document: "doc" } };
});

// A stand-in for AES-GCM that behaves like it where it matters here: the wrong key or the
// wrong additional data fails to decrypt, and the bytes don't contain the plaintext.
jest.mock("expo-crypto", () => {
  class Key {
    readonly hex: string;
    constructor(value: string) {
      this.hex = value;
    }
    static generate(size: number) {
      mockGenerated.push(size);
      return Promise.resolve(new Key("k1"));
    }
    static import(hex: string) {
      return Promise.resolve(new Key(hex));
    }
    encoded() {
      return Promise.resolve(this.hex);
    }
  }
  const header = (key: Key, aad: Uint8Array) => `${key.hex}|${Array.from(aad).join(",")}|`;
  class Sealed {
    readonly bytes: Uint8Array;
    constructor(value: Uint8Array) {
      this.bytes = value;
    }
    static fromCombined(bytes: Uint8Array) {
      return new Sealed(bytes);
    }
    combined() {
      return Promise.resolve(this.bytes);
    }
  }
  return {
    AESKeySize: { AES128: 128, AES192: 192, AES256: 256 },
    AESEncryptionKey: Key,
    AESSealedData: Sealed,
    aesEncryptAsync: (plain: Uint8Array, key: Key, options: { additionalData: Uint8Array }) => {
      const prefix = new TextEncoder().encode(header(key, options.additionalData));
      const body = plain.map((byte) => byte ^ 0x5a);
      return Promise.resolve(new Sealed(new Uint8Array([...prefix, ...body])));
    },
    aesDecryptAsync: (sealed: Sealed, key: Key, options: { additionalData: Uint8Array }) => {
      const prefix = new TextEncoder().encode(header(key, options.additionalData));
      const head = sealed.bytes.slice(0, prefix.length);
      if (head.some((byte, index) => byte !== prefix[index])) return Promise.reject(new Error("authentication failed"));
      return Promise.resolve(sealed.bytes.slice(prefix.length).map((byte) => byte ^ 0x5a));
    },
  };
});

const storage = queueStorage;
if (!storage) throw new Error("the mobile queue storage should exist");

beforeEach(() => {
  mockFiles.clear();
  mockSecure.clear();
  mockGenerated.length = 0;
  mockOrder.length = 0;
  mockFailDelete = false;
});

describe("the queue storage on mobile", () => {
  it("round-trips the queue, encrypted: the file never holds the plain text", async () => {
    await storage.write('{"notes":"To the market"}');
    const file = mockFiles.get("doc/ecorise-log-queue.bin");
    expect(file).toBeDefined();
    expect(new TextDecoder().decode(file)).not.toContain("To the market");
    expect(mockFiles.has("doc/ecorise-log-queue.tmp")).toBe(false);
    expect(await storage.read()).toBe('{"notes":"To the market"}');
  });

  it("keeps the key in the secure store, this device only", async () => {
    await storage.write("{}");
    expect(SecureStore.setItemAsync).toHaveBeenCalledWith("ecorise.log_queue_key", "k1", { keychainAccessible: "afterFirstUnlockThisDeviceOnly" });
    expect(mockGenerated).toEqual([256]);
  });

  it("nothing stored reads as nothing", async () => {
    expect(await storage.read()).toBeNull();
  });

  it("a file it can't read (lost or other key, damaged) is removed with its key", async () => {
    await storage.write("{}");
    mockSecure.set("ecorise.log_queue_key", "another");
    expect(await storage.read()).toBeNull();
    expect(mockFiles.size).toBe(0);
    expect(mockSecure.size).toBe(0);
    await storage.write("{}");
    mockSecure.clear();
    expect(await storage.read()).toBeNull();
    expect(mockFiles.size).toBe(0);
  });

  it("clear removes the key first, then the file", async () => {
    await storage.write("{}");
    mockOrder.length = 0;
    await storage.clear();
    expect(mockOrder).toEqual(["key", "file"]);
    expect(mockFiles.size).toBe(0);
    expect(mockSecure.size).toBe(0);
  });

  it("a file that can't be removed is still unreadable: its key is gone", async () => {
    await storage.write("{}");
    mockFailDelete = true;
    await expect(storage.clear()).resolves.toBeUndefined();
    expect(mockSecure.size).toBe(0);
    expect(mockFiles.size).toBe(1);
    mockFailDelete = false;
    expect(await storage.read()).toBeNull();
  });
});
