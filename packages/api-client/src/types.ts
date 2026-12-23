// Handy names for the spec's component schemas. Every type here is an alias of the generated
// schema.ts: never hand-write a request or response shape (docs/frontend-guidelines.md).
import type { components, operations, paths } from "./schema.js";

export type { components, operations, paths };

/** Every component schema of the gateway's openapi.json, by name: `Schemas["Activity"]`. */
export type Schemas = components["schemas"];

// Errors
export type ErrorResponse = Schemas["ErrorResponse"];
export type ErrorDetail = Schemas["ErrorDetail"];
export type FieldError = Schemas["FieldError"];

// Auth and sessions
export type LoginRequest = Schemas["LoginRequest"];
export type RegisterRequest = Schemas["RegisterRequest"];
export type RefreshRequest = Schemas["RefreshRequest"];
export type LogoutRequest = Schemas["LogoutRequest"];
export type TokenPair = Schemas["TokenPair"];
export type Message = Schemas["Message"];

// People
export type User = Schemas["User"];
export type UserPage = Schemas["UserPage"];
export type UserRole = Schemas["UserRole"];
export type MyProfile = Schemas["MyProfile"];
export type ProfileUpdate = Schemas["ProfileUpdate"];
export type UserSettings = Schemas["UserSettings"];
export type UserSettingsPatch = Schemas["UserSettingsPatch"];
export type Visibility = Schemas["Visibility"];
export type AccountDeletionRequest = Schemas["AccountDeletionRequest"];

// Activities and logs
export type Activity = Schemas["Activity"];
export type ActivityPage = Schemas["ActivityPage"];
export type LogRequest = Schemas["LogRequest"];
export type LoggedSubmission = Schemas["LoggedSubmission"];
export type Submission = Schemas["Submission"];
export type SubmissionPage = Schemas["SubmissionPage"];
export type MyStats = Schemas["MyStats"];

// Community and leaderboard
export type Period = Schemas["Period"];
export type Together = Schemas["Together"];
export type ActivityTogether = Schemas["ActivityTogether"];
export type ActivityTogetherPage = Schemas["ActivityTogetherPage"];
export type LeaderboardEntry = Schemas["LeaderboardEntry"];
export type LeaderboardPage = Schemas["LeaderboardPage"];
export type MyRank = Schemas["MyRank"];

// Gateway aggregates
export type Summary = Schemas["Summary"];
export type Export = Schemas["Export"];
