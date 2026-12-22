import { API_BASE } from "./config.js";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** Call the API. Pass `json` or `form` to send a body. */
export async function request(method, path, { token, json, form } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (json) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch(API_BASE + path, {
      method,
      headers,
      body: json ? JSON.stringify(json) : form,
    });
  } catch {
    throw new ApiError(0, `Can’t reach TruthLabs at ${API_BASE}. Check that the server is running.`);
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
