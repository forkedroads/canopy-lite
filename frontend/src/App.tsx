import { useCallback, useEffect, useRef, useState } from "react";
import { api, Corpus, Item, Category, TreeNode, TreeObj, Placement, FsEntry, kindBadge, formatSize } from "./api";
import { highlight, renderMarkdown } from "./markdown";

type View = "library" | "organize" | "reader";

function countTreeLeaves(nodes: TreeNode[], placements: Placement[]): Map<string, number> {
  const m = new Map<string, number>();
  for (const p of placements) m.set(p.path, (m.get(p.path) || 0) + 1);
  return m;
}

function TreeView({ nodes, placements, counts, selected, onSelect }: { nodes: TreeNode[]; placements: Placement[]; counts: Map<string, number>; selected: string | null; onSelect: (path: string | null) => void }) {
  return (
    <ul className="text-sm">
      {nodes.map((n, i) => {
        if (n.children) {
          return (
            <li key={i} className="ml-2">
              <div className="flex items-center gap-1 py-0.5 text-slate-200"><span className="text-slate-500">▸</span><span>{n.name}</span></div>
              <div className="ml-4 border-l border-navy-700 pl-2"><TreeView nodes={n.children} placements={placements} counts={counts} selected={selected} onSelect={onSelect} /></div>
            </li>
          );
        }
        const c = n.path ? (counts.get(n.path) || 0) : 0;
        const active = n.path === selected;
        return (
          <li key={i} className="ml-2">
            <button onClick={() => onSelect(active ? null : n.path || null)} className={`w-full flex items-center justify-between py-0.5 rounded px-1 ${active ? "bg-navy-700 text-white" : "hover:bg-navy-800"}`}>
              <span className="text-slate-300">{n.name}</span>
              <span className="mono text-xs text-slate-500">{c}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export default function App() {
  const [view, setView] = useState<View>("library");
  const [corpora, setCorpora] = useState<Corpus[]>([]);
  const [selectedCorpusId, setSelectedCorpusId] = useState<string | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [selectedCategory, setSelectedCategory] = useState<string>("");
  const [treeObj, setTreeObj] = useState<TreeObj | null>(null);
  const [placements, setPlacements] = useState<Placement[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | "notes" | "bookmarks">("all");
  const [mode, setMode] = useState<"mock" | "live">("mock");
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [hasKey, setHasKey] = useState(false);
  const [selectedItem, setSelectedItem] = useState<Item | null>(null);
  const [targetPath, setTargetPath] = useState("");
  const [organizing, setOrganizing] = useState(false);
  const [progress, setProgress] = useState<{ step: string; percent: number; done: number; total: number } | null>(null);
  const [orgError, setOrgError] = useState<string | null>(null);
  const [showPrompts, setShowPrompts] = useState(false);
  const [prompts, setPrompts] = useState<{ id: string; template: string }[]>([]);
  const [promptEdits, setPromptEdits] = useState<Record<string, string>>({});
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [comparison, setComparison] = useState<{ from: string; to: string; moved: number; details: string } | null>(null);
  const [showPicker, setShowPicker] = useState(false);
  const [browsePath, setBrowsePath] = useState("");
  const [browseParent, setBrowseParent] = useState<string | null>(null);
  const [browseEntries, setBrowseEntries] = useState<FsEntry[]>([]);
  const [browseLoading, setBrowseLoading] = useState(false);
  const [browseError, setBrowseError] = useState<string | null>(null);
  const [selectedFolder, setSelectedFolder] = useState<string | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const loadCorpora = useCallback(async () => {
    try {
      const r = await api.listCorpora();
      setCorpora(r.corpora);
      if (!selectedCorpusId && r.corpora.length) setSelectedCorpusId(r.corpora[0].id);
    } catch { /* ignore */ }
    try { const m = await api.getMode(); setMode(m.mode as "mock" | "live"); setHasKey(m.has_key); } catch { /* ignore */ }
  }, [selectedCorpusId]);

  useEffect(() => { loadCorpora(); }, []);
  // ⌘K focuses search
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); searchRef.current?.focus(); searchRef.current?.select(); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);
  // Esc returns from reader
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape" && view === "reader") { setView("library"); setSelectedItem(null); } };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [view]);

  const loadCorpusData = useCallback(async (corpusId: string | null, category?: string) => {
    if (!corpusId) { setItems([]); setCategories([]); setTreeObj(null); setPlacements([]); setSelectedCategory(""); return; }
    try {
      const [catsRes, itemsRes] = await Promise.all([
        api.categories(corpusId).catch(() => ({ categories: [] as Category[] })),
        api.items(corpusId).catch(() => ({ items: [] as Item[] })),
      ]);
      setCategories(catsRes.categories || []);
      setItems(itemsRes.items || []);
      const wanted = category && category.trim() ? category.trim() : "";
      const first = catsRes.categories?.[0]?.name ?? "";
      const exists = catsRes.categories?.some((c) => c.name === wanted);
      const cat = exists ? wanted : first;
      if (cat) {
        setSelectedCategory(cat);
        const t = await api.tree(corpusId, cat).catch(() => null);
        if (t) { setTreeObj(t.tree); setPlacements(t.placements || []); }
        else { setTreeObj(null); setPlacements([]); }
      } else { setSelectedCategory(""); setTreeObj(null); setPlacements([]); }
    } catch { /* ignore */ }
  }, []);

  useEffect(() => { if (selectedCorpusId) loadCorpusData(selectedCorpusId, selectedCategory); }, [selectedCorpusId]);

  function selectCorpus(id: string) {
    setSelectedCorpusId(id);
    setView("library");
    setSelectedItem(null);
    setComparison(null);
    setSelectedFolder(null);
    setQuery("");
  }
  function handleSelectFolder(path: string | null) {
    setSelectedFolder(path);
    setView("library");
    setSelectedItem(null);
  }

  async function loadBrowse(path?: string) {
    setBrowseLoading(true); setBrowseError(null);
    try {
      const r = await api.fsList(path);
      setBrowsePath(r.path); setBrowseParent(r.parent); setBrowseEntries(r.entries);
    } catch (e) { setBrowseError(e instanceof Error ? e.message : "Could not list folder."); }
    finally { setBrowseLoading(false); }
  }
  function openPicker() {
    const start = targetPath.trim() ? targetPath.trim() : undefined;
    setShowPicker(true);
    loadBrowse(start);
  }
  function chooseBrowseFolder() {
    setTargetPath(browsePath);
    setShowPicker(false);
  }
  function chooseBrowseFile(p: string) {
    setTargetPath(p);
    setShowPicker(false);
  }

  // reload items for selected category placements display (placement per item)
  const itemsWithPlacement: Item[] = items.map((it) => {
    const p = placements.find((x) => x.item_id === it.id);
    return { ...it, placement: p?.path || "Uncategorized", confidence: p?.confidence };
  });

  // search + filter + folder
  const visibleItems = itemsWithPlacement.filter((it) => {
    if (selectedFolder && (it.placement || "Uncategorized") !== selectedFolder) return false;
    if (filter === "notes" && it.kind !== "note") return false;
    if (filter === "bookmarks" && it.kind !== "bookmark") return false;
    if (!query.trim()) return true;
    const q = query.toLowerCase();
    return ((it.title || "") + " " + (it.summary || "") + " " + (it.tags || []).join(" ")).toLowerCase().includes(q);
  });

  async function handleOrganize() {
    if (!targetPath.trim()) { setOrgError("Choose a folder path first."); return; }
    setOrganizing(true); setOrgError(null); setComparison(null); setProgress({ step: "Scanning…", percent: 0, done: 0, total: 0 });
    let cid: string | null = null;
    let stopPolling = false;
    try {
      const scan = await api.scan(targetPath.trim());
      cid = scan.corpus_id;
      setSelectedCorpusId(cid);
      // poll progress while organize runs
      const poll = async () => {
        while (!stopPolling) {
          try { const p = await api.progress(cid!); setProgress(p); } catch { /* ignore */ }
          await new Promise((r) => setTimeout(r, 700));
        }
      };
      const poller = poll();
      try {
        const org = await api.organize(cid);
        setCategories(org.categories || []);
        if (org.categories?.[0]?.name) setSelectedCategory(org.categories[0].name);
        await loadCorpusData(cid, org.categories?.[0]?.name);
        await loadCorpora();
        setView("library");
        setSelectedItem(null);
        setSelectedFolder(null);
        setProgress({ step: "Done", percent: 100, done: scan.scanned, total: scan.scanned });
      } finally {
        stopPolling = true;
        await poller.catch(() => {});
      }
    } catch (e) {
      stopPolling = true;
      setOrgError(e instanceof Error ? e.message : "Organizing failed.");
    } finally { setOrganizing(false); }
  }

  async function handleSelectCategory(catName: string) {
    if (!selectedCorpusId || !catName || catName === selectedCategory) return;
    // capture before placements for comparison
    const before = new Map(placements.map((p) => [p.item_id, p.path]));
    const fromCat = selectedCategory;
    setSelectedCategory(catName);
    setSelectedFolder(null);
    try {
      const r = await api.reorganize(selectedCorpusId, catName);
      setTreeObj(r.tree); setPlacements(r.placements || []);
      // compute moved
      const after = new Map((r.placements || []).map((p: Placement) => [p.item_id, p.path]));
      let moved = 0;
      let details = "";
      for (const [iid, bp] of before.entries()) {
        const ap = after.get(iid);
        if (ap && ap !== bp) { moved++; details = `${bp} → ${ap}`; }
      }
      setComparison({ from: fromCat, to: catName, moved, details: moved === 0 ? `Same placement for all ${before.size} items.` : details });
    } catch (e) {
      setOrgError(e instanceof Error ? e.message : "Re-organize failed.");
    }
  }

  async function handleRename(id: string) {
    if (!renameDraft.trim()) return;
    try { await api.renameCorpus(id, renameDraft.trim()); setRenamingId(null); await loadCorpora(); }
    catch (e) { setOrgError(e instanceof Error ? e.message : "Rename failed."); }
  }
  async function handleDelete(id: string) {
    if (!window.confirm("Delete this corpus? Files on disk are not touched.")) return;
    try { await api.deleteCorpus(id); if (selectedCorpusId === id) setSelectedCorpusId(null); await loadCorpora(); }
    catch (e) { setOrgError(e instanceof Error ? e.message : "Delete failed."); }
  }
  async function handleToggleMode(next: "mock" | "live") {
    try {
      if (next === "live" && !apiKeyInput.trim() && !hasKey) {
        const key = window.prompt("Enter your Ember API key (kept only in server memory, never saved):");
        if (!key) return;
        await api.setMode("live", key);
      } else {
        await api.setMode(next, next === "live" ? (apiKeyInput.trim() || undefined) : undefined);
      }
      const m = await api.getMode(); setMode(m.mode as "mock" | "live"); setHasKey(m.has_key); setApiKeyInput("");
    } catch (e) { setOrgError(e instanceof Error ? e.message : "Mode switch failed."); }
  }
  async function openPrompts() {
    try { const r = await api.prompts(); setPrompts(r.prompts); setPromptEdits(Object.fromEntries(r.prompts.map((p) => [p.id, p.template]))); setShowPrompts(true); }
    catch (e) { setOrgError("Could not load prompts."); }
  }
  async function savePrompts() {
    try {
      for (const p of prompts) { if (promptEdits[p.id] !== undefined && promptEdits[p.id] !== p.template) await api.putPrompt(p.id, promptEdits[p.id]); }
      setShowPrompts(false);
    } catch (e) { setOrgError(e instanceof Error ? e.message : "Save prompts failed."); }
  }
  function openItem(it: Item) { setSelectedItem(it); setView("reader"); }
  function resolveInternal(title: string) {
    const found = items.find((i) => i.title.toLowerCase() === title.toLowerCase());
    if (found) openItem(found);
    else {
      const partial = items.find((i) => i.title.toLowerCase().includes(title.toLowerCase().slice(0, 8)));
      if (partial) openItem(partial);
      else setQuery(title);
    }
  }

  const counts = treeObj ? countTreeLeaves(treeObj.tree, placements) : new Map<string, number>();
  const selectedCorpus = corpora.find((c) => c.id === selectedCorpusId);

  return (
    <div className="h-full flex flex-col bg-navy-950">
      <header className="h-14 shrink-0 flex items-center gap-4 px-4 border-b border-navy-800 bg-navy-900">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-md bg-navy-700 flex items-center justify-center text-accent text-lg">♣</div>
          <span className="font-semibold tracking-tight">Canopy</span>
          <span className="mono text-[11px] text-slate-500 hidden md:inline">notes · one tree</span>
        </div>
        <div className="flex-1 flex justify-center">
          <div className="relative w-full max-w-xl">
            <input ref={searchRef} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search titles, summaries, tags…  (⌘K)" className="w-full bg-navy-850 border border-navy-700 rounded-md px-3 py-1.5 text-sm outline-none focus:border-accent" />
            {query && <button onClick={() => setQuery("")} className="absolute right-2 top-1.5 text-slate-500 hover:text-slate-200 text-xs">Clear</button>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => handleToggleMode("mock")} className={`px-2 py-1 text-xs rounded ${mode === "mock" ? "bg-accent-dim text-white" : "bg-navy-800 text-slate-300"}`}>Mock</button>
          <button onClick={() => handleToggleMode("live")} className={`px-2 py-1 text-xs rounded ${mode === "live" ? "bg-accent-dim text-white" : "bg-navy-800 text-slate-300"}`}>Live</button>
          <span className="mono text-[11px] text-slate-500">{mode}</span>
        </div>
      </header>
      <div className="flex flex-1 min-h-0">
        <aside className="w-64 shrink-0 border-r border-navy-800 bg-navy-900 flex flex-col">
          <div className="flex-1 overflow-y-auto p-2">
            <div className="text-[11px] uppercase tracking-wide text-slate-500 px-2 py-1">Collections</div>
            {corpora.length === 0 && <div className="text-xs text-slate-500 px-2">No collections yet. Organize a folder to begin.</div>}
            {corpora.map((c) => {
              const active = c.id === selectedCorpusId;
              const isThis = c.id === selectedCorpusId;
              return (
                <div key={c.id} className={`mb-1 rounded-md ${active ? "bg-navy-800" : ""}`}>
                  <div className="flex items-center gap-1 px-2 py-1">
                    <button onClick={() => selectCorpus(c.id)} className="flex items-center gap-1 flex-1 text-left text-sm"><span>📁</span><span className="truncate">{c.name}</span><span className="mono text-[11px] text-slate-500">{c.item_count ?? 0}</span></button>
                    {isThis && renamingId === c.id ? (
                      <span className="flex items-center gap-1"><input value={renameDraft} onChange={(e) => setRenameDraft(e.target.value)} className="w-24 bg-navy-950 border border-navy-600 rounded px-1 py-0.5 text-xs" autoFocus onKeyDown={(e) => e.key === "Enter" && handleRename(c.id)} /><button onClick={() => handleRename(c.id)} className="text-xs text-accent-soft">✓</button></span>
                    ) : (
                      <span className="flex items-center gap-1 opacity-70">
                        <button title="Rename" onClick={() => { setRenamingId(c.id); setRenameDraft(c.name); }} className="text-xs">✎</button>
                        <button title="Delete" onClick={() => handleDelete(c.id)} className="text-xs">🗑</button>
                      </span>
                    )}
                  </div>
                  {active && treeObj && (
                    <div className="pl-4 py-1"><TreeView nodes={treeObj.tree} placements={placements} counts={counts} selected={selectedFolder} onSelect={handleSelectFolder} /></div>
                  )}
                </div>
              );
            })}
          </div>
          <div className="border-t border-navy-800 p-3">
            <div className="text-[11px] uppercase tracking-wide text-slate-500 mb-2">AI Ember</div>
            <button onClick={() => { setView("organize"); setSelectedItem(null); }} className="w-full text-left bg-accent-dim hover:bg-accent text-white rounded-md px-2 py-1.5 text-sm mb-1">Organize with Ember</button>
            <button onClick={() => { setView("library"); setSelectedItem(null); }} className="w-full text-left bg-navy-800 hover:bg-navy-700 rounded-md px-2 py-1.5 text-sm mb-1">Browse library</button>
            <button onClick={openPrompts} className="w-full text-left bg-navy-800 hover:bg-navy-700 rounded-md px-2 py-1.5 text-sm">Re-organize / Prompts</button>
            <div className="text-[11px] text-slate-500 mt-2">Original files are untouched. Only the view changes.</div>
          </div>
        </aside>
        <main className="flex-1 min-w-0 overflow-y-auto bg-navy-950">
          {orgError && (
            <div className="m-4 border border-red-900 bg-red-950/40 rounded-md p-3 text-sm">
              <div className="font-medium text-red-200">Something went wrong</div>
              <div className="mono text-xs text-red-300/90 mt-1 whitespace-pre-wrap">{orgError}</div>
              <div className="mt-2 flex gap-2"><button onClick={() => handleOrganize()} className="px-2 py-1 bg-red-900 rounded text-xs">Retry</button><button onClick={() => setOrgError(null)} className="px-2 py-1 bg-navy-800 rounded text-xs">Dismiss</button></div>
            </div>
          )}
          {view === "organize" && (
            <section className="p-4 max-w-2xl">
              <h2 className="text-lg font-semibold mb-1">Organize with Ember</h2>
              <p className="text-sm text-slate-400 mb-3">Target Scope — pick a folder below. Files never move; only the view changes.</p>
              <div className="bg-navy-900 border border-navy-800 rounded-lg p-4">
                <label className="block text-xs text-slate-400 mb-1">Target Scope</label>
                <select className="w-full bg-navy-850 border border-navy-700 rounded-md px-2 py-1.5 text-sm mb-2" value={targetPath && corpora.some((c) => c.source_path === targetPath) ? targetPath : targetPath ? "local" : "sources"} onChange={(e) => { const v = e.target.value; if (v === "sources") setTargetPath(""); else if (v === "local") setTargetPath(""); else setTargetPath(v); }}>
                  <option value="sources">Your sources</option>
                  {corpora.map((c) => <option key={c.id} value={c.source_path}>{c.name} — {c.source_path}</option>)}
                  <option value="local">Local folder…</option>
                </select>
                <div className="flex gap-2 mb-3">
                  <input value={targetPath} onChange={(e) => setTargetPath(e.target.value)} placeholder="/Users/you/notes  (folder) or /Users/you/links.csv" className="flex-1 bg-navy-850 border border-navy-700 rounded-md px-2 py-1.5 text-sm mono" />
                  <button type="button" onClick={openPicker} className="px-3 py-1.5 bg-navy-800 hover:bg-navy-700 rounded-md text-sm whitespace-nowrap">Choose folder…</button>
                </div>
                <button disabled={organizing} onClick={handleOrganize} className="bg-accent-dim hover:bg-accent disabled:opacity-50 text-white rounded-md px-3 py-1.5 text-sm">{organizing ? "Organizing…" : "Organize"}</button>
                {organizing && progress && (
                  <div className="mt-3 bg-navy-850 border border-navy-700 rounded-md p-3 text-sm">
                    <div className="flex justify-between text-xs text-slate-400"><span>{progress.step}</span><span className="mono">{progress.percent}% · {progress.done}/{progress.total || "…"}</span></div>
                    <div className="h-1.5 bg-navy-800 rounded mt-2"><div className="h-1.5 bg-accent rounded" style={{ width: `${progress.percent}%` }} /></div>
                    <div className="text-[11px] text-slate-500 mt-1">Real progress from the server — no timers.</div>
                  </div>
                )}
              </div>
            </section>
          )}
          {view === "reader" && selectedItem && (
            <section className="p-4 max-w-4xl">
              <div className="flex items-center gap-2 mb-3">
                <button onClick={() => { setView("library"); setSelectedItem(null); }} className="px-2 py-1 bg-navy-800 rounded text-xs">▾ Minimize <span className="mono text-slate-500">(Esc)</span></button>
                <span className="text-xs bg-navy-800 rounded px-2 py-0.5">{kindBadge(selectedItem.kind)}</span>
                <span className="mono text-xs text-slate-500">{selectedItem.placement || ""}</span>
              </div>
              <h2 className="text-xl font-semibold mb-1">{selectedItem.title}</h2>
              {selectedItem.summary && <p className="text-sm text-slate-400 mb-3">{selectedItem.summary}</p>}
              {selectedItem.kind === "bookmark" && selectedItem.url && <a href={selectedItem.url} target="_blank" rel="noreferrer" className="text-accent-soft underline text-sm">{selectedItem.url}</a>}
              <div className="bg-navy-900 border border-navy-800 rounded-lg p-4 mt-3">
                {selectedItem.kind === "note" && renderMarkdown(selectedItem.content || selectedItem.excerpt || "", resolveInternal)}
                {selectedItem.kind === "pdf" && <iframe title="pdf" src={api.fileUrl(selectedItem.id)} className="w-full h-[70vh] bg-white rounded" />}
                {selectedItem.kind === "image" && <img src={api.fileUrl(selectedItem.id)} alt={selectedItem.title} className="max-h-[70vh] rounded" />}
                {selectedItem.kind === "bookmark" && <div className="text-sm text-slate-300 whitespace-pre-wrap">{renderMarkdown(selectedItem.excerpt || selectedItem.content || "", resolveInternal)}</div>}
              </div>
              <div className="flex flex-wrap gap-1 mt-3">{(selectedItem.tags || []).map((t) => <span key={t} className="text-xs bg-navy-800 rounded-full px-2 py-0.5 text-slate-300">{t}</span>)}</div>
            </section>
          )}
          {view === "library" && (
            <section className="p-4">
              <div className="flex flex-wrap items-center gap-2 mb-3">
                <span className="text-sm text-slate-400">Re-organize Tree</span>
                <select value={selectedCategory} onChange={(e) => handleSelectCategory(e.target.value)} className="bg-navy-850 border border-navy-700 rounded-md px-2 py-1.5 text-sm">
                  {categories.length === 0 && <option value="">Organize by…</option>}
                  {categories.map((c) => <option key={c.name} value={c.name}>{c.name}</option>)}
                </select>
                {selectedCorpus && <span className="mono text-[11px] text-slate-500">{selectedCorpus.name} · {items.length} items</span>}
                {selectedFolder && <button onClick={() => setSelectedFolder(null)} className="mono text-[11px] bg-navy-800 rounded px-2 py-0.5 hover:bg-navy-700">📂 {selectedFolder} ✕ clear</button>}
              </div>
              {comparison && (
                <div className="mb-3 bg-navy-900 border border-accent-dim/40 rounded-md p-3 text-sm flex justify-between">
                  <span><strong>Before / after:</strong> {comparison.from} → {comparison.to} — {comparison.moved} items moved. <span className="mono text-xs text-slate-400">{comparison.details}</span></span>
                  <button onClick={() => setComparison(null)} className="text-xs text-slate-400 hover:text-white">✕ Dismiss</button>
                </div>
              )}
              <div className="flex gap-1 mb-3">
                {(["all", "notes", "bookmarks"] as const).map((f) => (
                  <button key={f} onClick={() => setFilter(f)} className={`px-2 py-1 text-xs rounded capitalize ${filter === f ? "bg-accent-dim text-white" : "bg-navy-800 text-slate-300"}`}>{f}</button>
                ))}
              </div>
              {items.length === 0 ? (
                <div className="bg-navy-900 border border-navy-800 rounded-lg p-6 text-sm text-slate-400">
                  <p>0 items waiting to be organized — Notes and bookmarks, one tree. Nothing moves.</p>
                  <p className="mt-1">Go to <button onClick={() => setView("organize")} className="underline text-accent-soft">Organize with Ember → Target Scope → Local folder…</button> and pick a real folder.</p>
                </div>
              ) : categories.length === 0 ? (
                <div className="bg-navy-900 border border-navy-800 rounded-lg p-6 text-sm">
                  <p className="text-slate-200">{items.length} items waiting to be organized — Notes and bookmarks, one tree. Nothing moves.</p>
                  <button onClick={() => setView("organize")} className="mt-2 bg-accent-dim text-white rounded-md px-3 py-1.5 text-sm">Organize with Ember</button>
                </div>
              ) : visibleItems.length === 0 ? (
                <div className="text-sm text-slate-500">No results for “{query}”. Try a broader term like “pasta” or clear the search.</div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                  {visibleItems.map((it) => (
                    <button key={it.id} onClick={() => openItem(it)} className="text-left bg-navy-900 border border-navy-800 rounded-lg p-3 hover:border-navy-600">
                      <div className="flex items-center gap-2 text-xs text-slate-400">
                        <span className="bg-navy-800 rounded px-1.5 py-0.5">{kindBadge(it.kind)}</span>
                        <span className="mono">{it.kind === "bookmark" ? (it.domain || "—") : it.kind === "image" ? formatSize(it.file_size) : `${it.word_count} words`}</span>
                        {it.confidence && <span className="mono text-[11px] text-slate-500">{it.confidence}</span>}
                      </div>
                      <div className="font-medium mt-1 leading-snug">{highlight(it.title, query)}</div>
                      <div className="text-sm text-slate-400 line-clamp-2 mt-0.5">{highlight(it.summary || it.excerpt || "", query)}</div>
                      <div className="flex flex-wrap gap-1 mt-2">{(it.tags || []).map((t) => <span key={t} className="text-[11px] bg-navy-800 rounded-full px-2 py-0.5 text-slate-300">{highlight(t, query)}</span>)}</div>
                      <div className="mono text-[11px] text-slate-500 mt-2 truncate">{it.placement || ""}</div>
                    </button>
                  ))}
                </div>
              )}
            </section>
          )}
        </main>
      </div>
      {showPicker && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-navy-900 border border-navy-700 rounded-lg w-full max-w-xl max-h-[80vh] flex flex-col p-4">
            <div className="flex justify-between items-center mb-2"><h3 className="font-semibold">Choose folder or CSV</h3><button onClick={() => setShowPicker(false)} className="text-xs">✕</button></div>
            <div className="flex items-center gap-2 mb-2">
              {browseParent && <button onClick={() => loadBrowse(browseParent)} className="px-2 py-1 bg-navy-800 rounded text-xs">← Up</button>}
              <button onClick={() => loadBrowse()} className="px-2 py-1 bg-navy-800 rounded text-xs">Home</button>
              <span className="mono text-xs text-slate-400 truncate flex-1">{browsePath}</span>
            </div>
            {browseError && <div className="mono text-xs text-red-300 mb-2">{browseError}</div>}
            {browseLoading ? <div className="text-sm text-slate-400">Loading…</div> : (
              <div className="flex-1 overflow-y-auto border border-navy-800 rounded-md">
                {browseEntries.length === 0 && <div className="p-3 text-sm text-slate-500">No folders or CSV files here.</div>}
                {browseEntries.map((e) => (
                  <div key={e.path} className="flex items-center justify-between px-3 py-2 border-b border-navy-800 last:border-0 hover:bg-navy-850">
                    <button onClick={() => e.is_dir ? loadBrowse(e.path) : chooseBrowseFile(e.path)} className="text-left text-sm truncate"><span className="mr-2">{e.is_dir ? "📁" : "📄"}</span>{e.name}</button>
                    {!e.is_dir && <button onClick={() => chooseBrowseFile(e.path)} className="text-xs text-accent-soft ml-2">Use CSV</button>}
                  </div>
                ))}
              </div>
            )}
            <p className="text-[11px] text-slate-500 mt-2">Click a folder to open it. “Use this folder” selects the folder shown above; for a single CSV, click the file.</p>
            <div className="flex gap-2 justify-end mt-2">
              <button onClick={() => setShowPicker(false)} className="px-3 py-1.5 bg-navy-800 rounded text-sm">Cancel</button>
              <button onClick={chooseBrowseFolder} className="px-3 py-1.5 bg-accent-dim text-white rounded text-sm">Use this folder</button>
            </div>
          </div>
        </div>
      )}
      {showPrompts && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-navy-900 border border-navy-700 rounded-lg w-full max-w-3xl max-h-[85vh] overflow-y-auto p-4">
            <div className="flex justify-between items-center mb-2"><h3 className="font-semibold">Re-organize / Prompts</h3><button onClick={() => setShowPrompts(false)} className="text-xs">✕</button></div>
            <p className="text-xs text-slate-400 mb-3">Step 2–4 templates are seeded from prompts.md; the database copy is source of truth. Edits change the next organize run without redeploying.</p>
            {prompts.map((p) => (
              <div key={p.id} className="mb-3">
                <label className="text-xs mono text-slate-400">Prompt {p.id}</label>
                <textarea value={promptEdits[p.id] ?? p.template} onChange={(e) => setPromptEdits({ ...promptEdits, [p.id]: e.target.value })} rows={8} className="w-full bg-navy-950 border border-navy-700 rounded-md p-2 text-xs mono" />
              </div>
            ))}
            <div className="flex gap-2 justify-end"><button onClick={() => setShowPrompts(false)} className="px-3 py-1.5 bg-navy-800 rounded text-sm">Cancel</button><button onClick={savePrompts} className="px-3 py-1.5 bg-accent-dim text-white rounded text-sm">Save prompts</button></div>
          </div>
        </div>
      )}
    </div>
  );
}

