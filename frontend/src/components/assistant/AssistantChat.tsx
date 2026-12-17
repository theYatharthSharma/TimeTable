import React, { useEffect, useRef, useState } from 'react';
import { Check, Loader2, RotateCcw, Send, Sparkles, X } from 'lucide-react';

import { User } from '../../types';
import { NOTIFICATIONS_CHANGED } from '../../services/notificationService';
import {
  assistantService,
  AssistantChoice,
  AssistantError,
  AssistantProposal,
  AssistantReply,
} from '../../services/assistantService';

interface ChatMessage {
  id: number;
  from: 'user' | 'assistant';
  text: string;
  error?: boolean;
  choices?: AssistantChoice[];
  choicesUsed?: boolean;
  proposal?: AssistantProposal;
  proposalState?: 'open' | 'closed';
}

const MAX_LENGTH = 500;

const welcome = (user: User): string =>
  user.role === 'principal'
    ? 'Hi! I can publish a notice to your teachers. For example: \u201cTell all teachers the PTM is on Saturday at 10 am\u201d. I\u2019ll always show you what I\u2019ll send and wait for your confirmation.'
    : 'Hi! I can apply for leave or request a lesson swap for you. For example: \u201cApply leave for 16 Dec for personal reasons\u201d. I\u2019ll always ask you to confirm before anything changes.';

/**
 * Floating chat. It renders nothing unless the server says this user has the assistant
 * (admin grants it to a principal; that school's teachers inherit it).
 * Nothing the assistant proposes happens until the user presses Confirm.
 */
