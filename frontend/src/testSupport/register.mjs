// Loaded by `npm test` (node --import): the hooks that let a test import .tsx (tsxHooks.mjs).
import { register } from "node:module";

// The rider's device keeps Eastern time unless a test sets another (lib/zones.ts names a time that is not the device's).
process.env.TZ = "America/New_York";

register("./tsxHooks.mjs", import.meta.url);
