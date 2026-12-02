/**
 * Shared request policy for every server call (FRONTEND_ARCHITECTURE §4): same-origin cookies, the CSRF header on
 * unsafe methods, Accept-Language, an Idempotency-Key per user action, and RFC 9457 problems as typed errors.
 */
export interface ProblemBody {
  type?: string;
  title?: string;
  status?: number;
  code?: string;
  detail?: string;
  request_id?: string;
  rule?: string;
  errors?: { field?: string; param?: string; code?: string; message?: string; row?: string }[];
  [key: string]: unknown;
}

export class ProblemError extends Error {
  readonly status: number;
  readonly code: string;
  readonly body: ProblemBody;

  constructor(status: number, body: ProblemBody) {
    super(body.title ?? body.detail ?? `HTTP ${status}`);
    this.name = 'ProblemError';
    this.status = status;
    this.code = body.code ?? `http.${status}`;
    this.body = body;
  }

  get requestId(): string | undefined {
    return this.body.request_id;
  }
}

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
let language = 'en';

export function setRequestLanguage(locale: string): void {
  language = locale;
}

export function csrfToken(): string | undefined {
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match?.[1] ? decodeURIComponent(match[1]) : undefined;
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

/** Applies the request policy to a Request (used by the generated client's middleware and by the allauth calls). */
export function applyPolicy(request: Request): Request {
  request.headers.set('Accept-Language', language);
  request.headers.set('X-Requested-With', 'northstar-spa');
  if (UNSAFE.has(request.method)) {
    const token = csrfToken();
    if (token) request.headers.set('X-CSRFToken', token);
  }
  return request;
}

export async function problemFrom(response: Response): Promise<ProblemError> {
  try {
    return new ProblemError(response.status, (await response.clone().json()) as ProblemBody);
  } catch {
    return new ProblemError(response.status, { title: response.statusText });
  }
}
