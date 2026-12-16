import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({
  createChatBackend: vi.fn(() => Promise.resolve({})),
  getChatMessages: vi.fn(() => Promise.resolve([
    { id: "q", role: "user", content: "Question", timestamp: "2026-12-16T10:00:00Z", sources: [] },
    { id: "a", role: "assistant", content: "Answer [1]", timestamp: "2026-12-16T10:00:05Z",
      sources: [{ text: "Déclaration", source: "Orli.pdf", page: 530, section: "", score: 0.99 }] },
  ])),
}));

import { useStore } from "@/lib/store";

describe("new chat", () => {
  beforeEach(() => useStore.setState({ chats: [], activeChatId: null }));

  it("reuses an empty chat instead of adding another", () => {
    const first = useStore.getState().createChat();
    const again = useStore.getState().createChat();
    expect(again).toBe(first);
    expect(useStore.getState().chats).toHaveLength(1);
  });

  it("adds a chat once the current one has messages", () => {
    const first = useStore.getState().createChat();
    useStore.getState().addMessage(first, { role: "user", content: "Hello" } as never);
    const second = useStore.getState().createChat();
    expect(second).not.toBe(first);
    expect(useStore.getState().activeChatId).toBe(second);
  });

  it("does not treat a loaded chat with stored messages as empty", () => {
    useStore.setState({
      chats: [{ id: "old", title: "Old question", messages: [], createdAt: 0, messageCount: 4 }],
      activeChatId: "old",
    });
    expect(useStore.getState().createChat()).not.toBe("old");
  });
});

describe("reopened chat", () => {
  it("shows the sources saved with each answer", async () => {
    useStore.setState({ chats: [{ id: "c", title: "Question", messages: [], createdAt: 0, messageCount: 2 }] });
    await useStore.getState().syncChatMessages("c");
    const [question, answer] = useStore.getState().chats[0].messages;
    expect(question.chunks).toBeUndefined();
    expect(answer.chunks?.[0]).toMatchObject({ source: "Orli.pdf", page: 530 });
  });
});
