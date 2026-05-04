"use strict";

const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
for (const name of ["package-lock.json", "yarn.lock"]) {
  const p = path.join(root, name);
  try {
    if (fs.existsSync(p)) fs.unlinkSync(p);
  } catch {
    /* ignore */
  }
}

const ua = process.env.npm_config_user_agent ?? "";
if (!ua.includes("pnpm")) {
  console.error("Use pnpm instead");
  process.exit(1);
}
