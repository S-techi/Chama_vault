import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Layout from "./Layout.jsx";
import Landing from "./pages/Landing.jsx";
import { Setup, Signup, Login, ResetPassword } from "./pages/Public.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Savings from "./pages/Savings.jsx";
import Loans from "./pages/Loans.jsx";
import Welfare from "./pages/Welfare.jsx";
import Governance from "./pages/Governance.jsx";
import Profile from "./pages/Profile.jsx";
import { Secretary, Treasurer, Settings } from "./pages/Admin.jsx";

function Protected({ flags, children }) {
  const { user, ready } = useAuth();
  if (!ready) return <p className="p-4 text-muted">Loading...</p>;
  if (!user) return <Navigate to="/login" replace />;
  if (flags && !flags.some((f) => user[f])) return <Navigate to="/dashboard" replace />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/setup" element={<Setup />} />
      <Route path="/signup" element={<Signup />} />
      <Route path="/login" element={<Login />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/savings" element={<Savings />} />
        <Route path="/loans" element={<Loans />} />
        <Route path="/welfare" element={<Welfare />} />
        <Route path="/governance" element={<Governance />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/admin/secretary" element={<Protected flags={["can_approve_members", "can_publish_minutes"]}><Secretary /></Protected>} />
        <Route path="/admin/treasurer" element={<Protected flags={["can_manage_finances"]}><Treasurer /></Protected>} />
        <Route path="/admin/settings" element={<Protected flags={["can_manage_bylaws", "can_sign_disbursements"]}><Settings /></Protected>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
