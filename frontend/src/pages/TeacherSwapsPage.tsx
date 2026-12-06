import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeftRight, Check, MessageSquare, TriangleAlert } from 'lucide-react';
import { swapService, type Lesson, type SwapOptions, type SwapRequestItem, type SwapScope } from '../services/swapService';

const SCOPES: { id: SwapScope; title: string; help: string }[] = [
  { id: 'day', title: 'This day only', help: 'Applies on one date, then the timetable returns to normal.' },
  { id: 'week', title: 'This week only', help: 'Applies to both lessons during the chosen week (Mon–Sat).' },
  { id: 'permanent', title: 'Permanent change', help: 'Changes the timetable for every week from now on.' },
];
const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

const parse = (iso: string) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
const toIso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const weekdayOf = (iso: string) => WEEKDAYS[parse(iso).getDay()];
const mondayOf = (iso: string) => { const d = parse(iso); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return toIso(d); };
const lessonText = (l: Lesson) => `${l.day} · Period ${l.period} · ${l.sectionLabel} · ${l.subjectName}`;

const scopeSentence = (scope: SwapScope, date: string | null) =>
  scope === 'permanent' ? 'Permanently: the timetable changes for every week.'
    : scope === 'day' ? `Only on ${date ? `${weekdayOf(date)} ${date}` : 'the chosen date'}; the timetable returns to normal afterwards.`
      : `Only during the week of ${date ? mondayOf(date) : 'the chosen week'}; the timetable returns to normal afterwards.`;

const scopeShort = (r: SwapRequestItem) =>
  r.scope === 'permanent' ? 'Permanent' : r.scope === 'day' ? `${r.effectiveDate} only` : `Week of ${mondayOf(r.effectiveDate ?? '')}`;

const statusClass = (s: string) =>
  s === 'accepted' ? 'bg-emerald-50 text-emerald-700 ring-emerald-600/20'
    : s === 'declined' ? 'bg-rose-50 text-rose-700 ring-rose-600/20'
      : s === 'pending' ? 'bg-amber-50 text-amber-700 ring-amber-600/20'
        : 'bg-slate-100 text-slate-600 ring-slate-500/20';

const field = 'mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-blue-400';

