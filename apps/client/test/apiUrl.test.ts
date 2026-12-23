// Production exports refuse a gateway URL that isn't https (metro.config.js).
import { apiUrlProblem } from "../api-url";

describe("the gateway URL of a build", () => {
  it("allows anything in development", () => {
    expect(apiUrlProblem({ url: undefined, production: false, allowLocal: false })).toBeNull();
    expect(apiUrlProblem({ url: "http://192.168.1.5:8080", production: false, allowLocal: false })).toBeNull();
  });

  it("needs an https URL in production", () => {
    expect(apiUrlProblem({ url: "https://api.ecorise.example", production: true, allowLocal: false })).toBeNull();
    expect(apiUrlProblem({ url: undefined, production: true, allowLocal: false })).toMatch(/Set EXPO_PUBLIC_API_URL/);
    expect(apiUrlProblem({ url: "not a url", production: true, allowLocal: false })).toMatch(/isn't a URL/);
    expect(apiUrlProblem({ url: "http://api.ecorise.example", production: true, allowLocal: false })).toMatch(/must be https/);
  });

  it("allows http://localhost only for a local test build that asks for it", () => {
    expect(apiUrlProblem({ url: "http://localhost:8080", production: true, allowLocal: false })).toMatch(/must be https/);
    expect(apiUrlProblem({ url: "http://localhost:8080", production: true, allowLocal: true })).toBeNull();
    expect(apiUrlProblem({ url: "http://127.0.0.1:8080", production: true, allowLocal: true })).toBeNull();
    expect(apiUrlProblem({ url: "http://evil.example", production: true, allowLocal: true })).toMatch(/must be https/);
  });
});
