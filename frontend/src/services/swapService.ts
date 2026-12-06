import { schoolRequest } from './schoolApi';

export type SwapScope = 'day' | 'week' | 'permanent';
export type SwapStatus = 'pending' | 'accepted' | 'declined' | 'cancelled' | 'expired';

export interface Lesson {
  day: string;
  period: number;
  sectionLabel: string;
  subjectName: string;
}
export interface LessonOption extends Lesson { entryId: string }
export interface Colleague { id: string; name: string; lessons: LessonOption[] }
export interface SwapOptions { myLessons: LessonOption[]; colleagues: Colleague[] }

export interface SwapRequestItem {
  id: string;
  direction: 'outgoing' | 'incoming';
  requesterName: string;
  targetName: string;
  requesterLesson: Lesson;
  targetLesson: Lesson;
  scope: SwapScope;
  effectiveDate: string | null;
  message: string | null;
  status: SwapStatus;
  createdAt: string;
  respondedAt: string | null;
}

interface BLesson { day: string; period: number; section_label: string; subject_name: string }
interface BOption extends BLesson { entry_id: string }
interface BRequest {
  id: string; direction: 'outgoing' | 'incoming'; requester_name: string; target_name: string;
  requester_lesson: BLesson; target_lesson: BLesson; scope: SwapScope; effective_date: string | null;
  message: string | null; status: SwapStatus; created_at: string; responded_at: string | null;
}

const lesson = (l: BLesson): Lesson => ({ day: l.day, period: l.period, sectionLabel: l.section_label, subjectName: l.subject_name });
const option = (l: BOption): LessonOption => ({ ...lesson(l), entryId: l.entry_id });
const request = (r: BRequest): SwapRequestItem => ({
  id: r.id, direction: r.direction, requesterName: r.requester_name, targetName: r.target_name,
  requesterLesson: lesson(r.requester_lesson), targetLesson: lesson(r.target_lesson),
  scope: r.scope, effectiveDate: r.effective_date, message: r.message, status: r.status,
  createdAt: r.created_at, respondedAt: r.responded_at,
});

export const swapService = {
  /** My lessons, plus every colleague's lessons, to pick a swap from. */
  async options(): Promise<SwapOptions> {
    const d = await schoolRequest<{ my_lessons: BOption[]; colleagues: { id: string; name: string; lessons: BOption[] }[] }>('/swap-requests/options');
    return {
      myLessons: d.my_lessons.map(option),
      colleagues: d.colleagues.map(c => ({ id: c.id, name: c.name, lessons: c.lessons.map(option) })),
    };
  },
  /** Requests I sent and requests sent to me. */
  async mine(): Promise<SwapRequestItem[]> {
    return (await schoolRequest<BRequest[]>('/swap-requests/mine')).map(request);
  },
  /** Ask a colleague to swap. `date` is required for 'day' and 'week'. */
  async create(input: { myEntryId: string; targetEntryId: string; scope: SwapScope; date?: string; message?: string }): Promise<SwapRequestItem> {
    return request(await schoolRequest<BRequest>('/swap-requests', {
      method: 'POST',
      body: JSON.stringify({
        my_entry_id: input.myEntryId, target_entry_id: input.targetEntryId, scope: input.scope,
        date: input.date || null, message: input.message?.trim() || null,
      }),
    }));
  },
  async respond(id: string, action: 'accept' | 'decline'): Promise<SwapRequestItem> {
    return request(await schoolRequest<BRequest>(`/swap-requests/${id}/respond`, { method: 'POST', body: JSON.stringify({ action }) }));
  },
  async cancel(id: string): Promise<SwapRequestItem> {
    return request(await schoolRequest<BRequest>(`/swap-requests/${id}/cancel`, { method: 'POST' }));
  },
};
