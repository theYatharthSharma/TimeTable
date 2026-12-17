import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Bell, CheckCheck, CalendarDays, ClipboardList, Info, Megaphone, Search, SlidersHorizontal } from 'lucide-react';
import { notificationService, type AppNotification } from '../services/notificationService';

type NotificationFilter = 'all' | 'unread' | 'read';

const categoryIcon = (category: AppNotification['category']) =>
  category === 'leave' ? CalendarDays : category === 'timetable' ? ClipboardList : category === 'notice' ? Megaphone : Info;

/** Notification centre: the signed-in user's own notifications, with read state. */
export const NotificationsPage: React.FC = () => {
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<NotificationFilter>('all');
  const [search, setSearch] = useState('');
  const [showFilters, setShowFilters] = useState(false);

  const load = useCallback(async () => {
    try {
      setNotifications(await notificationService.list());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load notifications.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const unread = notifications.filter(n => !n.read).length;

  const visible = useMemo(() => notifications.filter(n => {
    const query = search.trim().toLowerCase();
    return (filter === 'all' || (filter === 'unread' ? !n.read : n.read))
      && (!query || `${n.title} ${n.message}`.toLowerCase().includes(query));
  }), [notifications, filter, search]);

  const markRead = async (id: string) => {
    setNotifications(list => list.map(n => (n.id === id ? { ...n, read: true } : n)));
    try { await notificationService.markRead(id); } catch { await load(); }
  };

  const markAll = async () => {
    setNotifications(list => list.map(n => ({ ...n, read: true })));
    try { await notificationService.markAllRead(); } catch { await load(); }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-blue-700"><Bell className="h-4 w-4" /> Updates and activity</div>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">Notifications</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">Stay informed about leave applications, timetable activity and important school updates.</p>
        </div>
        <button type="button" onClick={markAll} disabled={unread === 0} className="inline-flex items-center justify-center gap-2 self-start rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 shadow-sm hover:bg-slate-50 disabled:cursor-not-allowed disabled:text-slate-400">
          <CheckCheck className="h-4 w-4" /> Mark all as read
        </button>
      </div>

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-col gap-3 border-b border-slate-100 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div><h2 className="font-semibold text-slate-900">Your activity</h2><p className="mt-0.5 text-xs text-slate-500">{unread} unread</p></div>
          <div className="flex gap-2">
            <label className="relative min-w-0 flex-1 sm:w-56 sm:flex-none">
              <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search notifications" className="w-full rounded-xl border border-slate-200 py-2 pl-9 pr-3 text-sm outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
            </label>
            <button type="button" onClick={() => setShowFilters(v => !v)} aria-expanded={showFilters} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"><SlidersHorizontal className="h-4 w-4" /><span className="hidden sm:inline">Filter</span></button>
          </div>
        </div>
        {showFilters && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-3">
            <span className="mr-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Show</span>
            {(['all', 'unread', 'read'] as NotificationFilter[]).map(value => (
              <button key={value} type="button" onClick={() => setFilter(value)} className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize transition ${filter === value ? 'bg-blue-600 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-100'}`}>{value === 'all' ? 'All notifications' : value}</button>
            ))}
          </div>
        )}
        {error && <div className="m-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        {loading ? <p className="p-6 text-sm text-slate-500">Loading…</p> : visible.length === 0 ? (
          <div className="flex min-h-72 flex-col items-center justify-center px-6 py-12 text-center">
            <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-blue-50 text-blue-600"><Bell className="h-7 w-7" /></div>
            <h3 className="mt-4 font-semibold text-slate-900">You’re all caught up</h3>
            <p className="mt-1 max-w-md text-sm leading-6 text-slate-500">{notifications.length === 0 ? 'New leave requests and decisions will show up here.' : 'No notifications match the current filter.'}</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {visible.map(n => {
              const Icon = categoryIcon(n.category);
              return (
                <article key={n.id} className={`flex gap-3 px-4 py-4 sm:px-5 ${n.read ? '' : 'bg-blue-50/30'}`}>
                  <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-600"><Icon className="h-5 w-5" /></div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-semibold text-slate-900">{n.title}</h3>{!n.read && <span className="h-2 w-2 rounded-full bg-blue-600" />}</div>
                    <p className="mt-1 text-sm leading-6 text-slate-600">{n.message}</p>
                    <p className="mt-2 text-xs text-slate-400">{new Date(n.createdAt).toLocaleString()}</p>
                  </div>
                  {!n.read && <button type="button" onClick={() => markRead(n.id)} className="self-start rounded-lg px-2 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50">Mark read</button>}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
};
