#!/usr/bin/env node
import { readFileSync, writeFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const target = resolve(
  __dirname,
  "..",
  "..",
  "api-client-react",
  "src",
  "generated",
  "api.ts",
);

const original = readFileSync(target, "utf8");
const marker = "query?: UseQueryOptions<";

let out = "";
let cursor = 0;
let replacements = 0;

while (cursor < original.length) {
  const idx = original.indexOf(marker, cursor);
  if (idx === -1) {
    out += original.slice(cursor);
    break;
  }

  out += original.slice(cursor, idx);
  out += "query?: Partial<UseQueryOptions<";

  let depth = 1;
  let i = idx + marker.length;
  while (i < original.length && depth > 0) {
    const ch = original[i];
    if (ch === "<") depth += 1;
    else if (ch === ">") depth -= 1;
    if (depth === 0) break;
    out += ch;
    i += 1;
  }

  if (depth !== 0) {
    throw new Error(
      `[relax-query-options] Unbalanced angle brackets starting at offset ${idx}.`,
    );
  }

  // Expect a trailing `>;` after the closing `>` we just landed on.
  const tail = original.slice(i, i + 2);
  if (tail !== ">;") {
    throw new Error(
      `[relax-query-options] Expected '>;' after UseQueryOptions block at offset ${i}, got '${tail}'.`,
    );
  }

  out += ">>;";
  cursor = i + 2;
  replacements += 1;
}

if (replacements === 0) {
  console.error(
    "[relax-query-options] No `query?: UseQueryOptions<...>` matches found in generated api.ts.",
  );
  process.exit(1);
}

writeFileSync(target, out);
console.log(
  `[relax-query-options] Made queryKey optional in ${replacements} hook signature(s).`,
);
