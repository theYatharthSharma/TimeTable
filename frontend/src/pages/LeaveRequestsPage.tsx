import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { CalendarCheck, Search, Filter, Clock3, CheckCircle2, XCircle, CalendarDays } from 'lucide-react';
import { leaveService, type LeaveRequest } from '../services/leaveService';
import { statusClass } from './TeacherLeavePage';

type StatusFilter = 'all' | LeaveRequest['status'];

/** Principal leave review: teachers' applications for this school, with approve / reject. */
export const LeaveRequestsPage: React.FC = () => {
  const [requests, setRequests] = useState<LeaveRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<StatusFilter>('pending');
  const [search, setSearch] = useState('');
  const [showFilters, setShowFilters] = useState(true);
  const [acting, setActing] = useState<{ id: string; decision: 'approved' | 'rejected' } | null>(null);
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      setRequests(await leaveService.listForSchool());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load leave requests.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const counts = useMemo(() => ({
    all: requests.length,
    pending: requests.filter(r => r.status === 'pending').length,
    processed: requests.filter(r => r.status === 'approved' || r.status === 'rejected').length,
  }), [requests]);

  const filtered = useMemo(() => requests.filter(r => {
    const query = search.trim().toLowerCase();
    return (status === 'all' || r.status === status)
      && (!query || [r.teacherName, r.leaveType, r.reason].some(v => v.toLowerCase().includes(query)));
  }), [requests, search, status]);

  const confirm = async () => {
    if (!acting) return;
    setSaving(true);
    setError(null);
    try {
      await leaveService.decide(acting.id, acting.decision, note);
      setActing(null);
      setNote('');
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to save the decision.');
      await load();
      setActing(null);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><CalendarCheck className="h-4 w-4" /> Staff management</div>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">Leave Requests</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">Review teachers’ leave applications and manage decisions for your school.</p>
        </div>
        <div className="inline-flex items-center gap-2 self-start rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-600 shadow-sm">
          <Clock3 className="h-4 w-4 text-amber-500" /> <span>Pending review</span>
          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold tabular-nums">{counts.pending}</span>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          { label: 'All requests', icon: CalendarDays, value: counts.all, tone: 'text-blue-600 bg-blue-50' },
          { label: 'Pending review', icon: Clock3, value: counts.pending, tone: 'text-amber-600 bg-amber-50' },
          { label: 'Processed', icon: CheckCircle2, value: counts.processed, tone: 'text-emerald-600 bg-emerald-50' },
        ].map(item => {
          const Icon = item.icon;
          return (
            <div key={item.label} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between"><span className="text-sm text-slate-500">{item.label}</span><span className={`rounded-xl p-2 ${item.tone}`}><Icon className="h-4 w-4" /></span></div>
              <div className="mt-3 text-2xl font-bold text-slate-900">{item.value}</div>
            </div>
          );
        })}
      </div>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div><h2 className="font-semibold text-slate-900">Applications</h2><p className="mt-0.5 text-xs text-slate-500">Newest first.</p></div>
          <div className="flex gap-2">
            <label className="relative min-w-0 flex-1 sm:w-64 sm:flex-none">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search teacher or reason" className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3 text-sm outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
            </label>
            <button type="button" onClick={() => setShowFilters(v => !v)} aria-expanded={showFilters} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"><Filter className="h-4 w-4" /><span className="hidden sm:inline">Filter</span></button>
          </div>
        </div>
        {showFilters && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-3">
            <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Status</span>
            {(['all', 'pending', 'approved', 'rejected', 'cancelled'] as StatusFilter[]).map(value => (
              <button key={value} type="button" onClick={() => setStatus(value)} className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize transition ${status === value ? 'bg-blue-600 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-100'}`}>{value === 'all' ? 'All statuses' : value}</button>
            ))}
          </div>
        )}
        {error && <div className="m-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        {loading ? <p className="p-6 text-sm text-slate-500">Loading…</p> : filtered.length === 0 ? (
          <div className="flex min-h-64 flex-col items-center justify-center px-6 py-12 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-50 text-blue-600"><CalendarCheck className="h-7 w-7" /></div>
            <h3 className="mt-4 font-semibold text-slate-900">No leave requests to display</h3>
            <p className="mt-1 max-w-md text-sm leading-6 text-slate-500">{requests.length === 0 ? 'When a teacher applies for leave it will appear here and you will be notified.' : 'No requests match the current filter.'}</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-100 text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                <tr>{['Teacher', 'Leave type', 'Dates', 'Reason', 'Status', 'Actions'].map(h => <th key={h} className="px-5 py-3 font-semibold">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filtered.map(r => (
                  <tr key={r.id} className="align-top">
                    <td className="px-5 py-4 font-medium text-slate-900">{r.teacherName}</td>
                    <td className="px-5 py-4 capitalize text-slate-600">{r.leaveType}</td>
                    <td className="whitespace-nowrap px-5 py-4 text-slate-600">{r.startDate === r.endDate ? r.startDate : `${r.startDate} – ${r.endDate}`}</td>
                    <td className="max-w-xs px-5 py-4 text-slate-600">{r.reason}{r.decisionNote && <div className="mt-1 text-xs text-slate-400">Note: {r.decisionNote}</div>}</td>
                    <td className="px-5 py-4"><span className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize ring-1 ring-inset ${statusClass(r.status)}`}>{r.status}</span></td>
                    <td className="px-5 py-4">
                      {r.status !== 'pending' ? <span className="text-xs text-slate-400">—</span> : acting?.id === r.id ? (
                        <div className="w-56 space-y-2">
                          <textarea value={note} onChange={e => setNote(e.target.value)} maxLength={500} rows={2} placeholder="Optional note to the teacher" className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs outline-none focus:border-blue-400" />
                          <div className="flex gap-2">
                            <button type="button" disabled={saving} onClick={confirm} className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white disabled:opacity-60 ${acting.decision === 'approved' ? 'bg-emerald-600 hover:bg-emerald-700' : 'bg-rose-600 hover:bg-rose-700'}`}>{saving ? 'Saving…' : `Confirm ${acting.decision === 'approved' ? 'approval' : 'rejection'}`}</button>
                            <button type="button" disabled={saving} onClick={() => { setActing(null); setNote(''); }} className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-50">Back</button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex gap-2">
                          <button type="button" onClick={() => { setActing({ id: r.id, decision: 'approved' }); setNote(''); }} className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100"><CheckCircle2 className="h-3.5 w-3.5" /> Approve</button>
                          <button type="button" onClick={() => { setActing({ id: r.id, decision: 'rejected' }); setNote(''); }} className="inline-flex items-center gap-1 rounded-lg bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"><XCircle className="h-3.5 w-3.5" /> Reject</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
