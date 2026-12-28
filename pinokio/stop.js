module.exports = {
  run: [
    {
      method: "shell.run",
      params: {
        path: "..",
        message: "docker compose -f compose.yml down",
      },
    },
    {
      method: "script.stop",
      params: {
        uri: "start.js",
      },
    },
  ],
}
