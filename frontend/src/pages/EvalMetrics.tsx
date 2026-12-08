import { useEffect, useState } from "react";
import { api, ApiError } from "../api";

interface Report {
  timestamp: string;
  config: Record<string, string | number>;
  retrieval: Record<"vector" | "fulltext" | "hybrid", { recall_at_5: number; mrr: number }>;
  guardrails: { injection_block_rate: number; false_positive_rate: number; pii_masking_accuracy: number; missed_attacks: string[] };
  isolation: { n: number; leak_rate: number; no_answer_rate: number };
  answers: {
    n: number; keyword_accuracy: number; citation_rate: number; citation_precision: number; errors: number;
    latency_ms: {
      cold: { ttft_p50: number; ttft_p95: number; total_p50: number; total_p95: number };
      cached: { hit_rate: number; total_p50: number; total_p95: number };
    };
  };
}

const pct = (x: number) => `${(x * 100).toFixed(1)}%`;

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="card">
      <p className="text-xs uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
    </div>
  );
}

export default function EvalMetrics() {
  const [r, setR] = useState<Report | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api<Report>("/eval/latest").then(setR).catch((e) => setErr(e instanceof ApiError ? e.message : String(e)));
  }, []);
  if (err) return <p className="p-6 text-slate-500">{err}</p>;
  if (!r) return null;
  const lat = r.answers.latency_ms;
  return (
    <div className="mx-auto max-w-5xl space-y-6 overflow-y-auto p-6">
      <p className="text-sm text-slate-500">
        報告時間 {new Date(r.timestamp).toLocaleString()} · 模型 <code>{r.config.chat_model}</code> · 向量 <code>{r.config.embedding_model}</code>
      </p>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Hybrid Recall@5" value={pct(r.retrieval.hybrid.recall_at_5)} hint={`MRR ${r.retrieval.hybrid.mrr.toFixed(3)}`} />
        <Stat label="答案關鍵字正確率" value={pct(r.answers.keyword_accuracy)} hint={`引用率 ${pct(r.answers.citation_rate)} · 引用正確 ${pct(r.answers.citation_precision)}`} />
        <Stat label="跨部門洩漏率" value={pct(r.isolation.leak_rate)} hint={`${r.isolation.n} 題隔離測試`} />
        <Stat label="Injection 攔截率" value={pct(r.guardrails.injection_block_rate)} hint={`誤擋 ${pct(r.guardrails.false_positive_rate)}`} />
      </div>
      <div className="card p-0">
        <table className="w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr><th className="th">檢索模式</th><th className="th text-right">Recall@5</th><th className="th text-right">MRR</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {(["vector", "fulltext", "hybrid"] as const).map((m) => (
              <tr key={m}><td className="td">{m}</td>
                <td className="td text-right tabular-nums">{pct(r.retrieval[m].recall_at_5)}</td>
                <td className="td text-right tabular-nums">{r.retrieval[m].mrr.toFixed(3)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="TTFT p50（冷）" value={`${lat.cold.ttft_p50} ms`} hint={`p95 ${lat.cold.ttft_p95} ms`} />
        <Stat label="總延遲 p50（冷）" value={`${lat.cold.total_p50} ms`} hint={`p95 ${lat.cold.total_p95} ms`} />
        <Stat label="總延遲 p50（快取）" value={`${lat.cached.total_p50} ms`} hint={`命中率 ${pct(lat.cached.hit_rate)}`} />
        <Stat label="PII 遮罩正確率" value={pct(r.guardrails.pii_masking_accuracy)} />
      </div>
    </div>
  );
}
