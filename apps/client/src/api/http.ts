// fetch with a timeout: a request that hangs becomes a TimeoutError instead of a spinner
// forever. The deadline covers the whole exchange, body included, so a response that stalls
// halfway (a large export on a weak connection) times out too.
import { REQUEST_TIMEOUT_MS } from "../config";
import { TimeoutError } from "./errors";

export type Fetch = (request: Request) => Promise<Response>;

/** Statuses whose responses can't carry a body (the Response constructor refuses one). */
const NO_BODY = new Set([204, 205, 304]);

export function withTimeout(baseFetch: (input: Request, init?: RequestInit) => Promise<Response>, timeoutMs = REQUEST_TIMEOUT_MS): Fetch {
  return async (request) => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
    }, timeoutMs);
    try {
      const response = await baseFetch(request, { signal: controller.signal });
      // Read the body before the deadline (aborting the signal also aborts the body read).
      const body = NO_BODY.has(response.status) ? null : await response.arrayBuffer();
      return new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
    } catch (thrown) {
      if (controller.signal.aborted) throw new TimeoutError();
      throw thrown;
    } finally {
      clearTimeout(timer);
    }
  };
}
