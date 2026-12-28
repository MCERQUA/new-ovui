module.exports = {
  daemon: true,
  run: [
    // Start containers in foreground (Pinokio daemon mode manages lifecycle)
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "docker compose -f compose.yml up",
        on: [{
          // Match OpenVoiceUI's startup message
          event: "/OpenVoiceUI starting on port/i",
          done: true,
        }],
      },
    },

    // Set URL so Pinokio shows "Open" button.
    {
      method: "local.set",
      params: {
        url: "http://localhost:{{local.PORT||5001}}",
      },
    },
  ],
}
