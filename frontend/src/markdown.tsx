import React from "react";

export function highlight(text: string, query: string): React.ReactNode {
  if (!query || !text) return text;
  const q = query.trim();
  if (q.length < 2) return text;
  const idx = text.toLowerCase().indexOf(q.toLowerCase());
  if (idx === -1) return text;
  const parts: React.ReactNode[] = [];
  let start = 0;
  let lower = text.toLowerCase();
  let ql = q.toLowerCase();
  while (true) {
    const i = lower.indexOf(ql, start);
    if (i === -1) break;
    parts.push(text.slice(start, i));
    parts.push(<mark key={i}>{text.slice(i, i + q.length)}</mark>);
    start = i + q.length;
  }
  parts.push(text.slice(start));
  return <>{parts}</>;
}

export function renderInline(text: string, onInternal: (title: string) => void): React.ReactNode[] {
  // handle **bold**, *italic*, `code`, [text](url), [[WikiLink]]
  const nodes: React.ReactNode[] = [];
  // split by code spans first
  const codeSplit = text.split(/(`[^`]+`)/g);
  codeSplit.forEach((chunk, ci) => {
    if (/^`[^`]+`$/.test(chunk)) {
      nodes.push(<code key={`c-${ci}`}>{chunk.slice(1, -1)}</code>);
      return;
    }
    // wiki links [[...]]
    const wikiSplit = chunk.split(/(\[\[[^\]]+\]\])/g);
    wikiSplit.forEach((w, wi) => {
      if (/^\[\[[^\]]+\]\]$/.test(w)) {
        const inner = w.slice(2, -2).trim();
        nodes.push(<button key={`w-${ci}-${wi}`} className="underline text-accent-soft" onClick={() => onInternal(inner)}>{inner}</button>);
        return;
      }
      // markdown links [text](url)
      const linkSplit = w.split(/(\[[^\]]+\]\([^)]+\))/g);
      linkSplit.forEach((part, li) => {
        const m = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (m) {
          const [, label, href] = m;
          const isWeb = /^https?:\/\//.test(href) || href.startsWith("#");
          if (isWeb || href.startsWith("mailto:")) {
            nodes.push(<a key={`l-${ci}-${wi}-${li}`} href={href} target="_blank" rel="noreferrer">{label}</a>);
          } else {
            nodes.push(<button key={`l-${ci}-${wi}-${li}`} className="underline text-accent-soft" onClick={() => onInternal(label)}>{label}</button>);
          }
          return;
        }
        // bold
        const boldSplit = part.split(/(\*\*[^*]+\*\*)/g);
        boldSplit.forEach((b, bi) => {
          if (/^\*\*[^*]+\*\*$/.test(b)) {
            nodes.push(<strong key={`b-${ci}-${wi}-${li}-${bi}`}>{b.slice(2, -2)}</strong>);
            return;
          }
          const italSplit = b.split(/(\*[^*]+\*)/g);
          italSplit.forEach((it, ii) => {
            if (/^\*[^*]+\*$/.test(it) && it.length > 2) {
              nodes.push(<em key={`i-${ci}-${wi}-${li}-${bi}-${ii}`}>{it.slice(1, -1)}</em>);
            } else if (it) {
              nodes.push(<React.Fragment key={`t-${ci}-${wi}-${li}-${bi}-${ii}`}>{it}</React.Fragment>);
            }
          });
        });
      });
    });
  });
  return nodes;
}

export function renderMarkdown(md: string, onInternal: (title: string) => void): React.ReactNode {
  const lines = md.split("\n");
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];
  let inCode = false;
  let codeBuf: string[] = [];
  const flushList = (keyBase: string) => {
    if (listItems.length) {
      blocks.push(<ul key={keyBase + "-ul"}>{listItems.map((li, i) => <li key={i}>{renderInline(li, onInternal)}</li>)}</ul>);
      listItems = [];
    }
  };
  lines.forEach((line, idx) => {
    const key = `b${idx}`;
    if (line.trim() === "```") {
      if (!inCode) { inCode = true; codeBuf = []; }
      else { blocks.push(<pre key={key}><code>{codeBuf.join("\n")}</code></pre>); inCode = false; }
      return;
    }
    if (inCode) { codeBuf.push(line); return; }
    if (/^\s*[-*]\s+/.test(line)) { listItems.push(line.replace(/^\s*[-*]\s+/, "")); return; }
    if (/^\s*\d+\.\s+/.test(line)) { listItems.push(line.replace(/^\s*\d+\.\s+/, "")); return; }
    flushList(key);
    if (line.startsWith("# ")) blocks.push(<h1 key={key}>{renderInline(line.slice(2), onInternal)}</h1>);
    else if (line.startsWith("## ")) blocks.push(<h2 key={key}>{renderInline(line.slice(3), onInternal)}</h2>);
    else if (line.startsWith("### ")) blocks.push(<h3 key={key}>{renderInline(line.slice(4), onInternal)}</h3>);
    else if (line.startsWith("> ")) blocks.push(<blockquote key={key}>{renderInline(line.slice(2), onInternal)}</blockquote>);
    else if (!line.trim()) blocks.push(<div key={key} className="h-2" />);
    else blocks.push(<p key={key}>{renderInline(line, onInternal)}</p>);
  });
  flushList("end-list");
  if (inCode && codeBuf.length) blocks.push(<pre key="tail-code"><code>{codeBuf.join("\n")}</code></pre>);
  return <div className="md-body">{blocks}</div>;
}
