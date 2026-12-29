#!/usr/bin/env node
// OpenVoiceUI CLI — zero-dependency entry point
// Run from a clone of this repository: node install/npm/index.js <command> [options]
// The published `openvoiceui` npm package currently installs the earlier project.

const { execSync, spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const VERSION = require("../../package.json").version;
const PROJECT_DIR = path.resolve(__dirname, "../..");
const COMPOSE = "docker compose -f compose.yml";
const ZAI_MODEL_URL = "https://api.z.ai/api/anthropic";
const ZAI_MODEL_NAME = "glm-5.3-flash";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function run(cmd, opts = {}) {
  return execSync(cmd, {
    cwd: PROJECT_DIR,
    stdio: opts.silent ? "pipe" : "inherit",
    ...opts,
  });
}

function runLive(cmd, args = []) {
  const child = spawn(cmd, args, {
    cwd: PROJECT_DIR,
    stdio: "inherit",
    shell: true,
  });
  child.on("error", (err) => {
    console.error(`Failed to run: ${cmd} ${args.join(" ")}`);
    console.error(err.message);
    process.exit(1);
  });
  return child;
}

function hasDocker() {
  try {
    execSync("docker --version", { stdio: "pipe" });
    execSync("docker compose version", { stdio: "pipe" });
    return true;
  } catch {
    return false;
  }
}

function isRunning() {
  try {
    const out = execSync(`${COMPOSE} ps --format json`, {
      cwd: PROJECT_DIR,
      stdio: "pipe",
    }).toString();
    // docker compose ps returns one JSON object per line
    const lines = out.trim().split("\n").filter(Boolean);
    return lines.length > 0;
  } catch {
    return false;
  }
}

function getEnvValue(name) {
  const envPath = path.join(PROJECT_DIR, ".env");
  if (fs.existsSync(envPath)) {
    const content = fs.readFileSync(envPath, "utf8");
    const match = content.match(new RegExp(`^${name}=(.*)$`, "m"));
    if (match) return match[1].trim();
  }
  return "";
}

function getPort() {
  const value = getEnvValue("PORT");
  return /^\d+$/.test(value) ? value : "5001";
}

function printBanner() {
  console.log(`
  ╔══════════════════════════════════════╗
  ║         OpenVoiceUI v${VERSION.padEnd(14)}║
  ║   Voice-Powered AI Assistant        ║
  ╚══════════════════════════════════════╝
  `);
}

// ---------------------------------------------------------------------------
// Commands
// ---------------------------------------------------------------------------

const commands = {
  setup: {
    desc: "Interactive setup — choose your model and voice, then build Docker images",
    run: cmdSetup,
  },
  start: {
    desc: "Start OpenVoiceUI (Docker Compose)",
    run: cmdStart,
  },
  stop: {
    desc: "Stop OpenVoiceUI",
    run: cmdStop,
  },
  restart: {
    desc: "Restart OpenVoiceUI",
    run: cmdRestart,
  },
  status: {
    desc: "Show container status",
    run: cmdStatus,
  },
  logs: {
    desc: "Stream container logs (Ctrl+C to stop)",
    run: cmdLogs,
  },
  update: {
    desc: "Pull latest source and rebuild images",
    run: cmdUpdate,
  },
  help: {
    desc: "Show this help message",
    run: cmdHelp,
  },
};

// --- setup ---
async function cmdSetup() {
  printBanner();
  console.log("  Setting up OpenVoiceUI...\n");

  if (!hasDocker()) {
    console.error("  ERROR: Docker and Docker Compose are required.");
    console.error("  Install Docker: https://docs.docker.com/get-docker/\n");
    process.exit(1);
  }
  console.log("  [OK] Docker found\n");

  const readline = require("readline");
  const rl = readline.createInterface({
    input: process.stdin,
    output: process.stdout,
  });

  const ask = (q) =>
    new Promise((resolve) =>
      rl.question(q, (a) => resolve(a.trim()))
    );

  console.log("  ── AI model ───────────────────────────────────────────");
  console.log("  Ready example: Z.AI GLM — address " + ZAI_MODEL_URL);
  console.log("  and model " + ZAI_MODEL_NAME + ". Any other service of the same kind works too.");
  console.log("  You may leave the key blank and add it later.\n");

  const urlAnswer = await ask("  Model service address [Enter for Z.AI GLM]: ");
  const modelUrl = urlAnswer || ZAI_MODEL_URL;
  const isZai = modelUrl.replace(/\/+$/, "") === ZAI_MODEL_URL;
  const modelKey = await ask("  Model API key (leave blank to add it later): ");
  const modelName = await ask(
    `  Model name${isZai ? ` [Enter for ${ZAI_MODEL_NAME}]` : ""}: `
  ) || (isZai ? ZAI_MODEL_NAME : "");

  if (!modelKey) {
    console.log(
      "\n  No model key set yet — the app will start and say that no model is connected.\n"
    );
  }

  console.log("\n  ── Voice ──────────────────────────────────────────────");
  console.log("  The free local voice (Supertonic) works without a key.\n");

  const groqKey = await ask(
    "  Groq API Key — text-to-speech (console.groq.com) [optional]: "
  );
  if (!groqKey) {
    console.log("  Using the free local voice (Supertonic).");
  }

  const deepgramKey = await ask(
    "  Deepgram API Key — speech-to-text (console.deepgram.com) [optional]: "
  );
  if (!deepgramKey) {
    console.log("  Using browser speech recognition (WebSpeech) for speech-to-text.");
  }

  const portAnswer = await ask("\n  Port (default 5001): ");
  const port = portAnswer || "5001";

  rl.close();

  // Set env vars for setup-config.js
  const setupEnv = {
    PINOKIO_PORT: port,
    PINOKIO_AGENT_MODEL_URL: modelUrl,
    PINOKIO_AGENT_MODEL_KEY: modelKey,
    PINOKIO_AGENT_MODEL: modelName,
    PINOKIO_GROQ_API_KEY: groqKey,
    PINOKIO_DEEPGRAM_API_KEY: deepgramKey,
  };

  console.log("\n  Writing .env...\n");
  run("node install/setup-config.js", {
    env: { ...process.env, ...setupEnv },
  });

  console.log("\n  Building Docker images (this may take a few minutes)...\n");
  run(`${COMPOSE} build`);

  console.log(`
  ════════════════════════════════════════════════════════
  Setup complete!

  Start OpenVoiceUI:   node install/npm/index.js start
  Open in browser:     http://localhost:${port}
  View logs:           node install/npm/index.js logs
  ════════════════════════════════════════════════════════
  `);
}

// --- start ---
function cmdStart() {
  printBanner();
  if (!hasDocker()) {
    console.error("  ERROR: Docker not found. Run: node install/npm/index.js setup\n");
    process.exit(1);
  }

  const envPath = path.join(PROJECT_DIR, ".env");
  if (!fs.existsSync(envPath)) {
    console.error("  ERROR: No .env file found. Run: node install/npm/index.js setup\n");
    process.exit(1);
  }

  console.log("  Starting OpenVoiceUI...\n");
  run(`${COMPOSE} up -d`);

  const port = getPort();
  console.log(`
  OpenVoiceUI is running!

  App:          http://localhost:${port}
  Stop:         node install/npm/index.js stop
  Logs:         node install/npm/index.js logs
  `);
  if (!getEnvValue("AGENT_MODEL_KEY")) {
    console.log(
      "  No model key is set yet — the app will say that no model is connected.\n"
    );
  }
}

// --- stop ---
function cmdStop() {
  console.log("  Stopping OpenVoiceUI...\n");
  run(`${COMPOSE} down`);
  console.log("  Stopped.\n");
}

// --- restart ---
function cmdRestart() {
  console.log("  Restarting OpenVoiceUI...\n");
  run(`${COMPOSE} down`);
  run(`${COMPOSE} up -d`);

  const port = getPort();
  console.log(`\n  Restarted. App: http://localhost:${port}\n`);
}

// --- status ---
function cmdStatus() {
  printBanner();
  if (!hasDocker()) {
    console.error("  Docker not found.\n");
    process.exit(1);
  }
  run(`${COMPOSE} ps`);
}

// --- logs ---
function cmdLogs() {
  const child = runLive("docker", ["compose", "-f", "compose.yml", "logs", "-f", "--tail", "100"]);
  process.on("SIGINT", () => {
    child.kill("SIGINT");
    process.exit(0);
  });
}

// --- update ---
function cmdUpdate() {
  printBanner();
  console.log("  Updating OpenVoiceUI...\n");

  // Check if this is a git repo (cloned install) or another copy
  const gitDir = path.join(PROJECT_DIR, ".git");
  if (fs.existsSync(gitDir)) {
    console.log("  Pulling latest source...\n");
    run("git pull --ff-only");
  } else {
    console.log("  Not a git clone — update this copy where it came from. The published npm package installs the earlier project.\n");
  }

  console.log("  Rebuilding Docker images...\n");
  run(`${COMPOSE} build --pull`);

  if (isRunning()) {
    console.log("  Restarting containers...\n");
    run(`${COMPOSE} up -d`);
  }

  console.log("  Update complete!\n");
}

// --- help ---
function cmdHelp() {
  printBanner();
  console.log("  Usage: node install/npm/index.js <command>\n");
  console.log("  Commands:\n");
  for (const [name, cmd] of Object.entries(commands)) {
    console.log(`    ${name.padEnd(12)} ${cmd.desc}`);
  }
  console.log(`
  Quick start:
    node install/npm/index.js setup     # choose model and voice + build images
    node install/npm/index.js start     # launch the app
    open http://localhost:5001
  `);
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

const rawCommand = process.argv[2] || "help";
const command = (rawCommand === "--help" || rawCommand === "-h") ? "help" : rawCommand;

if (commands[command]) {
  const result = commands[command].run();
  // Handle async commands (setup uses readline)
  if (result && typeof result.catch === "function") {
    result.catch((err) => {
      console.error(`\n  ERROR: ${err.message}\n`);
      process.exit(1);
    });
  }
} else {
  console.error(`  Unknown command: ${command}\n`);
  cmdHelp();
  process.exit(1);
}
