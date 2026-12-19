/** One place that turns a failed response (or a dead connection) into a message a person can act on. */

export const NETWORK_ERROR_MESSAGE =
  "Can't reach the server. It may be offline, restarting, or have hit an error. Check that the backend is running (and look at its terminal for an error), then try again.";

const humanize = (name: string): string => {
  const text = name.replace(/_/g, ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
};

/**
 * The reason an API call failed. The server sends `detail` as plain text for normal errors (for example a
 * timetable that cannot be generated), as a list for input validation, or as an object with a message.
 */
export async function readError(response: Response): Promise<string> {
  try {
    const detail = (await response.clone().json())?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      const parts = detail.map((item: { msg?: string; loc?: unknown[] }) => {
        const message = String(item?.msg ?? 'Invalid value').replace(/^Value error, /, '');
        const field = Array.isArray(item?.loc) ? item.loc[item.loc.length - 1] : undefined;
        return typeof field === 'string' && field !== 'body' ? `${humanize(field)}: ${message}` : message;
      });
      if (parts.length) return parts.join('; ');
    }
    if (typeof detail?.message === 'string') return detail.message;
  } catch {
    // Not JSON (for example a proxy error page): fall through.
  }
  return `Request failed (${response.status}).`;
}

/** fetch, but a failed connection (server down or crashed, CORS-blocked crash) gets a readable message. */
export async function safeFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init);
  } catch (error) {
    if (error instanceof TypeError) throw new Error(NETWORK_ERROR_MESSAGE);
    throw error;
  }
}
