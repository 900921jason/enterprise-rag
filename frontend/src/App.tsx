import { useEffect, useState } from "react";
import { api, DEPARTMENTS, getToken, setExpiredHandler, setToken, type Department, type Principal } from "./api";
import ChatInterface from "./pages/ChatInterface";
import DocManager from "./pages/DocManager";
import EvalMetrics from "./pages/EvalMetrics";

type Tab = "chat" | "docs" | "eval";
const TABS: [Tab, string][] = [["chat", "問答"], ["docs", "文件管理"], ["eval", "評估指標"]];

function Login({ onLogin }: { onLogin: (p: Principal) => void }) {
  const [user, setUser] = useState("demo");
  const [dept, setDept] = useState<Department>("engineering");
  const [error, setError] = useState("");
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      const t = await api<{ access_token: string }>("/auth/demo-token", {
        method: "POST",
        body: JSON.stringify({ user, department: dept, can_upload: true }),
      });
      setToken(t.access_token);
      onLogin(await api<Principal>("/auth/me"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "登入失敗");
    }
  }
  return (
    <form onSubmit={submit} className="card mx-auto mt-24 max-w-sm space-y-4">
      <h1 className="text-lg font-semibold">Enterprise RAG</h1>
      <p className="text-sm text-slate-500">示範模式：選擇身分與部門。每個部門只能檢索自己與 public 的文件。</p>
      <div>
        <label className="label" htmlFor="user">使用者</label>
        <input id="user" className="input" value={user} onChange={(e) => setUser(e.target.value)} />
      </div>
      <div>
        <label className="label" htmlFor="dept">部門</label>
        <select id="dept" className="input" value={dept} onChange={(e) => setDept(e.target.value as Department)}>
          {DEPARTMENTS.map((d) => <option key={d}>{d}</option>)}
        </select>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <button className="btn-primary w-full">進入</button>
    </form>
  );
}

export default function App() {
  const [me, setMe] = useState<Principal | null>(null);
  const [tab, setTab] = useState<Tab>("chat");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setExpiredHandler(() => setMe(null));
    if (!getToken()) return setReady(true);
    api<Principal>("/auth/me").then(setMe).catch(() => setMe(null)).finally(() => setReady(true));
  }, []);

  if (!ready) return null;
  if (!me) return <Login onLogin={setMe} />;
  return (
    <div className="flex h-screen flex-col">
      <header className="flex items-center gap-6 border-b border-slate-200 bg-white px-6 py-3">
        <span className="font-semibold">Enterprise RAG</span>
        <nav className="flex gap-1">
          {TABS.map(([k, label]) => (
            <button key={k} onClick={() => setTab(k)}
              className={`rounded-md px-3 py-1.5 text-sm ${tab === k ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
              {label}
            </button>
          ))}
        </nav>
        <span className="ml-auto text-sm text-slate-500">{me.user} · <b>{me.department}</b></span>
        <button className="btn-ghost" onClick={() => { setToken(null); setMe(null); }}>登出</button>
      </header>
      <main className="min-h-0 flex-1">
        {tab === "chat" && <ChatInterface />}
        {tab === "docs" && <DocManager me={me} />}
        {tab === "eval" && <EvalMetrics />}
      </main>
    </div>
  );
}
