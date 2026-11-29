import { FormEvent, useState } from "react";
import { api, STATUS_TONE } from "./api";

const CATEGORIES = [["academic", "Academic"], ["student_record", "Student record"], ["financial", "Financial"], ["hr", "Human resources"],
  ["procurement", "Procurement"], ["legal", "Legal"], ["research", "Research and extension"], ["communication", "Letter / communication"], ["other", "Other"]];

export function Submit() {
  const [docId, setDocId] = useState<string | null>(null);
  const [err, setErr] = useState(""); const [info, setInfo] = useState(""); const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { const r = await api<{ id: string; message: string }>("/public/submissions/", { form: new FormData(e.currentTarget) }); setDocId(r.id); setInfo(r.message); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }
  async function verify(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { const r = await api<{ message: string }>(`/public/submissions/${docId}/verify/`, { body: { code: new FormData(e.currentTarget).get("code") } }); setInfo(r.message); setDone(true); }
    catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }

  if (done) return <div className="card"><h2>Verified</h2><div className="msg ok">{info}</div></div>;
  if (docId) return (
    <form className="card" onSubmit={verify}>
      <h2>Verify your email</h2><div className="msg ok">{info}</div>
      <label htmlFor="code">6-digit code</label><input id="code" name="code" inputMode="numeric" maxLength={6} pattern="\d{6}" required autoFocus />
      {err && <div className="msg err" role="alert">{err}</div>}
      <div className="row" style={{ marginTop: 12 }}><button disabled={busy}>Verify</button>
        <button type="button" className="ghost" onClick={() => api(`/public/submissions/${docId}/resend/`, { body: {} }).then(() => setInfo("A new code was sent.")).catch((x) => setErr(x.message))}>Resend code</button></div>
    </form>
  );
  return (
    <form className="card" onSubmit={submit}>
      <h2>Submit a document</h2>
      <div className="grid">
        <div><label htmlFor="n">Full name</label><input id="n" name="submitter_name" required /></div>
        <div><label htmlFor="e">Email</label><input id="e" name="submitter_email" type="email" required /></div>
        <div><label htmlFor="t">You are a…</label><select id="t" name="submitter_type"><option value="student">Student</option><option value="faculty">Faculty</option><option value="organization">Organization</option><option value="external">External party</option></select></div>
        <div><label htmlFor="o">Organization (optional)</label><input id="o" name="submitter_org" /></div>
      </div>
      <label htmlFor="ti">Document title</label><input id="ti" name="title" required maxLength={255} />
      <label htmlFor="c">Category</label><select id="c" name="category" defaultValue="other">{CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      <label htmlFor="d">Description (optional)</label><textarea id="d" name="description" rows={3} />
      <label htmlFor="f">File (PDF, Office, image, text · max 10 MB)</label><input id="f" name="file" type="file" required accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,.txt" />
      {err && <div className="msg err" role="alert">{err}</div>}
      <p className="muted">Need to hand in paper originals? Visit the Records office; staff will register it for you.</p>
      <button disabled={busy}>{busy ? "Submitting…" : "Submit"}</button>
    </form>
  );
}

type Tracked = { tracking_number: string; title: string; status: string; status_label: string; current_office: string | null; revision_requested: boolean; timeline: { at: string; label: string; note: string }[] };

export function Track() {
  const [res, setRes] = useState<Tracked | null>(null); const [err, setErr] = useState(""); const [msg, setMsg] = useState("");
  const [creds, setCreds] = useState({ tracking_number: "", email: "" });

  async function look(e?: FormEvent) {
    e?.preventDefault(); setErr(""); setMsg("");
    try { setRes(await api<Tracked>("/public/track/", { body: creds })); } catch (x: any) { setRes(null); setErr(x.message); }
  }
  async function revise(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); const fd = new FormData(e.currentTarget); fd.set("tracking_number", creds.tracking_number); fd.set("email", creds.email);
    try { const r = await api<{ message: string }>("/public/revisions/", { form: fd }); setMsg(r.message); await look(); } catch (x: any) { setErr(x.message); }
  }
  return (
    <>
      <form className="card" onSubmit={look}>
        <h2>Track a document</h2>
        <div className="grid">
          <div><label htmlFor="tn">Tracking number</label><input id="tn" className="mono" placeholder="DT-2026-000001" required value={creds.tracking_number} onChange={(e) => setCreds({ ...creds, tracking_number: e.target.value })} /></div>
          <div><label htmlFor="em">Email used for the submission</label><input id="em" type="email" required value={creds.email} onChange={(e) => setCreds({ ...creds, email: e.target.value })} /></div>
        </div>
        {err && <div className="msg err" role="alert">{err}</div>}{msg && <div className="msg ok">{msg}</div>}
        <button style={{ marginTop: 12 }}>Track</button>
      </form>
      {res && (
        <div className="card">
          <h2>{res.title}</h2>
          <p><span className="mono">{res.tracking_number}</span> · <span className={`pill ${STATUS_TONE[res.status]}`}>{res.status_label}</span>{res.current_office && <> · {res.current_office}</>}</p>
          <ul className="timeline">{res.timeline.map((t, i) => <li key={i}><strong>{t.label}</strong><div className="muted">{new Date(t.at).toLocaleString()}</div>{t.note && <div>{t.note}</div>}</li>)}</ul>
          {res.revision_requested && (
            <form onSubmit={revise}><h3>Upload your revised document</h3>
              <input name="file" type="file" required /><label htmlFor="m">Message (optional)</label><input id="m" name="message" /><button style={{ marginTop: 12 }}>Send revision</button></form>)}
        </div>
      )}
    </>
  );
}
