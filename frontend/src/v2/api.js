/** A failed API call. `status` is the HTTP status; `code` is the server's error status word, when given. */
export class ApiError extends Error {
  constructor(message, status, code = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

/** Calls the v2 API. Non-2xx responses throw an ApiError with the server's message. */
export async function api(path, body) {
  const response = await fetch(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  let value = null;
  try {
    value = await response.json();
  } catch {
    value = null;
  }
  if (!response.ok) {
    throw new ApiError(
      value?.error?.message || `Request failed (HTTP ${response.status})`,
      response.status,
      value?.error?.status ?? null,
    );
  }
  return value;
}

export const getHealth = () => api("/api/v2/health");
export const getMe = () => api("/api/v2/me");
export const startRun = (profile) => api("/api/v2/runs", { profile });
export const getRun = (id) => api(`/api/v2/runs/${encodeURIComponent(id)}`);
export const decideRun = (id, proposal_id, approved) =>
  api(`/api/v2/runs/${encodeURIComponent(id)}/approve`, {
    proposal_id,
    approved,
  });
export const logout = () => api("/auth/logout", {});
