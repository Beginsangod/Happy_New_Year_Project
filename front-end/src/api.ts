const isLocalhost = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
export const API_URL = (
  import.meta.env.VITE_API_URL ||
  (isLocalhost ? "http://127.0.0.1:8000" : "https://happy-new-year-project.onrender.com")
).replace(/\/$/, "");

let sessionTokenInMemory: string | null = null;

export function setSessionToken(token: string) {
  sessionTokenInMemory = token;
  try {
    window.sessionStorage.setItem("gameSession", token);
  } catch {
    // Keep this tab authenticated even when browser storage is unavailable.
  }
}

function getSessionToken() {
  if (sessionTokenInMemory) return sessionTokenInMemory;
  try {
    return window.sessionStorage.getItem("gameSession");
  } catch {
    return null;
  }
}

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function apiRequest<T>(
  path: string,
  options?: RequestInit,
  timeoutMs = 15000,
  retrySafe = false,
): Promise<T> {
  const method = (options?.method || "GET").toUpperCase();
  const retries = ["GET", "HEAD", "OPTIONS"].includes(method) || retrySafe ? 2 : 0;

  for (let attempt = 0; ; attempt += 1) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
    const headers = new Headers(options?.headers);
    const sessionToken = getSessionToken();
    if (sessionToken && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${sessionToken}`);
    }
    let response: Response;
    try {
      response = await fetch(`${API_URL}${path}`, {
        ...options,
        headers,
        credentials: options?.credentials ?? "include",
        signal: controller.signal,
      });
    } catch (caught) {
      if (attempt < retries && window.navigator.onLine) {
        await new Promise(resolve => window.setTimeout(resolve, 400 * (attempt + 1)));
        continue;
      }
      if (!window.navigator.onLine) {
        throw new Error("Tu sembles hors ligne. Vérifie ta connexion puis réessaie.", { cause: caught });
      }
      if (caught instanceof DOMException && caught.name === "AbortError") {
        throw new Error("Le serveur met trop longtemps à répondre. Réessaie quand la connexion sera meilleure.", { cause: caught });
      }
      throw new Error("Connexion instable au serveur. Réessaie dans quelques instants.", { cause: caught });
    } finally {
      window.clearTimeout(timeout);
    }

    if ([408, 425, 429, 500, 502, 503, 504].includes(response.status) && attempt < retries) {
      await response.body?.cancel();
      await new Promise(resolve => window.setTimeout(resolve, 400 * (attempt + 1)));
      continue;
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new ApiError(
        typeof body?.detail === "string" ? body.detail : "Une erreur est survenue",
        response.status,
      );
    }
    return response.json();
  }
}
