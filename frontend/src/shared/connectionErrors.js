/**
 * Clear messages for "Failed to fetch" style failures. A network failure (nothing answered) is different from an
 * authentication or permission failure (the server answered 401/403 with a reason): only the first gets these texts.
 */
export const BACKEND_UNREACHABLE =
  "The HASF backend is not reachable. Start HASF with START_HASF.bat and wait for it to finish starting, " +
  "then try again. If it keeps happening, run CHECK_SETUP.bat.";

export const SUPABASE_UNREACHABLE =
  "Could not reach the Supabase sign-in service. Check your internet connection and the VITE_SUPABASE_URL " +
  "value in frontend/.env (run CHECK_SETUP.bat), then restart HASF.";

const NETWORK_FAILURE = /failed to fetch|networkerror|network request failed|load failed|fetch failed|ERR_CONNECTION|AuthRetryableFetchError/i;

/** True when the browser could not get any response at all (server down, wrong URL, offline, blocked by CORS). */
export function isNetworkFailure(error) {
  if (!error) return false;
  return NETWORK_FAILURE.test(`${error.name ?? ""} ${error.message ?? ""}`);
}

/** Text for a failed sign-in: wrong credentials keep Supabase's own message; an unreachable service gets guidance. */
export function explainSignInError(error, fallback = "Login failed. Check your credentials and try again.") {
  if (isNetworkFailure(error)) return SUPABASE_UNREACHABLE;
  return error instanceof Error && error.message ? error.message : fallback;
}

/** fetch() that reports an unreachable backend in plain words. HTTP errors (401, 403, 409 ...) are not touched. */
export async function backendFetch(url, init, fetchImpl = fetch) {
  try {
    return await fetchImpl(url, init);
  } catch (error) {
    if (error && error.name === "AbortError") throw error;
    throw new Error(BACKEND_UNREACHABLE, { cause: error });
  }
}
