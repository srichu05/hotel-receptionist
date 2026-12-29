// Generates frontend/config.js from process.env.API_BASE_URL during Vercel/CI builds.
// Run locally only if you want to override the default localhost config:
//   API_BASE_URL=https://api.example.com node scripts/build-config.js

const fs = require("fs");
const path = require("path");

const rawApiUrl = (process.env.API_BASE_URL || "").trim().replace(/\/+$/, "");

if (process.env.VERCEL && !rawApiUrl) {
  console.warn(
    "[build-config] Warning: API_BASE_URL is not set in Vercel environment variables. " +
      "Defaulting to same-origin requests ('')."
  );
}

const config = {
  API_BASE_URL: rawApiUrl,
  HOTEL_NAME: process.env.HOTEL_NAME || "The Aurelia Grand, Bengaluru",
};

const output = `// Auto-generated at build time by scripts/build-config.js\nwindow.APP_CONFIG = ${JSON.stringify(
  config,
  null,
  2
)};\n`;

const targetPath = path.resolve(__dirname, "..", "config.js");
fs.writeFileSync(targetPath, output, "utf8");
console.log(`[build-config] Wrote ${targetPath} (API_BASE_URL=${rawApiUrl || "<same-origin>"})`);
