import { API, type DialogConversationsDocument, type DialogConversationItem } from "@shared/types";

import { apiRequest } from "./api";
import type { GptConversation } from "./gptHistory";

export const DIALOG_CONVERSATIONS_PATH = API.dialogConversations;

export function toWireDocument(items: GptConversation[]): DialogConversationsDocument {
  return {
    conversations: items.map((item) => ({
      id: item.id,
      title: item.title,
      updated_at: item.updatedAt,
      lines: item.lines.map((line) => ({ id: line.id, role: line.role, text: line.text })),
    })),
  };
}

export function fromWireDocument(document: DialogConversationsDocument): GptConversation[] {
  return document.conversations.map((item) => ({
    id: item.id,
    title: item.title,
    updatedAt: item.updated_at,
    lines: item.lines.map((line) => ({ id: line.id, role: line.role, text: line.text })),
  }));
}

export const httpDialogConversations = {
  async list(operatorToken: string): Promise<GptConversation[]> {
    const raw = await apiRequest<DialogConversationsDocument>(DIALOG_CONVERSATIONS_PATH, {
      token: operatorToken,
    });
    return fromWireDocument(raw);
  },
  async save(operatorToken: string, items: GptConversation[]): Promise<void> {
    await apiRequest<DialogConversationsDocument>(DIALOG_CONVERSATIONS_PATH, {
      method: "PUT",
      token: operatorToken,
      body: toWireDocument(items),
    });
  },
};

export function isConversationItem(value: unknown): value is DialogConversationItem {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const item = value as Record<string, unknown>;
  return typeof item.id === "string" && typeof item.updated_at === "number";
}
