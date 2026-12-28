#!/usr/bin/env node
// setup-config.js — Writes OpenVoiceUI's .env for the npm CLI and Pinokio installers.
// Reads the answers from PINOKIO_* environment variables (set by cli/index.js and install.js).
//
// Only .env is written, with rights 600. An existing .env is kept: only names that
// are not in it yet are added, and nothing the person wrote is changed.

const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const ENV_PATH = path.resolve(".env");

// Defaults shown as a ready example: Z.AI GLM (Anthropic-compatible endpoint).
const ZAI_MODEL_URL = "https://api.z.ai/api/anthropic";
const ZAI_MODEL_NAME = "glm-5.3-flash";

// A variable that is not set at all gets the fallback. A variable set to an
// empty string stays empty (the wizard lets the person leave it blank).
function getValue(name, fallback = "") {
  const raw = process.env["PINOKIO_" + name];
  if (raw === undefined) return fallback;
  const v = String(raw).trim();
  if (v === "undefined" || v === "null" || v.startsWith("{{")) return fallback;
  return v;
}

const PORT = getValue("PORT", "5001") || "5001";
const MODEL_URL = getValue("AGENT_MODEL_URL", ZAI_MODEL_URL);
const MODEL_KEY =
  getValue("AGENT_MODEL_KEY", "");
const MODEL_NAME = getValue("AGENT_MODEL", ZAI_MODEL_NAME);
const GROQ_KEY =
  getValue("GROQ_API_KEY", "");
const DEEPGRAM_KEY =
  getValue("DEEPGRAM_API_KEY", "");

// Names this script is responsible for, in the order they are written.
const DESIRED = [
  ["PORT", PORT],
  ["DOMAIN", getValue("DOMAIN", "localhost") || "localhost"],
  ["BIND_ADDRESS", getValue("BIND_ADDRESS", "127.0.0.1") || "127.0.0.1"],
  ["SECRET_KEY", crypto.randomBytes(32).toString("hex")],
  ["AGENT_MODEL_URL", MODEL_URL],
  ["AGENT_MODEL_KEY", MODEL_KEY],
  ["AGENT_MODEL", MODEL_NAME],
  ["GROQ_API_KEY", GROQ_KEY],
  ["USE_GROQ", "true"],
  ["USE_GROQ_TTS", "true"],
  ["DEEPGRAM_API_KEY", DEEPGRAM_KEY],
  ["SUPERTONIC_API_URL", getValue("SUPERTONIC_API_URL", "http://supertonic:8765") || "http://supertonic:8765"],
];

const HEADER = [
  "# OpenVoiceUI — written by setup-config.js",
  "# Edit freely. Running the wizard again adds only missing names and keeps your values.",
  "",
  "# Server",
  "# The app opens on 127.0.0.1 only. To open it from other machines set BIND_ADDRESS=0.0.0.0 —",
  "# set up a sign-in first (see README), or anyone who can reach the port can use your app.",
];

const COMMENTS = {
  PORT: "# Server",
  AGENT_MODEL_URL: [
    "",
    "# AI model — an Anthropic-compatible service.",
    "# Ready example: Z.AI GLM — address https://api.z.ai/api/anthropic, model glm-5.3-flash.",
    "# Any other service of the same kind can be typed in. Leave the key blank to add it later;",
    "# the app still starts and says that no model is connected yet.",
  ],
  GROQ_API_KEY: [
    "",
    "# Voice — Groq is optional; leave it blank to use the free local Supertonic voice.",
  ],
  DEEPGRAM_API_KEY: [
    "",
    "# Speech-to-text — Deepgram is optional; leave it blank to use browser speech recognition.",
  ],
  SUPERTONIC_API_URL: ["", "# Free local voice (Supertonic, runs in its own container)."],
};

function renderNewFile(entries) {
  const lines = [...HEADER];
  for (const [name, value] of entries) {
    const comment = COMMENTS[name];
    if (comment) {
      lines.push(...(Array.isArray(comment) ? comment : [comment]));
    }
    lines.push(`${name}=${value}`);
  }
  return lines.join("\n") + "\n";
}

function readPresentNames(content) {
  const names = new Set();
  for (const line of content.split(/\r?\n/)) {
    const m = line.match(/^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=/);
    if (m) names.add(m[1]);
  }
  return names;
}

const exists = fs.existsSync(ENV_PATH);
const existing = exists ? fs.readFileSync(ENV_PATH, "utf8") : "";
const present = readPresentNames(existing);
const missing = DESIRED.filter(([name]) => !present.has(name));

if (!exists) {
  fs.writeFileSync(ENV_PATH, renderNewFile(missing), { mode: 0o600 });
  fs.chmodSync(ENV_PATH, 0o600);
  console.log("  Wrote .env");
} else if (missing.length > 0) {
  let addition = existing && !existing.endsWith("\n") ? "\n" : "";
  addition += "\n# Added by setup-config.js\n";
  addition += missing.map(([name, value]) => `${name}=${value}`).join("\n") + "\n";
  fs.appendFileSync(ENV_PATH, addition, { mode: 0o600 });
  if ((fs.statSync(ENV_PATH).mode & 0o777) !== 0o600) {
    fs.chmodSync(ENV_PATH, 0o600);
  }
  console.log(`  Kept the existing .env and added ${missing.length} missing setting(s)`);
} else {
  if ((fs.statSync(ENV_PATH).mode & 0o777) !== 0o600) {
    fs.chmodSync(ENV_PATH, 0o600);
  }
  console.log("  .env is already complete; nothing changed");
}

if (!MODEL_KEY) {
  console.log("  No model key set yet — the app will start and say that no model is connected.");
}