/** Teacher swap workspace: propose, confirm the scope, and respond to colleagues. */
export const TeacherSwapsPage: React.FC = () => {
  const [options, setOptions] = useState<SwapOptions | null>(null);
  const [requests, setRequests] = useState<SwapRequestItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [myEntryId, setMyEntryId] = useState('');
  const [colleagueId, setColleagueId] = useState('');
  const [targetEntryId, setTargetEntryId] = useState('');
  const [scope, setScope] = useState<SwapScope | ''>('');
  const [date, setDate] = useState('');
  const [message, setMessage] = useState('');
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const [o, r] = await Promise.all([swapService.options(), swapService.mine()]);
      setOptions(o); setRequests(r); setLoadError(null);
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Unable to load swap data.');
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const myLesson = options?.myLessons.find(l => l.entryId === myEntryId);
  const colleague = options?.colleagues.find(c => c.id === colleagueId);
  const targetLesson = colleague?.lessons.find(l => l.entryId === targetEntryId);
  const today = toIso(new Date());

  const problem = useMemo(() => {
    if (scope === 'day' && myLesson && targetLesson && myLesson.day !== targetLesson.day)
      return `A one-day swap needs both lessons on the same weekday (yours is ${myLesson.day}, theirs is ${targetLesson.day}). Choose “This week only” or “Permanent”.`;
    if (scope === 'day' && date && myLesson && weekdayOf(date) !== myLesson.day)
      return `Pick a date that falls on a ${myLesson.day}.`;
    return null;
  }, [scope, date, myLesson, targetLesson]);

  const canReview = Boolean(myLesson && targetLesson && scope && (scope === 'permanent' || date) && !problem);

  const send = async () => {
    if (!myLesson || !targetLesson || !scope) return;
    setBusy(true); setFeedback(null);
    try {
      await swapService.create({ myEntryId: myLesson.entryId, targetEntryId: targetLesson.entryId, scope, date: scope === 'permanent' ? undefined : date, message });
      setFeedback({ kind: 'ok', text: `Request sent to ${colleague?.name}. You'll be notified when they respond.` });
      setMyEntryId(''); setColleagueId(''); setTargetEntryId(''); setScope(''); setDate(''); setMessage(''); setConfirming(false);
      await load();
    } catch (e) {
      setConfirming(false);
      setFeedback({ kind: 'error', text: e instanceof Error ? e.message : 'Unable to send the request.' });
    } finally {
      setBusy(false);
    }
  };

  const act = async (fn: () => Promise<unknown>, okText: string) => {
    setBusy(true); setFeedback(null);
    try { await fn(); setFeedback({ kind: 'ok', text: okText }); }
    catch (e) { setFeedback({ kind: 'error', text: e instanceof Error ? e.message : 'Something went wrong.' }); }
    finally { setBusy(false); await load(); }
  };

  const incoming = requests.filter(r => r.direction === 'incoming');
  const outgoing = requests.filter(r => r.direction === 'outgoing');

  const card = (r: SwapRequestItem) => {
    const incomingCard = r.direction === 'incoming';
    return (
      <li key={r.id} className="rounded-xl border border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-900">{incomingCard ? `${r.requesterName} → you` : `You → ${r.targetName}`}</div>
          <span className={`rounded-full px-2.5 py-1 text-xs font-medium capitalize ring-1 ring-inset ${statusClass(r.status)}`}>{r.status}</span>
        </div>
        <dl className="mt-3 space-y-1.5 text-xs text-slate-600">
          <div><dt className="inline font-semibold text-slate-700">{incomingCard ? 'You would teach: ' : 'You give: '}</dt><dd className="inline">{lessonText(r.requesterLesson)}</dd></div>
          <div><dt className="inline font-semibold text-slate-700">{incomingCard ? 'They would teach: ' : 'You take: '}</dt><dd className="inline">{lessonText(r.targetLesson)}</dd></div>
          <div><dt className="inline font-semibold text-slate-700">Applies: </dt><dd className="inline">{scopeShort(r)}</dd></div>
        </dl>
        {r.message && <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">“{r.message}”</p>}
        {r.status === 'pending' && incomingCard && (
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={() => act(() => swapService.respond(r.id, 'accept'), 'Swap accepted. The timetable is updated and your principal has been notified.')} className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60">
              Accept {r.scope === 'permanent' ? 'permanent change' : r.scope === 'day' ? '(this day only)' : '(this week only)'}
            </button>
            <button type="button" disabled={busy} onClick={() => act(() => swapService.respond(r.id, 'decline'), 'Swap declined.')} className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60">Decline</button>
          </div>
        )}
        {r.status === 'pending' && !incomingCard && (
          <button type="button" disabled={busy} onClick={() => act(() => swapService.cancel(r.id), 'Request cancelled.')} className="mt-3 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-60">Cancel request</button>
        )}
      </li>
    );
  };

  const empty = (title: string, hint: string) => (
    <div className="mt-5 flex min-h-32 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 px-4 text-center">
      <p className="text-sm font-medium text-slate-700">{title}</p><p className="mt-1 text-xs leading-5 text-slate-500">{hint}</p>
    </div>
  );

  return (
    <div className="space-y-6">
      <div>
        <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><ArrowLeftRight className="h-4 w-4" /> Timetable coordination</div>
        <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">Class & Period Swaps</h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">Swap a lesson with a colleague. If they accept, the timetable updates and your principal is notified.</p>
      </div>

      {loading && <p className="text-sm text-slate-500">Loading…</p>}
      {loadError && <p className="rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{loadError}</p>}
      {feedback && <p role="status" className={`rounded-xl p-3 text-sm ${feedback.kind === 'ok' ? 'bg-emerald-50 text-emerald-800' : 'bg-rose-50 text-rose-700'}`}>{feedback.text}</p>}

      {options && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="font-semibold text-slate-900">Propose a swap</h2>
          {options.myLessons.length === 0 ? empty('You have no lessons to swap', 'Lessons appear here once a timetable has been generated for you.') : !confirming ? (
            <form className="mt-4 space-y-4" onSubmit={e => { e.preventDefault(); if (canReview) setConfirming(true); }}>
              <div className="grid gap-4 md:grid-cols-3">
                <label className="block text-sm font-medium text-slate-700">Your lesson to give away
                  <select value={myEntryId} onChange={e => setMyEntryId(e.target.value)} className={field}>
                    <option value="">Select your lesson</option>
                    {options.myLessons.map(l => <option key={l.entryId} value={l.entryId}>{lessonText(l)}</option>)}
                  </select>
                </label>
                <label className="block text-sm font-medium text-slate-700">Colleague
                  <select value={colleagueId} onChange={e => { setColleagueId(e.target.value); setTargetEntryId(''); }} className={field}>
                    <option value="">Select a teacher</option>
                    {options.colleagues.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </label>
                <label className="block text-sm font-medium text-slate-700">Their lesson you will take
                  <select value={targetEntryId} disabled={!colleague} onChange={e => setTargetEntryId(e.target.value)} className={`${field} disabled:bg-slate-50`}>
                    <option value="">{colleague ? 'Select their lesson' : 'Choose a teacher first'}</option>
                    {colleague?.lessons.map(l => <option key={l.entryId} value={l.entryId}>{lessonText(l)}</option>)}
                  </select>
                </label>
              </div>

              <fieldset>
                <legend className="text-sm font-medium text-slate-700">How long should this swap last?</legend>
                <div className="mt-2 grid gap-3 md:grid-cols-3">
                  {SCOPES.map(s => (
                    <label key={s.id} className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-sm ${scope === s.id ? 'border-blue-500 bg-blue-50/50' : 'border-slate-200 hover:bg-slate-50'}`}>
                      <input type="radio" name="scope" value={s.id} checked={scope === s.id} onChange={() => setScope(s.id)} className="mt-1" />
                      <span><span className="block font-semibold text-slate-900">{s.title}</span><span className="mt-0.5 block text-xs leading-5 text-slate-500">{s.help}</span></span>
                    </label>
                  ))}
                </div>
              </fieldset>

              {(scope === 'day' || scope === 'week') && (
                <label className="block max-w-xs text-sm font-medium text-slate-700">
                  {scope === 'day' ? `Date${myLesson ? ` (a ${myLesson.day})` : ''}` : 'Any date in the week'}
                  <input type="date" value={date} min={today} onChange={e => setDate(e.target.value)} className={field} />
                </label>
              )}
              <label className="block text-sm font-medium text-slate-700">Message (optional)
                <input value={message} maxLength={500} onChange={e => setMessage(e.target.value)} placeholder="Why do you need the swap?" className={field} />
              </label>
              {problem && <p className="flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-sm text-amber-800"><TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />{problem}</p>}
              <button type="submit" disabled={!canReview} className="rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50">Review swap</button>
            </form>
          ) : (
            <div className="mt-4 space-y-4" role="group" aria-label="Confirm swap">
              <h3 className="text-sm font-semibold text-slate-900">Please confirm this swap</h3>
              <dl className="space-y-2 rounded-xl bg-slate-50 p-4 text-sm text-slate-700">
                <div><dt className="inline font-semibold">You will teach: </dt><dd className="inline">{targetLesson && lessonText(targetLesson)} (currently {colleague?.name}’s)</dd></div>
                <div><dt className="inline font-semibold">{colleague?.name} will teach: </dt><dd className="inline">{myLesson && lessonText(myLesson)}</dd></div>
                <div className={scope === 'permanent' ? 'font-semibold text-rose-700' : ''}><dt className="inline font-semibold">Applies: </dt><dd className="inline">{scope && scopeSentence(scope, date || null)}</dd></div>
              </dl>
              <p className="text-xs text-slate-500">{colleague?.name} must accept before anything changes. Your principal is notified once they do.</p>
              <div className="flex gap-2">
                <button type="button" disabled={busy} onClick={send} className="rounded-xl bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-60">{busy ? 'Sending…' : 'Send request'}</button>
                <button type="button" disabled={busy} onClick={() => setConfirming(false)} className="rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-50">Back</button>
              </div>
            </div>
          )}
        </section>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-3"><span className="rounded-xl bg-emerald-50 p-3 text-emerald-600"><Check className="h-5 w-5" /></span><div><h2 className="font-semibold text-slate-900">Incoming proposals</h2><p className="text-sm text-slate-500">Requests from other teachers</p></div></div>
          {incoming.length === 0 ? empty('No incoming proposals', 'When a colleague asks to swap with you, it appears here.') : <ul className="mt-5 space-y-3">{incoming.map(card)}</ul>}
        </section>
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-3"><span className="rounded-xl bg-blue-50 p-3 text-blue-600"><MessageSquare className="h-5 w-5" /></span><div><h2 className="font-semibold text-slate-900">My proposals</h2><p className="text-sm text-slate-500">Swaps you have requested</p></div></div>
          {outgoing.length === 0 ? empty('No proposals yet', 'Your submitted proposals and their status appear here.') : <ul className="mt-5 space-y-3">{outgoing.map(card)}</ul>}
        </section>
      </div>
    </div>
  );
};
