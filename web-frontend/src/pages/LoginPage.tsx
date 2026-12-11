import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Compass, ArrowRight } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { getErrorMessage } from "../lib/api";
import { AuthImagePanel } from "../components/landing/AuthImagePanel";
import { ThemeToggle } from "../components/ThemeToggle";
import "./AuthPage.css";

export default function LoginPage() {
  const [formData, setFormData] = useState({ email: "", password: "" });
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();
  const { login, isAuthenticated, loading } = useAuth();
  const [searchParams] = useSearchParams();
  const pendingQuery = searchParams.get("q") || "";

  const postAuthPath = pendingQuery
    ? `/landing?q=${encodeURIComponent(pendingQuery)}`
    : "/landing";
  const signupLink = pendingQuery ? `/signup?q=${encodeURIComponent(pendingQuery)}` : "/signup";

  useEffect(() => {
    if (!loading && isAuthenticated) {
      navigate(postAuthPath, { replace: true });
    }
  }, [isAuthenticated, loading, navigate, postAuthPath]);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (error) setError("");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");
    try {
      if (!formData.email || !formData.password) throw new Error("All fields are required");
      const user = await login(formData.email, formData.password);
      if (user) navigate(postAuthPath, { replace: true });
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="auth-page" style={{ alignItems: "center", justifyContent: "center" }}>
        <p style={{ color: "var(--auth-muted)" }}>Loading…</p>
      </div>
    );
  }

  return (
    <div className="auth-page">
      <ThemeToggle className="theme-toggle--auth" />
      <div className="auth-split">
        <div className="auth-form-side">
          <div className="auth-form">
            <div className="auth-logo">
              <Compass size={32} strokeWidth={1.4} aria-hidden="true" />
            </div>
            <h1 className="auth-heading">Welcome back to TripMate</h1>
            <p className="auth-subtitle">Log in to pick up where you left off and keep planning your next trip.</p>





            {error && (
              <div className="auth-error" style={{ marginTop: 18 }}>
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="auth-field-group">
              <div>
                <label htmlFor="email" className="auth-field-label">Email</label>
                <input
                  id="email" name="email" type="email" placeholder="you@example.com"
                  value={formData.email} onChange={handleChange} required disabled={isLoading}
                  className="auth-input" style={{ marginTop: 6 }}
                />
              </div>
              <div>
                <label htmlFor="password" className="auth-field-label">Password</label>
                <input
                  id="password" name="password" type="password" placeholder="Enter your password"
                  value={formData.password} onChange={handleChange} required disabled={isLoading}
                  className="auth-input" style={{ marginTop: 6 }}
                />
              </div>
              <button type="submit" className="auth-continue-btn" disabled={isLoading}>
                {isLoading ? "Logging in..." : "Log in"} <ArrowRight size={17} aria-hidden="true" />
              </button>
            </form>

            <p className="auth-switch">
              Don't have an account? <Link to={signupLink}>Sign up</Link>
            </p>
            <p className="auth-terms">
              By continuing, you agree to our <a href="#">Terms of Service</a> and <a href="#">Privacy Policy</a>
            </p>
          </div>
        </div>
        <div className="auth-image-side">
          <AuthImagePanel />
        </div>
      </div>
    </div>
  );
}
