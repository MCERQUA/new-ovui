module.exports = {
  run: [
    // Stop running containers
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "docker compose -f compose.yml down",
      },
    },

    // Pull latest code and record the exact git SHA for registry check-in
    {
      method: "shell.run",
      params: {
        path: "..",
        message: [
          "git pull",
          "git rev-parse HEAD > GIT_HASH",
        ],
      },
    },

    // Bundled agent skills update with the pull (they live in ./skills).
    // Validate them; nothing is copied.
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "node install/install-skills.js --check",
      },
    },

    // Rebuild images with latest changes (GIT_HASH baked in for check-in)
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "docker compose -f compose.yml build",
      },
    },

    {
      method: "notify",
      params: {
        html: "OpenVoiceUI updated! Click <b>Start</b> to launch.",
      },
    },
  ],
}
