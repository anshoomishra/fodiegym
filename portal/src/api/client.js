const API_BASE = "/api/v1";

export function listFromPage(data) {
  return Array.isArray(data) ? data : data?.results ?? [];
}

function errorMessage(data) {
  if (typeof data?.detail === "string") return data.detail;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) => {
        const text = Array.isArray(messages) ? messages.join(" ") : messages;
        return `${field}: ${text}`;
      })
      .join(" ");
  }
  return "The request could not be completed.";
}

export async function apiRequest(
  path,
  { method = "GET", body, authenticated = false } = {},
  retry = true,
) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (authenticated && sessionStorage.getItem("access")) {
    headers.Authorization = `Bearer ${sessionStorage.getItem("access")}`;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (
    response.status === 401 &&
    authenticated &&
    retry &&
    sessionStorage.getItem("refresh")
  ) {
    const refreshResponse = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: sessionStorage.getItem("refresh") }),
    });
    if (refreshResponse.ok) {
      const tokens = await refreshResponse.json();
      sessionStorage.setItem("access", tokens.access);
      if (tokens.refresh) sessionStorage.setItem("refresh", tokens.refresh);
      return apiRequest(path, { method, body, authenticated }, false);
    }
    sessionStorage.removeItem("access");
    sessionStorage.removeItem("refresh");
    sessionStorage.removeItem("email");
  }

  const data =
    response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(data));
  return data;
}
