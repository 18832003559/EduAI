import { resolve } from "node:path";
import { readdirSync } from "node:fs";
const root = resolve(__dirname, "../../vendor/physicsos/packages");
const alias = Object.fromEntries(
  readdirSync(root)
    .filter((n) => n !== "agent-tools")
    .map((n) => [
      "@physicsos/" + n,
      resolve(root, n, "src/index.ts").replaceAll("\\", "/"),
    ]),
);
export default {
  resolve: { alias },
  server: {
    fs: { allow: [resolve(__dirname, "../..")] },
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
  build: {
    rollupOptions: {
      onwarn(warning: any, warn: any) {
        if (warning.code !== "MODULE_LEVEL_DIRECTIVE") warn(warning);
      },
      output: {
        manualChunks(id: string) {
          if (id.includes("node_modules/katex/")) return "math";
          if (id.includes("node_modules/antd/")) return "design";
        },
      },
    },
  },
};
