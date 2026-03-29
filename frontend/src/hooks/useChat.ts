/**
 * useChat — Chat state management hook with SSE streaming support.
 *
 * Manages:
 * - Message list state (user + assistant messages)
 * - SSE connection via fetch + ReadableStream (NOT EventSource, since POST)
 * - Streaming state (loading indicator)
 * - Current page context integration
 * - Error state handling
 */

import { useState, useCallback, useRef } from "react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ChatMessage {
  messageId: string;
  sessionId?: string;
  role: "user" | "assistant";
  content: string;
  sourcePages?: number[];
  tokenUsed?: number;
  costUsd?: number;
  model?: string;
  timestamp: string;
  isStreaming?: boolean;
}

interface SSEStartEvent {
  type: "start";
  session_id: string;
  message_id: string;
}

interface SSEDeltaEvent {
  type: "delta";
  text: string;
}

interface SSEEndEvent {
  type: "end";
  source_pages: number[];
  token_used: number;
  cost_usd: number;
  model: string;
}

interface SSEErrorEvent {
  type: "error";
  error: string;
  message: string;
}

type SSEEvent = SSEStartEvent | SSEDeltaEvent | SSEEndEvent | SSEErrorEvent;

interface UseChatOptions {
  pdfId: string;
  currentPage?: number;
  apiBaseUrl?: string;
}

interface UseChatReturn {
  messages: ChatMessage[];
  isLoading: boolean;
  error: string | null;
  sessionId: string | null;
  sendMessage: (message: string) => Promise<void>;
  clearError: () => void;
  loadHistory: () => Promise<void>;
  deleteHistory: () => Promise<void>;
}

// ---------------------------------------------------------------------------
// Hook implementation
// ---------------------------------------------------------------------------

