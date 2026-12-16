# Server-Sent Events (SSE) Over Python Stdlib HTTP

We implemented real-time status and physical key/knob highlight delivery via `GET /api/v1/events` using Server-Sent Events on the existing `ThreadingHTTPServer` rather than introducing WebSockets. SSE runs cleanly over HTTP/1.1 with zero extra Python runtime dependencies, automatically reconnects in browsers via `EventSource`, and keeps the daemon lightweight and loopback-only.

## Considered Options

- **WebSockets (`/ws`, previously noted as a future option)**: Bidirectional, but requires either an external Python dependency (`websockets`/`aiohttp`/FastAPI) or custom RFC 6455 framing on `BaseHTTPRequestHandler`, while UI mutations already use straightforward REST `PUT`/`POST` endpoints.
- **Short polling (`GET /api/v1/state` every 1.5s)**: Simple, but cannot provide immediate visual feedback when pressing physical keys or turning the knob.

## Consequences

- `Engine` maintains a thread-safe set of lightweight UI subscribers fed into per-connection bounded queues so slow or disconnected clients never block HID polling.
- `ApiServer.stop()` signals a stop event so active SSE handler threads exit promptly on shutdown.
