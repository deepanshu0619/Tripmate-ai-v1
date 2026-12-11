import { useMemo } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Compass, LogOut } from "lucide-react";

import { useAuth } from "../contexts/AuthContext";
import { getToken } from "../lib/api";
import "./PlannerPage.css";

export default function PlannerPage() {
  const { isAuthenticated, loading, logout } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const token = getToken();

  const plannerSrc = useMemo(() => {
    const params = new URLSearchParams();
    if (token) params.set("token", token);
    const query = searchParams.get("q");
    if (query) params.set("q", query);
    return `/_planner/?${params.toString()}`;
  }, [searchParams, token]);

  if (loading) {
    return <div className="planner-loading" role="status">Loading your planner…</div>;
  }

  if (!isAuthenticated || !token) {
    const query = searchParams.get("q");
    return (
      <Navigate
        to={query ? `/login?q=${encodeURIComponent(query)}` : "/login"}
        replace
      />
    );
  }

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <main className="planner-shell">
      <header className="planner-toolbar">
        <Link to="/landing" className="planner-brand" aria-label="TripMate home">
          <Compass size={20} strokeWidth={1.7} aria-hidden="true" />
          <span>TripMate<span className="planner-brand-dot">.</span></span>
        </Link>
        <div className="planner-toolbar-actions">
          <Link to="/landing" className="planner-toolbar-link">
            <ArrowLeft size={16} aria-hidden="true" />
            Back to home
          </Link>
          <button type="button" className="planner-toolbar-link" onClick={handleLogout}>
            <LogOut size={16} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </header>
      <iframe
        className="planner-frame"
        src={plannerSrc}
        title="TripMate travel planner"
        allow="clipboard-read; clipboard-write"
      />
    </main>
  );
}
