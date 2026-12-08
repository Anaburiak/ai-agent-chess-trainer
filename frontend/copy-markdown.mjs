import { readFileSync, writeFileSync } from "node:fs";

const root = new URL("./node_modules/markdown-it/", import.meta.url);
const license = readFileSync(new URL("LICENSE", root), "utf8");
const bundle = readFileSync(
  new URL("dist/browser/markdown-it.umd.min.js", root),
  "utf8",
);
writeFileSync(
  new URL("../src/web/markdown-it.js", import.meta.url),
  "/*\n" +
    license +
    "\n*/\n" +
    bundle.replace(/^\/\/# sourceMappingURL=.*$/m, "").trimEnd() +
    "\n",
);
