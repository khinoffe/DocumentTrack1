import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api, ensureCsrf, User } from "./api";
import { Submit, Track } from "./PublicPages";
import { Dashboard, DocumentDetail, Login } from "./StaffPages";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const nav = useNavigate();

  useEffect(() => {
    ensureCsrf().then(() => api<User>("/auth/me/")).then(setUser).catch(() => setUser(null)).finally(() => setReady(true));
  }, []);

  const logout = async () => { await api("/auth/logout/", { method: "POST", body: {} }); setUser(null); nav("/"); };

  if (!ready) return <p className="wrap">Loading…</p>;
  return (
    <>
      <header className="top"><div className="in">
        <Link to="/" className="brand">DocumentTrack <span style={{ color: "var(--gold)" }}>| ZPPSU</span></Link>
        <Link to="/submit">Submit</Link><Link to="/track">Track</Link>
        {user ? <><Link to="/staff">Queue</Link><button className="ghost" style={{ color: "#fff", borderColor: "#fff" }} onClick={logout}>Sign out ({user.name})</button></>
              : <Link to="/staff/login">Staff sign in</Link>}
      </div></header>
      <main className="wrap">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/submit" element={<Submit />} />
          <Route path="/track" element={<Track />} />
          <Route path="/staff/login" element={user ? <Navigate to="/staff" /> : <Login onLogin={(u) => { setUser(u); nav("/staff"); }} />} />
          <Route path="/staff" element={user ? <Dashboard user={user} /> : <Navigate to="/staff/login" />} />
          <Route path="/staff/documents/:id" element={user ? <DocumentDetail /> : <Navigate to="/staff/login" />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </>
  );
}

function Home() {
  return (
    <div className="hero">
      <h1>A more accountable way to manage university documents.</h1>
      <p className="muted">Submit a document, verify your email, then follow its progress with the tracking number we send you.</p>
      <div className="row"><Link className="btn" to="/submit">Submit a document</Link><Link className="btn" style={{ background: "var(--gold)", color: "#2b2b2b" }} to="/track">Track a document</Link></div>
      <div className="grid" style={{ marginTop: 32 }}>
        <div className="card"><h3>1 · Submit</h3><p className="muted">Upload your document and your contact details.</p></div>
        <div className="card"><h3>2 · Verify</h3><p className="muted">Confirm your email with a 6-digit code.</p></div>
        <div className="card"><h3>3 · Track</h3><p className="muted">A tracking number is issued once the Records office registers it.</p></div>
      </div>
    </div>
  );
}
