# Co-browsing

Build the browser service from `plugins/browser/container` on a private network shared with the app. For a service named `browser` on that network, set `BROWSE_SERVICE_URL=http://browser:8712` in the app environment. Use the name reachable from the app container.

Set `BROWSE_SERVICE_KEY` in the app to the tenant key issued by the service operator. Keep the service master secret on the browser service. Restart the app after changing settings.

With the URL empty, co-browsing requests return a setup message and the app makes no HTTP or streaming connection.
