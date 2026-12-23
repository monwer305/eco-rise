// Removes dist/ before a build, so files deleted from src/ don't linger in the output.
import { rm } from "node:fs/promises";

await rm(new URL("../dist", import.meta.url), { recursive: true, force: true });
