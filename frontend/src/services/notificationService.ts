import { schoolRequest } from './schoolApi';

export interface AppNotification {
  id: string;
  category: 'leave' | 'timetable' | 'notice' | 'system';
  title: string;
  message: string;
  read: boolean;
  createdAt: string;
}

interface BackendNotification {
  id: string; category: AppNotification['category']; title: string; message: string;
  is_read: boolean; created_at: string;
}

/** Tells the nav badge to refresh after the read-state changes. */
export const NOTIFICATIONS_CHANGED = 'notifications:changed';
const changed = () => window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));

export const notificationService = {
  async list(): Promise<AppNotification[]> {
    const rows = await schoolRequest<BackendNotification[]>('/notifications');
    return rows.map(n => ({ id: n.id, category: n.category, title: n.title, message: n.message, read: n.is_read, createdAt: n.created_at }));
  },
  async unreadCount(): Promise<number> {
    return (await schoolRequest<{ count: number }>('/notifications/unread-count')).count;
  },
  async markRead(id: string): Promise<void> {
    await schoolRequest<void>(`/notifications/${id}/read`, { method: 'POST' });
    changed();
  },
  async markAllRead(): Promise<void> {
    await schoolRequest<void>('/notifications/read-all', { method: 'POST' });
    changed();
  },
};
