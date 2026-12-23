let server = "http://localhost:8000";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** Use the server the user chose earlier, if any. */
export async function loadServer() {
  ({ server = server } = await chrome.storage.local.get("server"));
  return server;
}

/**
 * Switch to another TruthLabs server. Call this directly from a click or submit: Chrome only shows
 * its permission prompt while it is handling one.
 */
export async function changeServer(input) {
  const typed = input.trim();
  const address = /^https?:\/\//i.test(typed) ? typed : `https://${typed}`;
  if (/\s/.test(address) || !URL.canParse(address)) throw new ApiError(0, "That is not a web address.");
  const url = new URL(address);
  const local = ["localhost", "127.0.0.1"].includes(url.hostname);
  if (url.protocol === "http:" && !local) {
    throw new ApiError(0, "Use an https:// address, so that nobody can read your password.");
  }
  if (!local && !(await chrome.permissions.request({ origins: [`https://${url.hostname}/*`] }))) {
    throw new ApiError(0, `Chrome needs your permission to connect to ${url.hostname}.`);
  }
  const health = await fetch(`${url.origin}/health`)
    .then((response) => response.json())
    .catch(() => null);
  if (health?.service !== "truthlabs") {
    throw new ApiError(0, `No TruthLabs server answered at ${url.origin}.`);
  }
  server = url.origin;
  await chrome.storage.local.set({ server });
  return server;
}

/** Call the API. Pass `json`, or a form or raw bytes as `body`. */
export async function request(method, path, { token, json, body: raw } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch(server + path, {
      method,
      headers,
      body: json ? JSON.stringify(json) : raw,
    });
  } catch {
    throw new ApiError(0, `Can’t reach TruthLabs at ${server}. Check that the server is running.`);
  }
  if (response.status === 204) return null;

  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, describe(body));
  return body;
}

function describe(body) {
  if (typeof body?.detail === "string") return body.detail;
  // Validation errors arrive as a list with one entry per field.
  if (Array.isArray(body?.detail)) return body.detail.map((d) => d.msg).join(". ");
  return "The server had a problem. Try again.";
}
