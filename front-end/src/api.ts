const isLocalhost = window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
export const API_URL = (
  import.meta.env.VITE_API_URL ||
  (isLocalhost ? "http://127.0.0.1:8000" : "https://happy-new-year-project.onrender.com")
).replace(/\/$/, "");

export async function apiRequest<T>(
  path: string,
  options?: RequestInit,
  timeoutMs = 15000,
): Promise<T> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      signal: controller.signal,
    });
  } catch (caught) {
    if (caught instanceof DOMException && caught.name === "AbortError") {
      throw new Error("Le backend met trop longtemps à répondre.", { cause: caught });
    }
    throw new Error("Impossible de joindre le backend. Vérifie qu’il est lancé sur le port 8000.", { cause: caught });
  } finally {
    window.clearTimeout(timeout);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || "Une erreur est survenue");
  }
  return response.json();
}
