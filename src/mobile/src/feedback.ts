// The save/retry rules of the web page, used as they are (app/static/feedback.js).
export type Job = { requestId: string; action: 'accepted' | 'rejected'; suggestionId: string | null };
export type SaveSnapshot = {
  hasSaved: boolean;
  jobs: (Job & { state: 'saving' | 'waiting' | 'failed'; message: string })[];
};
export type Saver = {
  save(requestId: string, action: Job['action'], suggestionId?: string | null): Promise<true>;
  retryFailed(): Promise<unknown>;
  clear(): void;
};
export type RequestError = Error & { status: number; code: string; retryable: boolean };

type FeedbackTools = {
  RequestError: new (
    message: string,
    options?: { status?: number; code?: string; retryable?: boolean },
  ) => RequestError;
  withTimeout<T>(
    operation: (signal: AbortSignal) => Promise<T>,
    timeoutMs: number,
    options?: { signal?: AbortSignal },
  ): Promise<T>;
  readResponse(response: Response): Promise<any>;
  normalizeError(error: unknown): RequestError;
  createSaver(options: {
    send: (job: Job, signal: AbortSignal) => Promise<unknown>;
    onChange: (snapshot: SaveSnapshot) => void;
    timeoutMs: number;
  }): Saver;
};

export const feedback = require('../../../app/static/feedback.js') as FeedbackTools;
