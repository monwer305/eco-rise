// A fetch double: records every Request and answers with the next queued Response.
export interface MockFetch {
  fetch: (input: Request) => Promise<Response>;
  requests: Request[];
  /** The only request made; fails the test if there were none or several. */
  only(): Request;
}

export function mockFetch(...answers: Response[]): MockFetch {
  const requests: Request[] = [];
  const queue = [...answers];
  return {
    requests,
    fetch: (input: Request) => {
      requests.push(input);
      const answer = queue.shift() ?? json(200, {});
      return Promise.resolve(answer);
    },
    only() {
      if (requests.length !== 1) throw new Error(`expected one request, got ${String(requests.length)}`);
      const [request] = requests;
      if (!request) throw new Error("no request");
      return request;
    },
  };
}

export function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

export function apiError(status: number, code: string, message: string, headers: Record<string, string> = {}): Response {
  return json(status, { error: { code, message } }, headers);
}

export const BASE = "http://gateway.test";
export const ACTIVITY_ID = "6f1c1b7e-2a4b-4c55-9d8e-1f2a3b4c5d6e";
