// fetch with a timeout: a request that hangs becomes a TimeoutError instead of a spinner
// forever.
import { REQUEST_TIMEOUT_MS } from "../config";
import { TimeoutError } from "./errors";

export type Fetch = (request: Request) => Promise<Response>;

export function withTimeout(baseFetch: (input: Request, init?: RequestInit) => Promise<Response>, timeoutMs = REQUEST_TIMEOUT_MS): Fetch {
  return async (request) => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
    }, timeoutMs);
    try {
      return await baseFetch(request, { signal: controller.signal });
    } catch (thrown) {
      if (controller.signal.aborted) throw new TimeoutError();
      throw thrown;
    } finally {
      clearTimeout(timer);
    }
  };
}
