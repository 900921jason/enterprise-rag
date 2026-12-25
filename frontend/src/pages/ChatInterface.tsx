import { Fragment, useRef, useState } from "react";
import { streamChat, type Done, type Source } from "../api";

interface Turn { q: string; answer: string; sources: Source[]; done?: Done; error?: string }

/** Turns "[1]" / "[2][3]" in the answer into buttons that highlight the source. */
function Cited({ text, onCite }: { text: string; onCite: (n: number) => void }) {
  const parts = text.split(/(\[\d+\])/g);
  return (
    <>
      {parts.map((p, i) => {
        const m = /^\[(\d+)\]$/.exec(p);
        return m ? (
          <button key={i} onClick={() => onCite(Number(m[1]))}
            className="mx-0.5 rounded bg-sky-100 px-1 text-xs font-semibold text-sky-800 hover:bg-sky-200">
            {m[1]}
          </button>
        ) : <Fragment key={i}>{p}</Fragment>;
      })}
    </>
  );
}

export default function ChatInterface() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState<{ turn: number; n: number } | null>(null);
  const abort = useRef<AbortController | null>(null);

  const update = (i: number, f: (t: Turn) => Turn) => setTurns((ts) => ts.map((t, j) => (j === i ? f(t) : t)));

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const query = q.trim();
    if (!query || busy) return;
    const i = turns.length;
    setTurns((ts) => [...ts, { q: query, answer: "", sources: [] }]);
    setQ("");
    setBusy(true);
    setActive(null);
    abort.current = new AbortController();
    try {
      await streamChat(query, {
        onSources: (sources) => update(i, (t) => ({ ...t, sources })),
        onToken: (tok) => update(i, (t) => ({ ...t, answer: t.answer + tok })),
        // The server attaches citations after generation; swap in the annotated answer.
        onCitations: (answer) => update(i, (t) => ({ ...t, answer })),
        onDone: (done) => update(i, (t) => ({ ...t, done })),
        onError: (code, message) => update(i, (t) => ({ ...t, error: `${code}: ${message}` })),
      }, abort.current.signal);
    } catch (err) {
      const error = (err as Error).name === "AbortError" ? "已停止" : String(err);
      update(i, (t) => ({ ...t, error }));
    } finally {
      setBusy(false);
    }
  }

  const last = active ? turns[active.turn] : turns[turns.length - 1];
  const shownSources = last?.sources ?? [];

  return (
    <div className="grid h-full grid-cols-[1fr_380px]">
      <section className="flex min-h-0 flex-col">
        <div className="flex-1 space-y-6 overflow-y-auto p-6">
          {turns.length === 0 && (
            <p className="mt-20 text-center text-slate-400">詢問公司內部文件，例如「MES 正式環境什麼時候可以部署？」</p>
          )}
          {turns.map((t, i) => (
            <div key={i} className="space-y-2">
              <div className="ml-auto w-fit max-w-[80%] rounded-lg bg-slate-900 px-4 py-2 text-white">{t.q}</div>
              <div className="w-fit max-w-[85%] whitespace-pre-wrap rounded-lg border border-slate-200 bg-white px-4 py-3">
                {t.answer ? <Cited text={t.answer} onCite={(n) => setActive({ turn: i, n })} />
                  : !t.error && <span className="animate-pulse text-slate-400">檢索中…</span>}
                {t.error && <p className="text-sm text-red-600">{t.error}</p>}
              </div>
              {t.done && (
                <p className="text-xs text-slate-400">
                  TTFT {t.done.ttft_ms ?? "–"} ms · 總計 {t.done.total_latency_ms} ms
                  {t.done.cache_hit && " · 快取命中"}
                  {t.done.guardrail && <span className="text-amber-600"> · 已攔截（{t.done.guardrail}）</span>}
                </p>
              )}
            </div>
          ))}
        </div>
        <form onSubmit={ask} className="flex gap-2 border-t border-slate-200 bg-white p-4">
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="輸入問題…" maxLength={2000} />
          {busy ? <button type="button" className="btn-ghost" onClick={() => abort.current?.abort()}>停止</button>
            : <button className="btn-primary">送出</button>}
        </form>
      </section>
      <aside className="overflow-y-auto border-l border-slate-200 bg-white p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-600">引用來源</h2>
        {shownSources.length === 0 && <p className="text-sm text-slate-400">尚無來源</p>}
        <ol className="space-y-3">
          {shownSources.map((s) => (
            <li key={s.chunk_id} className={`rounded-md border p-3 text-sm transition ${
              active?.n === s.n ? "border-sky-400 bg-sky-50 ring-2 ring-sky-200" : "border-slate-200"}`}>
              <div className="mb-1 flex items-center gap-2">
                <span className="rounded bg-sky-100 px-1.5 text-xs font-semibold text-sky-800">{s.n}</span>
                <span className="font-medium">{s.title}</span>
                <span className="ml-auto text-xs text-slate-400">{s.department}{s.page ? ` · p.${s.page}` : ""}</span>
              </div>
              <p className="line-clamp-6 whitespace-pre-wrap text-slate-600">{s.snippet}</p>
            </li>
          ))}
        </ol>
      </aside>
    </div>
  );
}
