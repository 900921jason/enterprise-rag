import { useCallback, useEffect, useState } from "react";
import { api, type Department, type Doc, type Principal } from "../api";

const BADGE: Record<Doc["status"], string> = {
  PENDING: "bg-slate-100 text-slate-600",
  PROCESSING: "bg-amber-100 text-amber-800",
  READY: "bg-emerald-100 text-emerald-800",
  FAILED: "bg-red-100 text-red-700",
};

export default function DocManager({ me }: { me: Principal }) {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [dept, setDept] = useState<Department>(me.department);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => api<Doc[]>("/docs").then(setDocs).catch((e) => setMsg(e.message)), []);
  useEffect(() => { load(); }, [load]);

  // Poll while anything is still being ingested.
  const inFlight = docs.some((d) => d.status === "PENDING" || d.status === "PROCESSING");
  useEffect(() => {
    if (!inFlight) return;
    const id = setInterval(load, 2000);
    return () => clearInterval(id);
  }, [inFlight, load]);

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    form.append("department", dept);
    try {
      const r = await api<{ task_id: string }>("/docs/upload", { method: "POST", body: form });
      setMsg(`已排入處理佇列（task ${r.task_id.slice(0, 8)}）`);
      setFile(null);
      (e.target as HTMLFormElement).reset();
      load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "上傳失敗");
    }
  }

  const targets: Department[] = me.department === "public" ? ["public"] : [me.department, "public"];
  return (
    <div className="mx-auto max-w-5xl space-y-6 overflow-y-auto p-6">
      {me.can_upload && (
        <form onSubmit={upload} className="card flex flex-wrap items-end gap-3">
          <div className="flex-1">
            <label className="label" htmlFor="file">上傳文件（PDF / Markdown / TXT）</label>
            <input id="file" type="file" accept=".pdf,.md,.markdown,.txt" className="input"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div>
            <label className="label" htmlFor="dept">部門</label>
            <select id="dept" className="input" value={dept} onChange={(e) => setDept(e.target.value as Department)}>
              {targets.map((d) => <option key={d}>{d}</option>)}
            </select>
          </div>
          <button className="btn-primary" disabled={!file}>上傳</button>
          {msg && <p className="w-full text-sm text-slate-500">{msg}</p>}
        </form>
      )}
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr><th className="th">文件</th><th className="th">部門</th><th className="th">狀態</th>
              <th className="th">Chunks</th><th className="th">上傳者</th><th className="th">時間</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {docs.map((d) => (
              <tr key={d.id}>
                <td className="td font-medium">{d.title}</td>
                <td className="td">{d.department}</td>
                <td className="td">
                  <span className={`rounded px-2 py-0.5 text-xs font-semibold ${BADGE[d.status]}`}>{d.status}</span>
                  {d.error_message && <p className="mt-1 text-xs text-red-600">{d.error_message}</p>}
                </td>
                <td className="td">{d.chunks}</td>
                <td className="td">{d.uploaded_by}</td>
                <td className="td text-slate-500">{new Date(d.created_at).toLocaleString()}</td>
              </tr>
            ))}
            {docs.length === 0 && <tr><td className="td text-slate-400" colSpan={6}>尚無文件</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
