module.exports = {
  run: [
    // Step 1: Check Docker is installed and running — clear message if not
    {
      method: "shell.run",
      params: {
        path: "..",
        message: [
          'node -e "',
          "const { execSync } = require('child_process');",
          "try { execSync('docker --version', { stdio: 'pipe' }); }",
          "catch(e) {",
          "  console.error('\\n\\n=== Docker is not installed ===\\n');",
          "  console.error('OpenVoiceUI requires Docker to run.\\n');",
          "  console.error('Download and install Docker Desktop from:\\n  https://www.docker.com/products/docker-desktop/\\n');",
          "  console.error('After installing, open Docker Desktop and wait for it to fully start,');",
          "  console.error('then try installing OpenVoiceUI again.\\n');",
          "  process.exit(1);",
          "}",
          "try { execSync('docker info', { stdio: 'pipe' }); }",
          "catch(e) {",
          "  console.error('\\n\\n=== Docker is installed but not running ===\\n');",
          "  console.error('Please open Docker Desktop and wait for it to fully start');",
          "  console.error('(the whale icon in your system tray should stop animating),');",
          "  console.error('then try installing OpenVoiceUI again.\\n');",
          "  process.exit(1);",
          "}",
          "try { execSync('docker compose version', { stdio: 'pipe' }); }",
          "catch(e) {",
          "  console.error('\\n\\n=== Docker Compose not found ===\\n');",
          "  console.error('Please update Docker Desktop to the latest version.\\n');",
          "  process.exit(1);",
          "}",
          "console.log('Docker is installed and running.');",
          '"',
        ].join(""),
      },
    },

    // Step 2: Collect the model and voice settings from the user
    {
      method: "input",
      params: {
        title: "OpenVoiceUI Setup",
        description: "Choose the AI model and voice. Z.AI GLM is the ready example: address https://api.z.ai/api/anthropic and model glm-5.3-flash. Any other Anthropic-compatible service works too. You may leave the model key blank and add it later — the app still starts and says that no model is connected yet.",
        form: [
          {
            key: "AGENT_MODEL_URL",
            title: "Model service address (leave blank for Z.AI GLM: https://api.z.ai/api/anthropic)",
            description: "Ready example: Z.AI GLM. Type the address of any other Anthropic-compatible service you use.",
            placeholder: "https://api.z.ai/api/anthropic",
            required: false,
          },
          {
            key: "AGENT_MODEL_KEY",
            title: "Model API key (optional — leave blank to add it later)",
            description: "Your key for the model service above (for Z.AI, from z.ai). Leave blank and the app will say that no model is connected yet.",
            placeholder: "",
            required: false,
          },
          {
            key: "AGENT_MODEL",
            title: "Model name (leave blank for Z.AI GLM's glm-5.3-flash)",
            description: "The model name used by the service above.",
            placeholder: "glm-5.3-flash",
            required: false,
          },
          {
            key: "GROQ_API_KEY",
            title: "Groq API Key — text-to-speech (optional; the free local voice works without it)",
            description: "Free tier at console.groq.com. Leave blank to use the free local Supertonic voice.",
            placeholder: "gsk_...",
            required: false,
          },
          {
            key: "DEEPGRAM_API_KEY",
            title: "Deepgram API Key — speech-to-text (optional — browser mic works without it)",
            description: "Free tier at console.deepgram.com — higher quality STT. Leave blank to use browser speech recognition.",
            placeholder: "",
            required: false,
          },
          {
            key: "PORT",
            title: "Port (default: 5001)",
            description: "Port to run OpenVoiceUI on. Opens on 127.0.0.1 only until you set BIND_ADDRESS in .env.",
            placeholder: "5001",
            required: false,
          },
        ],
      },
    },

    // Step 3: Write .env in one shot.
    // Pinokio's {{input.X}} only carries to the immediately next step,
    // so we pass everything via env and do all file writes in one call.
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "node install/setup-config.js",
        env: {
          PINOKIO_PORT: "{{input.PORT||5001}}",
          PINOKIO_AGENT_MODEL_URL: "{{input.AGENT_MODEL_URL||https://api.z.ai/api/anthropic}}",
          PINOKIO_AGENT_MODEL_KEY: "{{input.AGENT_MODEL_KEY}}",
          PINOKIO_AGENT_MODEL: "{{input.AGENT_MODEL||glm-5.3-flash}}",
          PINOKIO_GROQ_API_KEY: "{{input.GROQ_API_KEY}}",
          PINOKIO_DEEPGRAM_API_KEY: "{{input.DEEPGRAM_API_KEY}}",
        },
      },
    },

    // Step 4: Validate the bundled agent skills (./skills). Nothing is copied;
    // this fails loudly if the bundle is missing or broken.
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "node install/install-skills.js --check",
      },
    },

    // Step 5: Record git SHA for registry check-in, then build Docker images
    {
      method: "shell.run",
      params: {
        path: "..",
        message: [
          "git rev-parse HEAD > GIT_HASH",
          "docker compose -f compose.yml build",
        ],
      },
    },

    // Step 6: Mark as installed and store port
    {
      method: "local.set",
      params: {
        installed: true,
        PORT: "{{input.PORT||5001}}",
      },
    },

    {
      method: "notify",
      params: {
        html: "OpenVoiceUI installed! Click <b>&#9654; Start</b> to launch.<br><br>The app opens at <code>http://localhost:{{input.PORT||5001}}</code>.<br>To add or change your model key later, edit <code>.env</code> in the OpenVoiceUI folder and restart.",
      },
    },
  ],
}
