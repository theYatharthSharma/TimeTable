import API_BASE_URL from './apiConfig';
import { readError } from './authService';
import { authenticatedFetch } from './authenticatedFetch';

export interface AssistantChoice { field: string; value: string; label: string }
export interface AssistantRow { label: string; value: string }
export interface AssistantProposal { actionId: string; actionType: string; rows: AssistantRow[]; expiresAt: string }
export interface AssistantReply {
  kind: 'reply' | 'needs_input' | 'proposal';
  text: string;
  draftId?: string;
  choices: AssistantChoice[];
  proposal?: AssistantProposal;
}

interface BackendReply {
  kind: AssistantReply['kind'];
  text: string;
  draft_id: string | null;
  choices: AssistantChoice[] | null;
  proposal: { action_id: string; action_type: string; rows: AssistantRow[]; expires_at: string } | null;
}

/** An error from the assistant API; `status` lets the chat react (403 = switched off, 409/410 = already handled). */
export class AssistantError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'AssistantError';
    this.status = status;
  }
}

export function mapReply(raw: BackendReply): AssistantReply {
  return {
    kind: raw.kind,
    text: raw.text,
    draftId: raw.draft_id ?? undefined,
    choices: raw.choices ?? [],
    proposal: raw.proposal
      ? {
          actionId: raw.proposal.action_id,
          actionType: raw.proposal.action_type,
          rows: raw.proposal.rows,
          expiresAt: raw.proposal.expires_at,
        }
      : undefined,
  };
}

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await authenticatedFetch(`${API_BASE_URL}/assistant${path}`, {
    method: body === undefined && path === '/status' ? 'GET' : 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new AssistantError(await readError(response), response.status);
  return (await response.json()) as T;
}

export const assistantService = {
  /** Does this user have the assistant? (admin grant -> principal -> that school's teachers) */
  async getStatus(): Promise<boolean> {
    return (await request<{ enabled: boolean }>('/status')).enabled;
  },
  async sendText(text: string, draftId?: string): Promise<AssistantReply> {
    return mapReply(await request<BackendReply>('/message', { text, draft_id: draftId ?? null }));
  },
  async sendChoice(choice: AssistantChoice, draftId?: string): Promise<AssistantReply> {
    return mapReply(await request<BackendReply>('/message', { choice, draft_id: draftId ?? null }));
  },
  async confirm(actionId: string): Promise<AssistantReply> {
    return mapReply(await request<BackendReply>(`/actions/${actionId}/confirm`, {}));
  },
  async cancel(actionId: string): Promise<AssistantReply> {
    return mapReply(await request<BackendReply>(`/actions/${actionId}/cancel`, {}));
  },
};