export function useChat({
  pdfId,
  currentPage = 1,
  apiBaseUrl = "",
}: UseChatOptions): UseChatReturn {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);

  // Abort controller for cancelling in-flight streams
  const abortRef = useRef<AbortController | null>(null);

  // -------------------------------------------------------------------------
  // Send a message (SSE streaming via fetch + ReadableStream)
  // -------------------------------------------------------------------------

  const sendMessage = useCallback(
    async (message: string) => {
      if (!message.trim() || isLoading) return;

      setError(null);
      setIsLoading(true);

      // Add user message immediately
      const userMsg: ChatMessage = {
        messageId: `local_${Date.now()}`,
        role: "user",
        content: message,
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg]);

      // Create placeholder for assistant streaming response
      const assistantMsg: ChatMessage = {
        messageId: "",
        role: "assistant",
        content: "",
        timestamp: new Date().toISOString(),
        isStreaming: true,
      };
      setMessages((prev) => [...prev, assistantMsg]);

      // Abort any existing stream
      if (abortRef.current) {
        abortRef.current.abort();
      }
      abortRef.current = new AbortController();

      try {
        const response = await fetch(`${apiBaseUrl}/api/chat`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
          },
          body: JSON.stringify({
            pdf_id: pdfId,
            message,
            session_id: sessionId,
            stream: true,
          }),
          signal: abortRef.current.signal,
        });

        if (!response.ok) {
          const errBody = await response.json().catch(() => null);
          const errMsg =
            errBody?.detail?.message ||
            errBody?.message ||
            `HTTP ${response.status}`;
          throw new Error(errMsg);
        }

        const reader = response.body!.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let streamedText = "";
        let currentMessageId = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() ?? "";

          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const data = line.slice(6);

            if (data === "[DONE]") {
              // Mark streaming complete
              setMessages((prev) =>
                prev.map((m, i) =>
                  i === prev.length - 1
                    ? { ...m, isStreaming: false }
                    : m
                )
              );
              continue;
            }

            try {
              const event: SSEEvent = JSON.parse(data);

              switch (event.type) {
                case "start":
                  currentMessageId = event.message_id;
                  setSessionId(event.session_id);
                  setMessages((prev) =>
                    prev.map((m, i) =>
                      i === prev.length - 1
                        ? {
                            ...m,
                            messageId: event.message_id,
                            sessionId: event.session_id,
                          }
                        : m
                    )
                  );
                  break;

                case "delta":
                  streamedText += event.text;
                  // Use functional update with captured text to avoid stale closure
                  const capturedText = streamedText;
                  setMessages((prev) =>
                    prev.map((m, i) =>
                      i === prev.length - 1
                        ? { ...m, content: capturedText }
                        : m
                    )
                  );
                  break;

                case "end":
                  setMessages((prev) =>
                    prev.map((m, i) =>
                      i === prev.length - 1
                        ? {
                            ...m,
                            sourcePages: event.source_pages,
                            tokenUsed: event.token_used,
                            costUsd: event.cost_usd,
                            model: event.model,
                            isStreaming: false,
                          }
                        : m
                    )
                  );
                  break;

                case "error":
                  setError(event.message);
                  setMessages((prev) =>
                    prev.map((m, i) =>
                      i === prev.length - 1
                        ? {
                            ...m,
                            content:
                              m.content || "エラーが発生しました",
                            isStreaming: false,
                          }
                        : m
                    )
                  );
                  break;
              }
            } catch {
              // Skip malformed JSON lines
            }
          }
        }
      } catch (err: any) {
        if (err.name === "AbortError") return;
        setError(err.message || "通信エラーが発生しました");
        // Remove the empty assistant message on error
        setMessages((prev) => {
          const last = prev[prev.length - 1];
          if (last?.role === "assistant" && !last.content) {
            return prev.slice(0, -1);
          }
          return prev.map((m, i) =>
            i === prev.length - 1
              ? { ...m, isStreaming: false }
              : m
          );
        });
      } finally {
        setIsLoading(false);
        abortRef.current = null;
      }
    },
    [pdfId, sessionId, isLoading, apiBaseUrl]
  );

  // -------------------------------------------------------------------------
  // Load chat history
  // -------------------------------------------------------------------------

  const loadHistory = useCallback(async () => {
    try {
      const response = await fetch(
        `${apiBaseUrl}/api/chat/history/${pdfId}?limit=100&offset=0`
      );

      if (!response.ok) {
        if (response.status === 404) {
          setMessages([]);
          return;
        }
        throw new Error(`Failed to load history: ${response.status}`);
      }

      const data = await response.json();
      const loaded: ChatMessage[] = data.messages.map(
        (m: any): ChatMessage => ({
          messageId: m.message_id,
          sessionId: m.session_id,
          role: m.role,
          content: m.content,
          sourcePages: m.source_pages,
          tokenUsed: m.token_used,
          costUsd: m.cost_usd,
          timestamp: m.timestamp,
        })
      );

      setMessages(loaded);

      // Restore session ID from last message
      if (loaded.length > 0) {
        const lastWithSession = [...loaded]
          .reverse()
          .find((m) => m.sessionId);
        if (lastWithSession?.sessionId) {
          setSessionId(lastWithSession.sessionId);
        }
      }
    } catch (err: any) {
      setError(err.message || "履歴の読み込みに失敗しました");
    }
  }, [pdfId, apiBaseUrl]);

  // -------------------------------------------------------------------------
  // Delete chat history
  // -------------------------------------------------------------------------

  const deleteHistory = useCallback(async () => {
    try {
      const response = await fetch(
        `${apiBaseUrl}/api/chat/history/${pdfId}`,
        { method: "DELETE" }
      );

      if (response.ok || response.status === 404) {
        setMessages([]);
        setSessionId(null);
      } else {
        throw new Error(`Failed to delete history: ${response.status}`);
      }
    } catch (err: any) {
      setError(err.message || "履歴の削除に失敗しました");
    }
  }, [pdfId, apiBaseUrl]);

  // -------------------------------------------------------------------------
  // Clear error
  // -------------------------------------------------------------------------

  const clearError = useCallback(() => setError(null), []);

  return {
    messages,
    isLoading,
    error,
    sessionId,
    sendMessage,
    clearError,
    loadHistory,
    deleteHistory,
  };
}
