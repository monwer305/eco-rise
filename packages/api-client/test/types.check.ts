// Compile-time checks, run by `pnpm typecheck` (never executed). Each `@ts-expect-error` line
// must fail to compile: if the generated types ever stop catching the mistake, tsc reports the
// directive as unused and the typecheck fails.
import { createApiClient, type LoggedSubmission, type Schemas } from "../src/index.js";

/** Marks values as used without the `void` operator. */
function use(...values: unknown[]): unknown[] {
  return values;
}

const client = createApiClient({ baseUrl: "http://gateway.test" });
const activityId = "6f1c1b7e-2a4b-4c55-9d8e-1f2a3b4c5d6e";

export async function typeChecks(): Promise<void> {
  // A correct call compiles, and its data is the spec's LoggedSubmission.
  const ok = await client.POST("/v1/activities/log", {
    params: { header: { "Idempotency-Key": "k" } },
    body: { activity_id: activityId, notes: "by bike" },
  });
  const submission: LoggedSubmission | undefined = ok.data;
  const others: number | null | undefined = submission?.together?.others;
  use(others);

  // Optional fields with a server default (notes, proof_url, attributes) can be left out.
  await client.POST("/v1/activities/log", { body: { activity_id: activityId } });

  // A wrong body field.
  // @ts-expect-error activity_idd is not a LogRequest field
  await client.POST("/v1/activities/log", { body: { activity_idd: activityId } });

  // A missing required field.
  // @ts-expect-error LogRequest needs activity_id
  await client.POST("/v1/activities/log", { body: { notes: "no id" } });

  // A wrong field type.
  // @ts-expect-error email and password are strings
  await client.POST("/v1/auth/login", { body: { email: "a@b.c", password: 1234 } });

  // A path that is not in the spec.
  // @ts-expect-error /v1/activities/logs does not exist
  await client.POST("/v1/activities/logs", { body: { activity_id: activityId } });

  // A method the path doesn't have.
  // @ts-expect-error /v1/activities/log is POST only
  await client.GET("/v1/activities/log");

  // A missing path parameter.
  // @ts-expect-error activity_id is required in the path
  await client.GET("/v1/activities/{activity_id}", { params: { path: {} } });

  // A query value outside the spec's enum.
  // @ts-expect-error Period is today | week | month | all
  await client.GET("/v1/community/impact", { params: { query: { period: "yesterday" } } });

  // The error is the spec's ErrorResponse, not any.
  const failed = await client.GET("/v1/users/me");
  const code: string | undefined = failed.error?.error.code;
  use(code);
  // @ts-expect-error ErrorResponse has no top-level code
  use(failed.error?.code);

  // Responses can't be hand-written loosely: a missing required field fails.
  // @ts-expect-error TokenPair needs token_type
  const tokens: Schemas["TokenPair"] = { access_token: "a" };
  use(tokens);
}
