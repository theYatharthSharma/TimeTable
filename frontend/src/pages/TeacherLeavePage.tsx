import React, { useCallback, useEffect, useState } from 'react';
import { CalendarPlus, Send } from 'lucide-react';
import { leaveService, type LeaveRequest, type LeaveType } from '../services/leaveService';

const TYPE_LABEL: Record<LeaveType, string> = { casual: 'Casual leave', sick: 'Sick leave', personal: 'Personal leave', other: 'Other' };

export const statusClass = (value: string) => {
  if (value === 'approved') return 'bg-emerald-50 text-emerald-700 ring-emerald-600/20';
  if (value === 'rejected') return 'bg-rose-50 text-rose-700 ring-rose-600/20';
  if (value === 'cancelled') return 'bg-slate-100 text-slate-600 ring-slate-500/20';
  return 'bg-amber-50 text-amber-700 ring-amber-600/20';
};

const today = () => new Date().toISOString().slice(0, 10);
const range = (r: LeaveRequest) => (r.startDate === r.endDate ? r.startDate : `${r.startDate} – ${r.endDate}`);

/** Teacher leave portal: submit a request (principals are notified) and track decisions. */
export const TeacherLeavePage: React.FC = () => {
  const [leaveType, setLeaveType] = useState<LeaveType | ''>('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);
  const [history, setHistory] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setHistory(await leaveService.listMine());
      setLoadError(null);
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Unable to load your leave requests.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!leaveType) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      await leaveService.create({ leaveType, startDate, endDate, reason });
      setFeedback({ kind: 'ok', text: 'Leave request submitted. Your principal has been notified.' });
      setLeaveType(''); setStartDate(''); setEndDate(''); setReason('');
      await load();
    } catch (e) {
      setFeedback({ kind: 'error', text: e instanceof Error ? e.message : 'Unable to submit the request.' });
    } finally {
      setSubmitting(false);
    }
  };

  const cancel = async (id: string) => {
    setFeedback(null);
    try {
      await leaveService.cancel(id);
      await load();
    } catch (e) {
      setFeedback({ kind: 'error', text: e instanceof Error ? e.message : 'Unable to cancel the request.' });
    }
  };

  const field = 'mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm outline-none focus:border-blue-400';

  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><CalendarPlus className="h-4 w-4" /> Time off</div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">My Leave Requests</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">Submit a leave application and track its review status.</p>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <form onSubmit={submit} className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="font-semibold text-slate-900">New leave application</h2>
          <label className="block text-sm font-medium text-slate-700">Leave type
            <select required value={leaveType} onChange={e => setLeaveType(e.target.value as LeaveType | '')} className={`${field} bg-white`}>
              <option value="">Select leave type</option>
              {(Object.keys(TYPE_LABEL) as LeaveType[]).map(t => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}
            </select>
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-sm font-medium text-slate-700">Start date
              <input required type="date" value={startDate} min={today()} onChange={e => { setStartDate(e.target.value); if (endDate && endDate < e.target.value) setEndDate(e.target.value); }} className={field} />
            </label>
            <label className="block text-sm font-medium text-slate-700">End date
              <input required type="date" value={endDate} min={startDate || today()} onChange={e => setEndDate(e.target.value)} className={field} />
            </label>
          </div>
          <label className="block text-sm font-medium text-slate-700">Reason
            <textarea required minLength={5} maxLength={1000} rows={4} value={reason} onChange={e => setReason(e.target.value)} placeholder="Briefly explain your leave request" className={`${field} resize-y`} />
          </label>
          {feedback && (
            <p role="status" className={`rounded-xl p-3 text-sm ${feedback.kind === 'ok' ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-700'}`}>{feedback.text}</p>
          )}
          <button type="submit" disabled={submitting} className="inline-flex items-center gap-2 rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">
            <Send className="h-4 w-4" /> {submitting ? 'Submitting…' : 'Submit request'}
          </button>
        </form>

        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="font-semibold text-slate-900">Request history</h2>
          <p className="mt-1 text-sm text-slate-500">Track pending, approved and rejected applications.</p>
          {loading && <p className="mt-5 text-sm text-slate-500">Loading…</p>}
          {loadError && <p className="mt-5 rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{loadError}</p>}
          {!loading && !loadError && history.length === 0 && (
            <div className="mt-5 flex min-h-56 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 px-5 text-center">
              <CalendarPlus className="h-8 w-8 text-slate-300" />
              <h3 className="mt-3 text-sm font-semibold text-slate-800">No requests yet</h3>
              <p className="mt-1 max-w-sm text-xs leading-5 text-slate-500">Requests you submit will appear here with the principal’s decision.</p>
            </div>
          )}
          <ul className="mt-5 space-y-3">
            {history.map(r => (
              <li key={r.id} className="rounded-xl border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm font-semibold text-slate-900">{TYPE_LABEL[r.leaveType]} <span className="font-normal text-slate-500">· {range(r)}</span></div>
                  <span className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize ring-1 ring-inset ${statusClass(r.status)}`}>{r.status}</span>
                </div>
                <p className="mt-1.5 text-sm text-slate-600">{r.reason}</p>
                {r.decisionNote && <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600"><span className="font-semibold">Principal’s note:</span> {r.decisionNote}</p>}
                {r.status === 'pending' && (
                  <button type="button" onClick={() => cancel(r.id)} className="mt-3 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50">Cancel request</button>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
};
