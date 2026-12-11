import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Compass, ArrowRight } from "lucide-react";
import { useAuth } from "../contexts/AuthContext";
import { getErrorMessage } from "../lib/api";
import { plannerUrl } from "../lib/planner";
import { AuthImagePanel } from "../components/landing/AuthImagePanel";
import "./AuthPage.css";

export default function SignupPage() {
  const [formData, setFormData] = useState({ name: "", email: "", password: "" });
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [emailExists, setEmailExists] = useState(false);
  const navigate = useNavigate();
  const { signup, isAuthenticated, loading } = useAuth();
  const [searchParams] = useSearchParams();
  const pendingQuery = searchParams.get("q") || "";

  const loginLink = pendingQuery ? `/login?q=${encodeURIComponent(pendingQuery)}` : "/login";

  const goAfterAuth = () => {
    if (pendingQuery) {
      window.location.assign(plannerUrl(pendingQuery));
      return;
    }
    navigate("/landing", { replace: true });
  };

  useEffect(() => {
    if (!loading && isAuthenticated) {
      goAfterAuth();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthenticated, loading]);

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (error) setError("");
    if (emailExists) setEmailExists(false);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError("");
    setEmailExists(false);
    try {
      if (!formData.name || !formData.email || !formData.password) throw new Error("All fields are required");
      if (formData.password.length < 6) throw new Error("Password must be at least 6 characters long");
      const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
      if (!emailRegex.test(formData.email)) throw new Error("Please enter a valid email address");
      const user = await signup(formData.name, formData.email, formData.password);
      if (user) goAfterAuth();
    } catch (err) {
      const msg = getErrorMessage(err);
      setError(msg);
      if (msg.toLowerCase().includes("already exists") || msg.toLowerCase().includes("already registered")) {
        setEmailExists(true);
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-split">
        <div className="auth-form-side">
          <div className="auth-form">
            <div className="auth-logo">
              <Compass size={32} strokeWidth={1.4} aria-hidden="true" />
            </div>
            <h1 className="auth-heading">Get started with TripMate</h1>
            <p className="auth-subtitle">Create an account to save trips, sync your plans, and personalize how you travel.</p>

            {error && (
              <div className="auth-error" style={{ marginTop: 18 }}>
                {emailExists ? (
                  <>
                    This email is already registered.{" "}
                    <Link to={loginLink}>Sign in instead?</Link>
                  </>
                ) : error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="auth-field-group">
              <div>
                <label htmlFor="name" className="auth-field-label">Name</label>
                <input
                  id="name" name="name" type="text" placeholder="Your full name"
                  value={formData.name} onChange={handleChange} required disabled={isLoading}
                  className="auth-input" style={{ marginTop: 6 }}
                />
              </div>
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
                  id="password" name="password" type="password" placeholder="Create a password"
                  value={formData.password} onChange={handleChange} required disabled={isLoading} minLength={6}
                  className="auth-input" style={{ marginTop: 6 }}
                />
              </div>
              <button type="submit" className="auth-continue-btn" disabled={isLoading}>
                {isLoading ? "Creating account..." : "Create account"} <ArrowRight size={17} aria-hidden="true" />
              </button>
            </form>

            <p className="auth-switch">
              Already have an account? <Link to={loginLink}>Log in</Link>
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
