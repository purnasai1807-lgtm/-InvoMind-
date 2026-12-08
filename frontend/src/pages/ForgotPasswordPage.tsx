import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { apiRequest, ApiClientError } from '../api/client';
import { useToast } from '../components/ui/Toast';

export function ForgotPasswordPage() {
  const { notifyError, notifySuccess } = useToast();
  const navigate = useNavigate();

  const [mode, setMode] = useState<'request' | 'reset'>('request');
  const [email, setEmail] = useState('');
  const [token, setToken] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [infoMessage, setInfoMessage] = useState('');
  const [loading, setLoading] = useState(false);

  const handleRequest = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setInfoMessage('');
    try {
      const res = await apiRequest<{ message: string; detail?: string }>(
        '/api/v1/auth/forgot-password',
        { method: 'POST', auth: false, body: { email } }
      );
      setInfoMessage([res.message, res.detail].filter(Boolean).join(' '));
      notifySuccess('Password reset request processed.');
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Request failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleReset = async (e: FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      await apiRequest('/api/v1/auth/reset-password', {
        method: 'POST',
        auth: false,
        body: { token, new_password: newPassword },
      });
      notifySuccess('Password reset successfully. Please sign in.');
      navigate('/login');
    } catch (err) {
      notifyError(err instanceof ApiClientError ? err.message : 'Reset failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-lg font-bold text-slate-900">Account Recovery</h1>
        <div className="mt-4 flex rounded-lg bg-slate-100 p-1 text-xs font-medium">
          <button
            type="button"
            onClick={() => setMode('request')}
            className={`flex-1 rounded-md py-1.5 ${
              mode === 'request' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600'
            }`}
          >
            Request Reset
          </button>
          <button
            type="button"
            onClick={() => setMode('reset')}
            className={`flex-1 rounded-md py-1.5 ${
              mode === 'reset' ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-600'
            }`}
          >
            Enter Reset Token
          </button>
        </div>

        {infoMessage && (
          <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
            {infoMessage}
          </div>
        )}

        {mode === 'request' ? (
          <form onSubmit={handleRequest} className="mt-5 space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Account Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {loading ? 'Processing...' : 'Send Reset Instructions'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleReset} className="mt-5 space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Reset Token</label>
              <input
                type="text"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste reset token"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">New Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="8+ chars with upper, lower, digit"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {loading ? 'Updating...' : 'Reset Password'}
            </button>
          </form>
        )}

        <p className="mt-6 text-center text-xs text-slate-500">
          <Link to="/login" className="font-semibold text-blue-600 hover:underline">
            Back to Sign In
          </Link>
        </p>
      </div>
    </div>
  );
}
