import { API_URL } from './config';
import { feedback, type Job } from './feedback';
import { appendPhoto, type Photo } from './photo';

const GENERATE_TIMEOUT_MS = 25000;
const SHORT_TIMEOUT_MS = 5000;

export type User = { id: string; email: string };
export type Session = { user: User; csrf_token: string };
export type Suggestion = { id: string; text: string };
export type Generation = {
  request_id: string;
  provider: string;
  suggestions: Suggestion[];
  notice: string;
};
export type GenerationInput = {
  scene_hint: string;
  intent_text: string;
  selected_symbols: string[];
  parent_request_id?: string;
};
export type SymbolIdea = { symbol: string; accepted_before: boolean };
export type LexiconItem = { name: string; image: string; description: string };

let csrfToken = '';

async function request(path: string, init: RequestInit, timeoutMs: number, signal?: AbortSignal) {
  if (!API_URL) {
    throw new feedback.RequestError('No server address is set. See the mobile README.');
  }
  return feedback.withTimeout(
    async (timeoutSignal) => {
      let response: Response;
      try {
        // The session is an HttpOnly cookie. The phone's cookie store keeps it.
        response = await fetch(API_URL + path, {
          ...init,
          credentials: 'include',
          signal: timeoutSignal,
        });
      } catch {
        throw new feedback.RequestError(
          `Could not reach the server at ${API_URL}. Check the connection and try again.`,
          { code: 'NETWORK_ERROR', retryable: true },
        );
      }
      return feedback.readResponse(response);
    },
    timeoutMs,
    { signal },
  );
}

function write(method: string, path: string, body: unknown, timeoutMs: number, signal?: AbortSignal) {
  const headers: Record<string, string> = { 'X-CSRF-Token': csrfToken };
  if (body === undefined) return request(path, { method, headers }, timeoutMs, signal);
  if (body instanceof FormData) return request(path, { method, headers, body }, timeoutMs, signal);
  headers['Content-Type'] = 'application/json';
  return request(path, { method, headers, body: JSON.stringify(body) }, timeoutMs, signal);
}

function remember(session: Session): User {
  csrfToken = session.csrf_token;
  return session.user;
}

/** "mock" or the name of the real AI provider. */
export async function providerName(): Promise<string> {
  return (await request('/health', {}, SHORT_TIMEOUT_MS)).provider;
}

export async function currentUser(): Promise<User> {
  return remember(await request('/api/auth/me', {}, SHORT_TIMEOUT_MS));
}

export async function signIn(email: string, password: string): Promise<User> {
  const init = {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'OutliersAAC' },
    body: JSON.stringify({ email, password }),
  };
  return remember(await request('/api/auth/login', init, SHORT_TIMEOUT_MS));
}

export async function signOut(): Promise<void> {
  await write('POST', '/api/auth/logout', undefined, SHORT_TIMEOUT_MS);
  csrfToken = '';
}

export async function generate(input: GenerationInput, photo: Photo | null): Promise<Generation> {
  const payload = { ...input, language: 'en' };
  if (!photo) return write('POST', '/api/suggestions', payload, GENERATE_TIMEOUT_MS);
  const form = new FormData();
  form.append('payload', JSON.stringify(payload));
  await appendPhoto(form, photo);
  return write('POST', '/api/suggestions/image', form, GENERATE_TIMEOUT_MS);
}

export function sendFeedback(job: Job, signal: AbortSignal) {
  const body = { action: job.action, suggestion_id: job.suggestionId };
  const path = `/api/requests/${job.requestId}/feedback`;
  return write('PUT', path, body, SHORT_TIMEOUT_MS, signal);
}

export async function symbolIdeas(symbols: string[]): Promise<SymbolIdea[]> {
  return (await write('POST', '/api/suggestions/symbols', { symbols }, SHORT_TIMEOUT_MS)).symbols;
}

export function lexicon(place: string): Promise<LexiconItem[]> {
  return request(`/api/lexicon?query=${encodeURIComponent(place)}`, {}, SHORT_TIMEOUT_MS);
}

export const imageUrl = (path: string) => API_URL + path;
