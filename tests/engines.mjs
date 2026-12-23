import { build } from "esbuild";
import { resolve } from "node:path";
import { readdirSync } from "node:fs";
const root = resolve("vendor/physicsos/packages");
const alias = Object.fromEntries(
  readdirSync(root)
    .filter((n) => n !== "agent-tools")
    .map((n) => ["@physicsos/" + n, resolve(root, n, "src/index.ts")]),
);
const b = await build({
  entryPoints: ["packages/physics_adapter/catalog.js"],
  bundle: true,
  format: "esm",
  platform: "browser",
  alias,
  write: false,
});
const { catalog, engines, run, buildScene } = await import(
  "data:text/javascript;base64," +
    Buffer.from(b.outputFiles[0].contents).toString("base64")
);
const ids = new Set();
for (const e of catalog)
  try {
    const scene = buildScene(e),
      r = run(scene);
    ids.add(r.engineId);
    if (process.argv[2] === e.id)
      console.log(
        JSON.stringify(scene).slice(0, 1250),
        Object.keys(r.simulation),
        JSON.stringify(r.simulation).slice(0, 1100),
      );
  } catch (err) {
    console.log(e.id, err.message);
    process.exitCode = 1;
  }
if (engines.some((id) => !ids.has(id)) || ids.size !== 22)
  throw Error("incomplete engine coverage");
console.log(catalog.length, ids.size);
