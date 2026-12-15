import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "./auth";

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const link = (to, label) => <NavLink to={to} end onClick={() => setOpen(false)}>{label}</NavLink>;
  const officialLinks = [];
  if (user.can_approve_members || user.can_publish_minutes) officialLinks.push(link("/admin/secretary", "Secretary desk"));
  if (user.can_manage_finances) officialLinks.push(link("/admin/treasurer", "Treasurer desk"));
  if (user.can_manage_bylaws || user.can_sign_disbursements) officialLinks.push(link("/admin/settings", "Chair and settings"));
  return (
    <div className="cv-shell">
      <div className="cv-top">
        <div className="cv-brand p-0">Chama<span>Vault</span></div>
        <button className="btn btn-quiet btn-sm" aria-label="Menu" onClick={() => setOpen(!open)}>Menu</button>
      </div>
      <aside className={`cv-side ${open ? "open" : ""}`}>
        <div className="cv-brand">Chama<span>Vault</span></div>
        <nav className="cv-nav">
          {link("/dashboard", "Dashboard")}
          {link("/savings", "Savings and rotation")}
          {link("/loans", "Loans and guarantees")}
          {link("/welfare", "Welfare and events")}
          {link("/governance", "Votes and minutes")}
          {link("/profile", "Profile")}
          {officialLinks.length > 0 && <div className="section">Official desks</div>}
          {officialLinks}
        </nav>
        <div className="px-3 pt-4 small text-muted">
          <div className="text-light">{user.full_name}</div>
          <div>{user.role.charAt(0) + user.role.slice(1).toLowerCase()}</div>
          <button className="btn btn-quiet btn-sm mt-2 w-100" onClick={() => { logout(); nav("/"); }}>Sign out</button>
        </div>
      </aside>
      <main className="cv-main"><Outlet /></main>
    </div>
  );
}
