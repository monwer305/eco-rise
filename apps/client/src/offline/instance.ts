// The app's one offline queue (see logQueue.ts), on this platform's storage (none on web).
import { LogQueue } from "./logQueue";
import { queueStorage } from "./queueStorage";

export const logQueue = new LogQueue(queueStorage);
