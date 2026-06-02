// Thin fetch wrappers over /api/* (proxied to FastAPI by Vite). 404 -> not_found.
import { classifyResponse } from "./transform.js";

async function getJSON(url) {
  const res = await fetch(url);
  if (classifyResponse(res.status) === "not_found") return { kind: "not_found" };
  return { kind: "ok", body: await res.json() };
}

export const api = {
  ego: (u, limit = 300) => getJSON(`/api/ego/${encodeURIComponent(u)}?limit=${limit}`),
  community: (id, limit = 300) => getJSON(`/api/community/${id}?limit=${limit}`),
  centrality: (metric = "pagerank", limit = 50) =>
    getJSON(`/api/centrality?metric=${metric}&limit=${limit}`),
  centralPrivate: (limit = 50) => getJSON(`/api/central-private?limit=${limit}`),
  path: (a, b, maxHops = 6) =>
    getJSON(`/api/path?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&max_hops=${maxHops}`),
  analyze: async () => (await fetch("/api/analyze", { method: "POST" })).json(),
};