export const AssistantChat: React.FC<{ currentUser: User }> = ({ currentUser }) => {
  const [enabled, setEnabled] = useState(false);
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const bottomRef = useRef<HTMLDivElement>(null);

  const push = (message: Omit<ChatMessage, 'id'>) =>
    setMessages(current => [...current, { ...message, id: nextId.current++ }]);
  const patch = (id: number, changes: Partial<ChatMessage>) =>
    setMessages(current => current.map(m => (m.id === id ? { ...m, ...changes } : m)));
  const start = () => {
    nextId.current = 1;
    setDraftId(null);
    setMessages([{ id: nextId.current++, from: 'assistant', text: welcome(currentUser) }]);
  };

  // Ask the server whether the assistant is on: at load and every time the panel opens or closes,
  // so switching it off takes effect without a full reload.
  useEffect(() => {
    let cancelled = false;
    assistantService
      .getStatus()
      .then(on => { if (!cancelled) setEnabled(on); })
      .catch(() => { if (!cancelled) setEnabled(false); });
    return () => { cancelled = true; };
  }, [currentUser.id, open]);

  useEffect(() => { if (open && messages.length === 0) start(); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, busy]);

  if (!enabled) return null;

  const showReply = (reply: AssistantReply) => {
    setDraftId(reply.kind === 'needs_input' ? reply.draftId ?? null : null);
    push({
      from: 'assistant',
      text: reply.text,
      choices: reply.choices.length ? reply.choices : undefined,
      proposal: reply.proposal,
      proposalState: reply.proposal ? 'open' : undefined,
    });
  };

  const showError = (error: unknown) => {
    if (error instanceof AssistantError && error.status === 403) setEnabled(false);
    const text = error instanceof Error ? error.message : 'Something went wrong. Please try again.';
    push({ from: 'assistant', text, error: true });
  };

  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    try { await task(); } catch (error) { showError(error); } finally { setBusy(false); }
  };

  const send = () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput('');
    push({ from: 'user', text });
    void run(async () => showReply(await assistantService.sendText(text, draftId ?? undefined)));
  };

  const choose = (messageId: number, choice: AssistantChoice) => {
    if (busy) return;
    patch(messageId, { choicesUsed: true });
    push({ from: 'user', text: choice.label });
    void run(async () => showReply(await assistantService.sendChoice(choice, draftId ?? undefined)));
  };

  const decide = (messageId: number, proposal: AssistantProposal, action: 'confirm' | 'cancel') => {
    if (busy) return;
    void run(async () => {
      try {
        const reply = action === 'confirm'
          ? await assistantService.confirm(proposal.actionId)
          : await assistantService.cancel(proposal.actionId);
        patch(messageId, { proposalState: 'closed' });
        setDraftId(null);
        push({ from: 'assistant', text: reply.text });
        if (action === 'confirm') window.dispatchEvent(new Event(NOTIFICATIONS_CHANGED));
      } catch (error) {
        // 404/409/410 mean this card can no longer be used; anything else leaves it open to retry.
        if (error instanceof AssistantError && [404, 409, 410].includes(error.status)) {
          patch(messageId, { proposalState: 'closed' });
        }
        throw error;
      }
    });
  };

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Open the assistant"
        className="fixed bottom-5 right-5 z-40 flex h-12 w-12 items-center justify-center rounded-full bg-blue-600 text-white shadow-lg transition-colors hover:bg-blue-700"
      >
        <Sparkles className="h-5 w-5" />
      </button>
    );
  }

  return (
    <section
      role="dialog"
      aria-label="Assistant"
      className="fixed bottom-4 right-4 z-40 flex h-[32rem] max-h-[80vh] w-[min(24rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
    >
      <header className="flex shrink-0 items-center justify-between border-b border-slate-100 px-4 py-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Sparkles className="h-4 w-4 text-blue-600" /> Assistant
        </div>
        <div className="flex items-center gap-1">
          <button type="button" onClick={start} aria-label="Start a new chat" title="New chat"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800">
            <RotateCcw className="h-4 w-4" />
          </button>
          <button type="button" onClick={() => setOpen(false)} aria-label="Close the assistant"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800">
            <X className="h-4 w-4" />
          </button>
        </div>
      </header>

      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
        {messages.map(m => (
          <div key={m.id} className={m.from === 'user' ? 'flex justify-end' : 'flex justify-start'}>
            <div className="max-w-[85%] space-y-2">
              <div
                className={`whitespace-pre-wrap break-words rounded-2xl px-3 py-2 text-xs leading-relaxed ${
                  m.from === 'user'
                    ? 'bg-blue-600 text-white'
                    : m.error ? 'bg-rose-50 text-rose-700' : 'bg-slate-100 text-slate-800'
                }`}
              >
                {m.text}
              </div>

              {m.choices && (
                <div className="flex flex-wrap gap-1.5">
                  {m.choices.map(choice => (
                    <button
                      key={`${choice.field}:${choice.value}`}
                      type="button"
                      disabled={busy || m.choicesUsed}
                      onClick={() => choose(m.id, choice)}
                      className="rounded-full border border-blue-200 bg-white px-3 py-1 text-xs font-medium text-blue-700 transition-colors hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {choice.label}
                    </button>
                  ))}
                </div>
              )}

              {m.proposal && (
                <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs">
                  <dl className="space-y-1.5 text-xs">
                    {m.proposal.rows.map(row => (
                      <div key={row.label} className="flex gap-2">
                        <dt className="w-20 shrink-0 font-medium text-slate-500">{row.label}</dt>
                        <dd className="min-w-0 break-words text-slate-900">{row.value}</dd>
                      </div>
                    ))}
                  </dl>
                  {m.proposalState === 'open' ? (
                    <div className="mt-3 flex gap-2">
                      <button type="button" disabled={busy} onClick={() => decide(m.id, m.proposal!, 'confirm')}
                        className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60">
                        {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />} Confirm
                      </button>
                      <button type="button" disabled={busy} onClick={() => decide(m.id, m.proposal!, 'cancel')}
                        className="flex-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 transition-colors hover:bg-slate-50 disabled:opacity-60">
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-slate-400">This request is closed.</p>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
        {busy && (
          <div className="flex items-center gap-2 text-xs text-slate-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Thinking…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        className="shrink-0 border-t border-slate-100 p-3"
        onSubmit={e => { e.preventDefault(); send(); }}
      >
        <div className="flex items-center gap-2">
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            maxLength={MAX_LENGTH}
            disabled={busy}
            placeholder="Type what you need…"
            aria-label="Message"
            className="min-w-0 flex-1 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:ring-2 focus:ring-blue-600 disabled:bg-slate-50"
          />
          <button type="submit" disabled={busy || !input.trim()} aria-label="Send"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white transition-colors hover:bg-blue-700 disabled:opacity-50">
            <Send className="h-4 w-4" />
          </button>
        </div>
        {input.length > 400 && (
          <p className="mt-1 text-right text-[11px] text-slate-400">{input.length}/{MAX_LENGTH}</p>
        )}
      </form>
    </section>
  );
};
