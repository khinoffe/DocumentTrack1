import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, Doc, Office, STATUS_TONE, User } from "./api";

export function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [err, setErr] = useState("");
  async function go(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const fd = new FormData(e.currentTarget);
    try { onLogin(await api<User>("/auth/login/", { body: { username: fd.get("username"), password: fd.get("password") } })); } catch (x: any) { setErr(x.message); }
  }
  return (
    <form className="card" style={{ maxWidth: 420, margin: "0 auto" }} onSubmit={go}>
      <h2>Staff sign in</h2>
      <label htmlFor="u">Username</label><input id="u" name="username" autoComplete="username" required />
      <label htmlFor="p">Password</label><input id="p" name="password" type="password" autoComplete="current-password" required />
      {err && <div className="msg err" role="alert">{err}</div>}
      <button style={{ marginTop: 12 }}>Sign in</button>
    </form>
  );
}

type Summary = { total: number; open: number; overdue: number; by_status: Record<string, number>; office_workload: { office: string; open: number }[] };

export function Dashboard({ user }: { user: User }) {
  const [docs, setDocs] = useState<Doc[]>([]); const [sum, setSum] = useState<Summary | null>(null);
  const [q, setQ] = useState(""); const [status, setStatus] = useState(""); const [mine, setMine] = useState(false);
  const nav = useNavigate();

  const load = useCallback(() => {
    const p = new URLSearchParams(); if (q) p.set("q", q); if (status) p.set("status", status); if (mine) p.set("mine", "1");
    api<{ results: Doc[] }>(`/documents/?${p}`).then((r) => setDocs(r.results));
  }, [q, status, mine]);
  useEffect(load, [load]);
  useEffect(() => { api<Summary>("/reports/summary/").then(setSum); }, []);

  return (
    <>
      <h2>Document queue <span className="muted">· {user.role_label}{user.office ? ` · ${user.office.name}` : ""}</span></h2>
      {sum && <div className="grid" style={{ marginBottom: 16 }}>
        <div className="card"><div className="muted">Visible to you</div><h2>{sum.total}</h2></div>
        <div className="card"><div className="muted">Open</div><h2>{sum.open}</h2></div>
        <div className="card"><div className="muted">Overdue</div><h2 style={{ color: sum.overdue ? "var(--bad)" : undefined }}>{sum.overdue}</h2></div>
      </div>}
      <div className="card">
        <div className="row">
          <input aria-label="Search" placeholder="Search title, tracking number, submitter" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: 1, minWidth: 220 }} />
          <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)} style={{ width: "auto" }}>
            <option value="">All statuses</option>{["submitted", "verified", "registered", "routed", "received", "processing", "under_review", "revision_requested", "approved", "rejected", "completed", "archived"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
          </select>
          <label className="row" style={{ margin: 0 }}><input type="checkbox" style={{ width: "auto" }} checked={mine} onChange={(e) => setMine(e.target.checked)} /> Mine / my office</label>
        </div>
        <div style={{ overflowX: "auto", marginTop: 12 }}>
          <table><thead><tr><th>Tracking #</th><th>Title</th><th>Status</th><th>Office</th><th>Due</th></tr></thead>
            <tbody>{docs.map((d) => (
              <tr key={d.id} className="link" tabIndex={0} onClick={() => nav(`/staff/documents/${d.id}`)} onKeyDown={(e) => e.key === "Enter" && nav(`/staff/documents/${d.id}`)}>
                <td className="mono">{d.tracking_number ?? "—"}</td><td>{d.title}<div className="muted">{d.submitter_name}</div></td>
                <td><span className={`pill ${STATUS_TONE[d.status]}`}>{d.status_label}</span></td><td>{d.current_office_name ?? "—"}</td>
                <td style={{ color: d.is_overdue ? "var(--bad)" : undefined }}>{d.due_date ?? "—"}</td></tr>))}
              {!docs.length && <tr><td colSpan={5} className="muted">No documents.</td></tr>}</tbody></table>
        </div>
      </div>
    </>
  );
}

