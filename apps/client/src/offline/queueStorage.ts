// Mobile: where logs made offline wait (they're personal data: what you did, your notes). The
// queue is one file in the app's private documents folder, encrypted with AES-256-GCM; its key
// is random, made on this device, and kept in the Keychain / Keystore (expo-secure-store, this
// device only, like the refresh token). Not in expo-secure-store itself: a queue of logs with
// notes can be far bigger than a secure-store value should be (about 2 KB). A device backup can
// carry the file but not the key, so it can't be read anywhere else. Anything that can't be
// read back (a damaged file, a lost key) is removed rather than shown half-read.
import { AESEncryptionKey, AESKeySize, AESSealedData, aesDecryptAsync, aesEncryptAsync } from "expo-crypto";
import { File, Paths } from "expo-file-system";
import * as SecureStore from "expo-secure-store";

import type { QueueStorage } from "./types";

const KEY_NAME = "ecorise.log_queue_key";
const FILE_NAME = "ecorise-log-queue.bin";
const TEMP_NAME = "ecorise-log-queue.tmp";
// Ties the ciphertext to what it is: the same key can't be fooled into reading something else.
const ADDITIONAL_DATA = new TextEncoder().encode("ecorise.log-queue.v1");

const STORE_OPTIONS = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

// generate() and import() return the native key class that AESEncryptionKey extends only in
// its types; the AES functions take it as it is (expo-crypto's own documented usage).
type Key = Awaited<ReturnType<typeof AESEncryptionKey.generate>>;

async function existingKey(): Promise<Key | null> {
  const hex = await SecureStore.getItemAsync(KEY_NAME, STORE_OPTIONS);
  return hex ? AESEncryptionKey.import(hex, "hex") : null;
}

async function keyForWriting(): Promise<Key> {
  const existing = await existingKey();
  if (existing) return existing;
  const key = await AESEncryptionKey.generate(AESKeySize.AES256);
  await SecureStore.setItemAsync(KEY_NAME, await key.encoded("hex"), STORE_OPTIONS);
  return key;
}

function removeFiles(): void {
  for (const name of [FILE_NAME, TEMP_NAME]) {
    try {
      const file = new File(Paths.document, name);
      if (file.exists) file.delete();
    } catch {
      // Unreadable without its key anyway (removed first); the next write replaces it.
    }
  }
}

export const queueStorage: QueueStorage | null = {
  async read() {
    const file = new File(Paths.document, FILE_NAME);
    if (!file.exists) return null;
    try {
      const key = await existingKey();
      if (!key) throw new Error("no key");
      const sealed = AESSealedData.fromCombined(await file.bytes());
      // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment -- see Key
      const plain = await aesDecryptAsync(sealed, key, { additionalData: ADDITIONAL_DATA });
      return new TextDecoder().decode(plain);
    } catch {
      await this.clear();
      return null;
    }
  },
  async write(text) {
    const key = await keyForWriting();
    // eslint-disable-next-line @typescript-eslint/no-unsafe-class-instance-assignment -- see Key
    const sealed = await aesEncryptAsync(new TextEncoder().encode(text), key, { additionalData: ADDITIONAL_DATA });
    // Written aside, then moved over the old one: a write cut short never damages the queue.
    const temp = new File(Paths.document, TEMP_NAME);
    await temp.write(await sealed.combined());
    temp.moveSync(new File(Paths.document, FILE_NAME), { overwrite: true });
  },
  // The key goes first (crypto-shredding): once it's gone the file can't be read, even if
  // removing the file fails.
  async clear() {
    try {
      await SecureStore.deleteItemAsync(KEY_NAME, STORE_OPTIONS);
    } catch {
      // Still remove the file below.
    }
    removeFiles();
  },
};
