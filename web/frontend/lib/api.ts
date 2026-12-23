import type { ApiErrorBody } from "../types/control";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly body: ApiErrorBody;

  constructor(status: number, body: ApiErrorBody, fallback: string) {
    super(describeApiError(status, body, fallback));
    this.name = "ApiError";
    this.status = status;
    this.code = body.code;
    this.body = body;
  }
}

export function describeApiError(
  status: number,
  body: ApiErrorBody,
  fallback: string,
): string {
  const detail = formatDetail(body);
  if (status === 422) {
    return `비인가 명령이 거부되었습니다 (422). ${detail}`;
  }
  if (status === 409) {
    return `충돌로 실행되지 않았습니다 (409). ${detail}`;
  }
  if (status === 401) {
    return `인증이 필요합니다 (401). ${detail}`;
  }
  if (status === 503) {
    return `지금은 실행할 수 없습니다 (503). ${detail}`;
  }
  return `${fallback} (${status}). ${detail}`;
}

function formatDetail(body: ApiErrorBody): string {
  if (typeof body.message === "string" && body.message.length > 0) {
    const code = body.code ? `${body.code}: ` : "";
    return `${code}${body.message}`;
  }
  if (body.detail !== undefined) {
    return typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  }
  return "";
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT";
  token?: string;
  viewToken?: string;
  tokenHeader?: "X-Operator-Token" | "X-View-Token";
  body?: unknown;
  credentials?: RequestCredentials;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.viewToken) {
    headers["X-View-Token"] = options.viewToken;
  }
  if (options.token) {
    headers[options.tokenHeader ?? "X-Operator-Token"] = options.token;
  }
  const response = await fetch(path, {
    method: options.method ?? "GET",
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    credentials: options.credentials ?? "same-origin",
  });
  const raw: unknown = await response.json().catch(() => ({}));
  if (!response.ok) {
    const body: ApiErrorBody =
      raw !== null && typeof raw === "object" ? (raw as ApiErrorBody) : {};
    throw new ApiError(response.status, body, path);
  }
  return raw as T;
}