export function DocumentDetail() {
  const { id } = useParams(); const [doc, setDoc] = useState<Doc | null>(null); const [offices, setOffices] = useState<Office[]>([]);
  const [err, setErr] = useState(""); const [office, setOffice] = useState(""); const [note, setNote] = useState("");
  const [cat, setCat] = useState(""); const [conf, setConf] = useState("internal"); const [due, setDue] = useState("");

  useEffect(() => { api<Doc>(`/documents/${id}/`).then(setDoc).catch((x) => setErr(x.message)); api<Office[]>("/offices/").then(setOffices); }, [id]);

  async function run(name: string, body: unknown = {}) {
    setErr("");
    try { setDoc(await api<Doc>(`/documents/${id}/${name}/`, { body })); setNote(""); } catch (x: any) { setErr(x.message); }
  }
  if (!doc) return <>{err ? <div className="msg err">{err}</div> : <p>Loading…</p>}<Link to="/staff">← Back</Link></>;
  const can = (a: string) => doc.actions?.includes(a);

  return (
    <>
      <p><Link to="/staff">← Queue</Link></p>
      <div className="card">
        <h2>{doc.title}</h2>
        <p><span className="mono">{doc.tracking_number ?? "Not yet registered"}</span> · <span className={`pill ${STATUS_TONE[doc.status]}`}>{doc.status_label}</span> · {doc.confidentiality.replace("_", " ")} · {doc.category.replace("_", " ")}</p>
        <p className="muted">{doc.submitter_name} ({doc.submitter_email}) · Office: {doc.current_office_name ?? "—"}{doc.pending_office && <> · In transit to {doc.pending_office}</>}</p>
        {doc.description && <p>{doc.description}</p>}
        <h3>Files</h3>
        <ul>{doc.attachments?.map((a) => <li key={a.id}><a href={`/api/documents/${doc.id}/attachments/${a.id}/download/`}>{a.original_name}</a> <span className="muted">v{a.version} · {(a.size / 1024).toFixed(0)} KB · sha256 {a.sha256.slice(0, 10)}…</span></li>)}</ul>
      </div>

      {err && <div className="msg err" role="alert">{err}</div>}
      {!!doc.actions?.length && (
        <div className="card">
          <h3>Actions</h3>
          {can("register") && <div className="grid">
            <div><label>Category</label><select value={cat} onChange={(e) => setCat(e.target.value)}><option value="">(keep: {doc.category})</option>{["academic", "student_record", "financial", "hr", "procurement", "legal", "research", "communication", "other"].map((c) => <option key={c} value={c}>{c.replace("_", " ")}</option>)}</select></div>
            <div><label>Confidentiality</label><select value={conf} onChange={(e) => setConf(e.target.value)}>{["public", "internal", "confidential", "highly_confidential"].map((c) => <option key={c} value={c}>{c.replace("_", " ")}</option>)}</select></div>
            <div><label>Due date</label><input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></div>
          </div>}
          {can("route") && <><label>Route to office</label><select value={office} onChange={(e) => setOffice(e.target.value)}><option value="">Select…</option>{offices.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></>}
          {(can("route") || can("decide")) && <><label>Note {can("decide") && "(required to reject / request revision; shown to the submitter on revision)"}</label><input value={note} onChange={(e) => setNote(e.target.value)} /></>}
          <div className="row" style={{ marginTop: 12 }}>
            {can("register") && <button onClick={() => run("register", { ...(cat && { category: cat }), confidentiality: conf, ...(due && { due_date: due }) })}>Register &amp; issue tracking #</button>}
            {can("route") && <button disabled={!office} onClick={() => run("route", { office: Number(office), note })}>Route</button>}
            {can("receive") && <button onClick={() => run("receive")}>Confirm receipt</button>}
            {can("process") && <button onClick={() => run("process")}>Start processing</button>}
            {can("submit_review") && <button onClick={() => run("submit-review")}>Submit for review</button>}
            {can("decide") && <><button onClick={() => run("decide", { decision: "approve", note })}>Approve</button>
              <button className="ghost" onClick={() => run("decide", { decision: "revise", note })}>Request revision</button>
              <button className="ghost" onClick={() => run("decide", { decision: "reject", note })}>Reject</button></>}
            {can("complete") && <button onClick={() => run("complete")}>Mark complete</button>}
            {can("archive") && <button onClick={() => run("archive")}>Archive</button>}
          </div>
        </div>
      )}

      <div className="grid">
        <div className="card"><h3>Routing</h3>{doc.routings?.length ? <ul>{doc.routings.map((r) => <li key={r.id}>{r.from_office ?? "Registry"} → <strong>{r.to_office}</strong> <span className="muted">({r.status}{r.received_at ? `, received ${new Date(r.received_at).toLocaleString()}` : ""})</span></li>)}</ul> : <p className="muted">Not routed yet.</p>}
          {can("custody") && <CustodyForm current={doc.physical_location ?? ""} onSave={(l) => run("custody", { location: l })} />}
          {!can("custody") && doc.physical_location && <p className="muted">Paper custody: {doc.physical_location}</p>}</div>
        <div className="card"><h3>Audit history</h3><ul className="timeline">{doc.history?.map((h) => <li key={h.id}><strong>{h.action}</strong> <span className="muted">by {h.actor || "system"} · {new Date(h.created_at).toLocaleString()}</span>{h.detail?.note && <div>{h.detail.note}</div>}</li>)}</ul></div>
      </div>
    </>
  );
}

function CustodyForm({ current, onSave }: { current: string; onSave: (l: string) => void }) {
  const [v, setV] = useState(current);
  return <><label>Physical paper location (tracked separately from workflow status)</label><div className="row"><input value={v} onChange={(e) => setV(e.target.value)} style={{ flex: 1 }} /><button className="ghost" onClick={() => onSave(v)}>Save</button></div></>;
}
