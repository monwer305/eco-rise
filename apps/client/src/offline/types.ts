/** The queue's text, kept somewhere only this app on this device can read. */
export interface QueueStorage {
  read(): Promise<string | null>;
  write(text: string): Promise<void>;
  clear(): Promise<void>;
}
