const KEY = "rokey.gpt-conversations";

export interface GptLine {
  id: string;
  role: "operator" | "assistant";
  text: string;
  /** 화면 계층. 와이어 DialogConversationLine 에는 안 실는다. */
  notice?: "tier1" | "tier2";
  /** DialogTurnResponse.reasons. 2티어 보조 문장. */
  reasons?: string[];
}

export interface GptConversation {
  id: string;
  title: string;
  updatedAt: number;
  lines: GptLine[];
}

export function emptyConversation(now = Date.now()): GptConversation {
  return {
    id: `gpt:${now}`,
    title: "새 대화",
    updatedAt: now,
    lines: [],
  };
}

export function titleFromLines(lines: GptLine[]): string {
  const first = lines.find((line) => line.role === "operator");
  if (first === undefined) {
    return "새 대화";
  }
  const text = first.text.trim();
  if (text.length <= 40) {
    return text;
  }
  return `${text.slice(0, 40)}…`;
}

export function readConversations(): GptConversation[] {
  if (typeof window === "undefined") {
    return [];
  }
  const raw = window.localStorage.getItem(KEY);
  if (raw === null || raw === "") {
    return [];
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(isConversation);
  } catch {
    return [];
  }
}

export function writeConversations(items: GptConversation[]): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(KEY, JSON.stringify(items));
}

function isConversation(value: unknown): value is GptConversation {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const item = value as Record<string, unknown>;
  return (
    typeof item.id === "string" &&
    item.id.length > 0 &&
    typeof item.title === "string" &&
    typeof item.updatedAt === "number" &&
    Array.isArray(item.lines)
  );
}
