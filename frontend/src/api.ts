export type Corpus = { id: string; name: string; source_path: string; source_type: string; created_at: string; item_count?: number };
export type Item = {
  id: string; corpus_id: string; kind: string; title: string; excerpt: string; content: string;
  url: string | null; date: string | null; summary: string; tags: string[]; attributes: Record<string, unknown>;
  file_path: string | null; file_size: number | null; word_count: number; domain: string | null; source_file: string | null;
  placement?: string; confidence?: string;
};
export type Category = { name: string; description: string; example_tags: string[] };
export type TreeNode = { name: string; path?: string; tags?: string[]; children?: TreeNode[] };
export type TreeObj = { category: string; tree: TreeNode[] };
export type Placement = { item_id: string; path: string; confidence: string };
export type FsEntry = { name: string; path: string; is_dir: boolean };

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = await res.text();
    try { const j = JSON.parse(msg); msg = j.detail || msg; } catch { /* keep raw */ }
    throw new Error(msg || `Request failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetch("/api/v1/health").then(handle<{ status: string; mode: string; model: string }>),
  listCorpora: () => fetch("/api/v1/corpora").then(handle<{ corpora: Corpus[] }>),
  getCorpus: (id: string) => fetch(`/api/v1/corpora/${id}`).then(handle<{ corpus: Corpus; categories: Category[] }>),
  renameCorpus: (id: string, name: string) => fetch(`/api/v1/corpora/${id}/rename`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) }).then(handle<{ corpus: Corpus }>),
  deleteCorpus: (id: string) => fetch(`/api/v1/corpora/${id}`, { method: "DELETE" }).then(handle<{ deleted: boolean }>),
  scan: (path: string) => fetch("/api/v1/scan", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path }) }).then(handle<{ corpus_id: string; corpus: Corpus; scanned: number; skipped: number; items: Item[] }>),
  organize: (corpus_id: string) => fetch("/api/v1/organize", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ corpus_id }) }).then(handle<{ corpus_id: string; categories: Category[]; trees: unknown; item_count: number }>),
  categories: (corpus_id: string) => fetch(`/api/v1/corpora/${corpus_id}/categories`).then(handle<{ categories: Category[] }>),
  tree: (corpus_id: string, category: string) => fetch(`/api/v1/corpora/${corpus_id}/tree?category=${encodeURIComponent(category)}`).then(handle<{ tree: TreeObj; placements: Placement[]; category: string }>),
  reorganize: (corpus_id: string, category: string) => fetch(`/api/v1/corpora/${corpus_id}/reorganize`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ category }) }).then(handle<{ category: string; tree: TreeObj; placements: Placement[]; categories: Category[] }>),
  items: (corpus_id?: string, category?: string, search?: string) => {
    const q = new URLSearchParams();
    if (corpus_id) q.set("corpus_id", corpus_id);
    if (category) q.set("category", category);
    if (search) q.set("search", search);
    const s = q.toString() ? `?${q.toString()}` : "";
    return fetch(`/api/v1/items${s}`).then(handle<{ items: Item[] }>);
  },
  item: (id: string) => fetch(`/api/v1/items/${id}`).then(handle<Item>),
  fileUrl: (id: string) => `/api/v1/items/${id}/file`,
  prompts: () => fetch("/api/v1/prompts").then(handle<{ prompts: { id: string; template: string }[] }>),
  putPrompt: (id: string, template: string) => fetch(`/api/v1/prompts/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ template }) }).then(handle<{ id: string; template: string }>),
  getMode: () => fetch("/api/v1/mode").then(handle<{ mode: string; has_key: boolean }>),
  setMode: (mode: string, api_key?: string) => fetch("/api/v1/mode", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode, api_key }) }).then(handle<{ mode: string; has_key: boolean }>),
  progress: (corpus_id: string) => fetch(`/api/v1/organize/progress/${corpus_id}`).then(handle<{ step: string; percent: number; done: number; total: number }>),
  fsList: (path?: string) => { const q = path ? `?${new URLSearchParams({ path }).toString()}` : ""; return fetch(`/api/v1/fs/list${q}`).then(handle<{ path: string; parent: string | null; entries: FsEntry[] }>); },
  fsHome: () => fetch("/api/v1/fs/home").then(handle<{ home: string }>),
};

export function kindBadge(kind: string): string {
  if (kind === "note") return ".md Note";
  if (kind === "pdf") return "PDF";
  if (kind === "image") return "Image";
  if (kind === "bookmark") return "Bookmark";
  return kind;
}

export function formatSize(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
