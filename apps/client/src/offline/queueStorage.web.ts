// Web: no offline queue. A browser tab is shared and short-lived; a log made offline fails
// kindly instead, with what was entered kept on screen.
import type { QueueStorage } from "./types";

export const queueStorage: QueueStorage | null = null;
