#!/usr/bin/env node
// diagnose.js — Check the OpenVoiceUI app, the agent service and the voice service.
// Run this after containers are up to find where things break.
//
// Usage: node install/diagnose.js

const { execSync } = require("child_process");
const fs = require("fs");

const COMPOSE = "docker compose -f compose.yml";
let failures = 0;

function check(name, fn) {
  try {
    const result = fn();
    console.log(`  OK   ${name}${result ? ": " + result : ""}`);
    return true;
  } catch (e) {
    console.log(`  FAIL ${name}: ${e.message}`);
    failures++;
    return false;
  }
}

function exec(cmd, opts = {}) {
  return execSync(cmd, { encoding: "utf8", timeout: 15000, ...opts }).trim();
}

function containerRunning(service) {
  const out = exec(`${COMPOSE} ps --format json ${service} 2>/dev/null || echo ""`);
  if (!out || out.includes('"State":"exited"') || !out.includes('"State":"running"')) {
    throw new Error("NOT RUNNING");
  }
  return "running";
}

console.log("\n=== OpenVoiceUI Diagnostics ===\n");

// --- 1. Settings ---
console.log("1. Settings (.env):");
let envText = "";
check(".env exists", () => {
  if (!fs.existsSync(".env")) throw new Error("MISSING — run setup first");
  envText = fs.readFileSync(".env", "utf8");
  return "ok";
});
check("model service address is set (AGENT_MODEL_URL)", () => {
  const m = envText.match(/^AGENT_MODEL_URL=(.*)$/m);
  if (!m || !m[1].trim()) throw new Error("NOT SET in .env");
  return m[1].trim();
});
check("model name is set (AGENT_MODEL)", () => {
  const m = envText.match(/^AGENT_MODEL=(.*)$/m);
  if (!m || !m[1].trim()) throw new Error("NOT SET in .env");
  return m[1].trim();
});
check("model key is set (AGENT_MODEL_KEY)", () => {
  const m = envText.match(/^AGENT_MODEL_KEY=(.*)$/m);
  if (!m || !m[1].trim()) {
    throw new Error("NOT SET — the app starts and says that no model is connected yet");
  }
  return "set";
});

// --- 2. Containers ---
console.log("\n2. Containers:");
check("openvoiceui running", () => containerRunning("openvoiceui"));
check("agent running", () => containerRunning("agent"));
check("supertonic (voice) running", () => containerRunning("supertonic"));

// --- 3. App health ---
console.log("\n3. App (openvoiceui):");
check("app answers /health/ready", () => {
  const port = (envText.match(/^PORT=(\d+)/m) || [, "5001"])[1];
  const out = exec(
    `${COMPOSE} exec -T openvoiceui python3 -c "import urllib.request; r=urllib.request.urlopen('http://localhost:${port}/health/ready',timeout=5); print(r.status)"`
  );
  if (!out.includes("200")) throw new Error(`got ${out}`);
  return `HTTP ${out}`;
});

// --- 4. Agent service ---
console.log("\n4. Agent service:");
check("agent bridge answers /health", () => {
  const out = exec(
    `${COMPOSE} exec -T agent python3 -c "import json, pathlib, urllib.request; tok=pathlib.Path('/run/agent-bridge/token').read_text().strip(); req=urllib.request.Request('http://127.0.0.1:18797/health', headers={'Authorization': 'Bearer '+tok}); print(urllib.request.urlopen(req, timeout=5).read().decode())"`
  );
  let model = "";
  try {
    model = JSON.parse(out).model_name || "";
  } catch {
    // non-JSON answer is still an answer
  }
  return model ? `ok, model=${model}` : "ok";
});
check("app can reach the agent bridge", () => {
  const out = exec(
    `${COMPOSE} exec -T openvoiceui python3 -c "import urllib.request; r=urllib.request.urlopen('http://agent:18797/health', timeout=5); print(r.status)"`
  );
  if (!out.includes("200")) throw new Error(`got ${out}`);
  return `HTTP ${out}`;
});

// --- 5. Voice service ---
console.log("\n5. Voice service (supertonic):");
check("supertonic answers /health", () => {
  const out = exec(
    `${COMPOSE} exec -T supertonic python3 -c "import urllib.request; r=urllib.request.urlopen('http://localhost:8765/health', timeout=5); print(r.status)"`
  );
  if (!out.includes("200")) throw new Error(`got ${out}`);
  return `HTTP ${out}`;
});

// --- 6. Recent logs ---
console.log("\n6. Recent container logs (last 20 lines each):");
for (const service of ["openvoiceui", "agent", "supertonic"]) {
  try {
    console.log(`\n  --- ${service} logs ---`);
    const logs = exec(`${COMPOSE} logs --tail=20 ${service} 2>&1`);
    console.log("  " + logs.split("\n").join("\n  "));
  } catch {
    console.log(`  (could not read ${service} logs)`);
  }
}

// --- Summary ---
console.log(`\n=== Summary: ${failures === 0 ? "All checks passed" : `${failures} failure(s)`} ===\n`);
if (failures > 0) {
  console.log("Fix the FAIL items above. The first failure is usually the root cause.\n");
}
