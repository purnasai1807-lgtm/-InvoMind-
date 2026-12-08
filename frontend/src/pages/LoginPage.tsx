import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Lock, Mail, ArrowRight } from 'lucide-react';
import { ApiClientError } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../components/ui/Toast';

export function LoginPage() {
  const { login } = useAuth();
  const { notifyError, notifySuccess } = useToast();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    setSubmitting(true);
    try {
      await login(email, password);
      notifySuccess('Welcome back to InvoMind.');
      navigate('/invoices');
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : 'Unable to connect to authentication server.';
      setErrorMsg(msg);
      notifyError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen bg-slate-50">
      <div className="hidden flex-1 flex-col justify-between bg-[#0B1528] p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500 text-base font-bold text-slate-950">
            IM
          </div>
          <div>
            <span className="text-lg font-bold tracking-tight">InvoMind</span>
            <span className="ml-2 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
              AGENTIC WORKFLOW
            </span>
          </div>
        </div>

        <div className="max-w-lg space-y-5">
          <h1 className="text-3xl font-bold leading-tight">
            Agentic AI-Based Intelligent Invoice Processing
          </h1>
          <p className="text-sm leading-relaxed text-slate-300">
            A coordinated system for capturing, understanding, validating, and routing invoices
            with human-governed Action Center review and controlled ERP updates.
          </p>
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold tracking-wide">
            <span className="rounded-md bg-slate-800/90 px-2.5 py-1 text-blue-300 ring-1 ring-slate-700">
              EMAIL / UPLOAD
            </span>
            <span className="text-slate-500">&rarr;</span>
            <span className="rounded-md bg-slate-800/90 px-2.5 py-1 text-emerald-300 ring-1 ring-slate-700">
              EXTRACT
            </span>
            <span className="text-slate-500">&rarr;</span>
            <span className="rounded-md bg-slate-800/90 px-2.5 py-1 text-blue-300 ring-1 ring-slate-700">
              VALIDATE
            </span>
            <span className="text-slate-500">&rarr;</span>
            <span className="rounded-md bg-slate-800/90 px-2.5 py-1 text-amber-300 ring-1 ring-slate-700">
              ACTION CENTER
            </span>
            <span className="text-slate-500">&rarr;</span>
            <span className="rounded-md bg-slate-800/90 px-2.5 py-1 text-emerald-300 ring-1 ring-slate-700">
              ERP SYNC
            </span>
          </div>
        </div>

        <div className="text-xs text-slate-400">
          FastAPI · PostgreSQL/SQLite · PyMuPDF · OpenCV · Tesseract · LangGraph · React
        </div>
      </div>

      <div className="flex flex-1 items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h2 className="text-xl font-bold text-slate-900">Sign in to InvoMind</h2>
          <p className="mt-1 text-sm text-slate-500">
            Access your organization&apos;s invoice processing workspace.
          </p>

          {errorMsg && (
            <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800">
              {errorMsg}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Email Address</label>
              <div className="relative mt-1.5">
                <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="finance@company.com"
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between">
                <label className="block text-xs font-semibold text-slate-700">Password</label>
                <Link
                  to="/forgot-password"
                  className="text-xs font-medium text-blue-600 hover:underline"
                >
                  Forgot password?
                </Link>
              </div>
              <div className="relative mt-1.5">
                <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <span>{submitting ? 'Signing in...' : 'Sign In'}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-slate-500">
            Setting up a new company?{' '}
            <Link to="/register" className="font-semibold text-blue-600 hover:underline">
              Register Organization
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
