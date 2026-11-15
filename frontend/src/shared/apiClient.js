import { BACKEND_UNREACHABLE, backendFetch } from "./connectionErrors.js";

export { backendFetch };
export const apiBaseUrl = import.meta.env?.VITE_API_BASE_URL || "/api";
export const roles = ["admin", "patient", "physician", "technician"];
export const adminSessionExpiredMessage = "Admin session expired. Sign in again.";
export const adminSessionExpiredEvent = "admin-session-expired";
const pendingGetRequests = new Map();

export async function readApiResponse(response, { notifyAdminExpiry = true } = {}) {
  let result = null;
  try {
    result = await response.json();
  } catch {
    // not JSON: a dev-proxy error page or an empty body
  }
  if (result === null || typeof result !== "object") {
    // The API always answers with JSON; anything else means nothing real answered (the proxy has no backend behind it).
    if (response.status >= 500 || response.ok) throw new Error(BACKEND_UNREACHABLE);
    throw new Error(`Request failed with status ${response.status}.`);
  }
  if (!response.ok) {
    if (
      notifyAdminExpiry &&
      response.status === 401 &&
      result.detail === adminSessionExpiredMessage
    ) {
      window.dispatchEvent(new Event(adminSessionExpiredEvent));
    }
    throw new Error(result.detail || `Request failed with status ${response.status}.`);
  }
  return result;
}

export function getApiJson(path, accessToken) {
  const requestKey = `${path}:${accessToken}`;
  const existingRequest = pendingGetRequests.get(requestKey);
  if (existingRequest) return existingRequest;

  const request = backendFetch(`${apiBaseUrl}${path}`, {
    headers: { Authorization: `Bearer ${accessToken}` },
  })
    .then(readApiResponse);

  let sharedRequest;
  sharedRequest = request.finally(() => {
    if (pendingGetRequests.get(requestKey) === sharedRequest) {
      pendingGetRequests.delete(requestKey);
    }
  });
  pendingGetRequests.set(requestKey, sharedRequest);
  return sharedRequest;
}
