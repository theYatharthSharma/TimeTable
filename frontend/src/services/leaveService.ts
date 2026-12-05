import { schoolRequest } from './schoolApi';

export type LeaveType = 'casual' | 'sick' | 'personal' | 'other';
export type LeaveStatus = 'pending' | 'approved' | 'rejected' | 'cancelled';

export interface LeaveRequest {
  id: string;
  teacherId: string;
  teacherName: string;
  leaveType: LeaveType;
  startDate: string;
  endDate: string;
  reason: string;
  status: LeaveStatus;
  decisionNote: string | null;
  decidedAt: string | null;
  createdAt: string;
}

interface BackendLeave {
  id: string; teacher_id: string; teacher_name: string; leave_type: LeaveType;
  start_date: string; end_date: string; reason: string; status: LeaveStatus;
  decision_note: string | null; decided_at: string | null; created_at: string;
}

const map = (d: BackendLeave): LeaveRequest => ({
  id: d.id, teacherId: d.teacher_id, teacherName: d.teacher_name, leaveType: d.leave_type,
  startDate: d.start_date, endDate: d.end_date, reason: d.reason, status: d.status,
  decisionNote: d.decision_note, decidedAt: d.decided_at, createdAt: d.created_at,
});

export const leaveService = {
  /** Teacher: submit a request. Active principals of the school are notified. */
  async create(input: { leaveType: LeaveType; startDate: string; endDate: string; reason: string }): Promise<LeaveRequest> {
    const d = await schoolRequest<BackendLeave>('/leave-requests', {
      method: 'POST',
      body: JSON.stringify({ leave_type: input.leaveType, start_date: input.startDate, end_date: input.endDate, reason: input.reason }),
    });
    return map(d);
  },
  /** Teacher: own request history. */
  async listMine(): Promise<LeaveRequest[]> {
    return (await schoolRequest<BackendLeave[]>('/leave-requests/mine')).map(map);
  },
  /** Teacher: cancel a pending request. */
  async cancel(id: string): Promise<LeaveRequest> {
    return map(await schoolRequest<BackendLeave>(`/leave-requests/${id}/cancel`, { method: 'POST' }));
  },
  /** Principal: every request for the school. */
  async listForSchool(): Promise<LeaveRequest[]> {
    return (await schoolRequest<BackendLeave[]>('/leave-requests')).map(map);
  },
  /** Principal: approve or reject a pending request; the teacher is notified. */
  async decide(id: string, decision: 'approved' | 'rejected', note?: string): Promise<LeaveRequest> {
    return map(await schoolRequest<BackendLeave>(`/leave-requests/${id}/decision`, {
      method: 'POST',
      body: JSON.stringify({ decision, note: note?.trim() || null }),
    }));
  },
};
