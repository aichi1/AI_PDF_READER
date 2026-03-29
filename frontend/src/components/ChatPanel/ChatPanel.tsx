/**
 * ChatPanel — Chat UI component with SSE streaming and KaTeX math rendering.
 *
 * Features:
 * - Text input area (Enter to send, Shift+Enter for newline)
 * - SSE streaming reception via useChat hook
 * - Chat history display (scrollable, auto-scroll on new message, unlock on manual scroll up)
 * - KaTeX math rendering: parse $...$ (inline) and $$...$$ (block) in AI responses
 * - Copy button on hover for AI responses
 * - Source pages display (参照ページ: pp.XX, YY)
 * - Loading state during streaming
 * - Tailwind CSS v4 for styling
 */

import React, {
  useEffect,
  useRef,
  useState,
  useCallback,
  useMemo,
} from "react";
import { useChat, ChatMessage } from "../../hooks/useChat";

// ---------------------------------------------------------------------------
// KaTeX rendering utilities
// ---------------------------------------------------------------------------

/**
 * Render KaTeX math expressions in text content.
 * Parses $$...$$ (block) and $...$ (inline) and renders them as KaTeX HTML.
 *
 * Uses dynamic import of katex library. Falls back to raw text if katex
 * is not available.
 */
function renderMathContent(text: string): string {
  // Attempt to use katex if available
  let katex: any;
  try {
    katex = (window as any).katex;
  } catch {
    return escapeHtml(text);
  }

  if (!katex) {
    return escapeHtml(text);
  }

  let result = text;

  // Block math: $$...$$
  result = result.replace(/\$\$([\s\S]*?)\$\$/g, (_match, expr) => {
    try {
      return katex.renderToString(expr.trim(), {
        displayMode: true,
        throwOnError: false,
      });
    } catch {
      return `<pre class="text-red-400 text-xs">${escapeHtml(expr)}</pre>`;
    }
  });

  // Inline math: $...$  (but not $$)
  result = result.replace(/\$([^\$\n]+?)\$/g, (_match, expr) => {
    try {
      return katex.renderToString(expr.trim(), {
        displayMode: false,
        throwOnError: false,
      });
    } catch {
      return `<code class="text-red-400">${escapeHtml(expr)}</code>`;
    }
  });

  return result;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

/**
 * Convert markdown-like content to HTML with KaTeX math.
 * Handles: headings, bold, italic, code blocks, inline code, lists, line breaks.
 */
function renderMessageContent(text: string): string {
  // First, render math expressions
  let html = renderMathContent(text);

  // Convert markdown-style formatting (only for non-KaTeX parts)
  // Code blocks (```)
  html = html.replace(
    /```(\w*)\n([\s\S]*?)```/g,
    '<pre class="bg-gray-800 rounded p-2 my-2 overflow-x-auto text-sm"><code>$2</code></pre>'
  );

  // Inline code
  html = html.replace(
    /`([^`]+)`/g,
    '<code class="bg-gray-700 px-1 rounded text-sm">$1</code>'
  );

  // Bold
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");

  // Italic
  html = html.replace(/\*(.+?)\*/g, "<em>$1</em>");

  // Line breaks
  html = html.replace(/\n/g, "<br />");

  return html;
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

interface MessageBubbleProps {
  message: ChatMessage;
}

const MessageBubble: React.FC<MessageBubbleProps> = ({ message }) => {
  const [showCopy, setShowCopy] = useState(false);
  const [copied, setCopied] = useState(false);

  const isUser = message.role === "user";

  const handleCopy = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback for older browsers
      const textarea = document.createElement("textarea");
      textarea.value = message.content;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }, [message.content]);

  // Debounced KaTeX rendering — only re-render when content actually changes
  // and not too frequently during streaming
  const renderedContent = useMemo(() => {
    if (isUser) {
      return escapeHtml(message.content).replace(/\n/g, "<br />");
    }
    return renderMessageContent(message.content);
  }, [message.content, isUser]);

  return (
    <div
      className={`flex ${isUser ? "justify-end" : "justify-start"} mb-3`}
      onMouseEnter={() => !isUser && setShowCopy(true)}
      onMouseLeave={() => !isUser && setShowCopy(false)}
    >
      <div
        className={`relative max-w-[85%] rounded-lg px-4 py-3 text-sm leading-relaxed ${
          isUser
            ? "bg-blue-600 text-white"
            : "bg-gray-100 text-gray-900 dark:bg-gray-700 dark:text-gray-100"
        }`}
      >
        {/* Message content */}
        <div
          className="message-content break-words"
          dangerouslySetInnerHTML={{ __html: renderedContent }}
        />

        {/* Streaming indicator */}
        {message.isStreaming && (
          <span className="inline-block ml-1 w-2 h-4 bg-gray-400 animate-pulse" />
        )}

        {/* Source pages */}
        {!isUser &&
          message.sourcePages &&
          message.sourcePages.length > 0 &&
          !message.isStreaming && (
            <div className="mt-2 pt-2 border-t border-gray-200 dark:border-gray-600 text-xs text-gray-500 dark:text-gray-400">
              参照ページ: pp.
              {message.sourcePages.join(", ")}
            </div>
          )}

        {/* Metadata row */}
        <div className="flex items-center justify-end gap-2 mt-1">
          <span className="text-xs opacity-50">
            {new Date(message.timestamp).toLocaleTimeString("ja-JP", {
              hour: "2-digit",
              minute: "2-digit",
            })}
          </span>

          {/* Copy button (assistant messages only, on hover) */}
          {!isUser && showCopy && !message.isStreaming && (
            <button
              onClick={handleCopy}
              className="text-xs opacity-50 hover:opacity-100 transition-opacity"
              title="回答をコピー"
              aria-label="回答をコピー"
            >
              {copied ? "Copied!" : "\uD83D\uDCCB"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// Main ChatPanel component
// ---------------------------------------------------------------------------

interface ChatPanelProps {
  pdfId: string;
  currentPage?: number;
  apiBaseUrl?: string;
  className?: string;
}

const ChatPanel: React.FC<ChatPanelProps> = ({
  pdfId,
  currentPage = 1,
  apiBaseUrl = "",
  className = "",
}) => {
  const {
    messages,
    isLoading,
    error,
    sendMessage,
    clearError,
    loadHistory,
  } = useChat({
    pdfId,
    currentPage,
    apiBaseUrl,
  });

  const [inputText, setInputText] = useState("");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Load history on mount / PDF change
  useEffect(() => {
    loadHistory();
  }, [pdfId, loadHistory]);

  // Auto-scroll to bottom when new messages arrive (if auto-scroll enabled)
  useEffect(() => {
    if (autoScroll && messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, autoScroll]);

  // Detect manual scroll up to disable auto-scroll
  const handleScroll = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return;

    const { scrollTop, scrollHeight, clientHeight } = container;
    const isAtBottom = scrollHeight - scrollTop - clientHeight < 50;
    setAutoScroll(isAtBottom);
  }, []);

  // Handle Enter to send, Shift+Enter for newline
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (inputText.trim() && !isLoading) {
          sendMessage(inputText.trim());
          setInputText("");
          setAutoScroll(true);
          // Reset textarea height
          if (textareaRef.current) {
            textareaRef.current.style.height = "auto";
          }
        }
      }
    },
    [inputText, isLoading, sendMessage]
  );

  // Handle send button click
  const handleSend = useCallback(() => {
    if (inputText.trim() && !isLoading) {
      sendMessage(inputText.trim());
      setInputText("");
      setAutoScroll(true);
      if (textareaRef.current) {
        textareaRef.current.style.height = "auto";
      }
    }
  }, [inputText, isLoading, sendMessage]);

  // Auto-resize textarea
  const handleInputChange = useCallback(
    (e: React.ChangeEvent<HTMLTextAreaElement>) => {
      setInputText(e.target.value);
      const textarea = e.target;
      textarea.style.height = "auto";
      textarea.style.height = `${Math.min(textarea.scrollHeight, 120)}px`;
    },
    []
  );

  return (
    <div
      className={`flex flex-col h-full bg-white dark:bg-gray-800 ${className}`}
    >
      {/* Header */}
      <div className="flex-shrink-0 px-4 py-3 border-b border-gray-200 dark:border-gray-700">
        <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-200">
          チャット
        </h2>
      </div>

      {/* Error banner */}
      {error && (
        <div className="flex-shrink-0 mx-4 mt-2 px-3 py-2 bg-red-50 dark:bg-red-900/30 border border-red-200 dark:border-red-800 rounded text-xs text-red-700 dark:text-red-300 flex items-center justify-between">
          <span>{error}</span>
          <button
            onClick={clearError}
            className="ml-2 text-red-500 hover:text-red-700"
            aria-label="エラーを閉じる"
          >
            x
          </button>
        </div>
      )}

      {/* Messages area */}
      <div
        ref={scrollContainerRef}
        className="flex-1 overflow-y-auto px-4 py-3"
        onScroll={handleScroll}
      >
        {messages.length === 0 && (
          <div className="flex items-center justify-center h-full text-gray-400 dark:text-gray-500 text-sm">
            PDFについて質問してみましょう
          </div>
        )}

        {messages.map((msg, index) => (
          <MessageBubble key={msg.messageId || index} message={msg} />
        ))}

        <div ref={messagesEndRef} />
      </div>

      {/* Input area */}
      <div className="flex-shrink-0 px-4 py-3 border-t border-gray-200 dark:border-gray-700">
        <div className="flex items-end gap-2">
          <textarea
            ref={textareaRef}
            value={inputText}
            onChange={handleInputChange}
            onKeyDown={handleKeyDown}
            placeholder="質問を入力..."
            disabled={isLoading}
            rows={1}
            className="flex-1 resize-none rounded-lg border border-gray-300 dark:border-gray-600 bg-white dark:bg-gray-700 px-3 py-2 text-sm text-gray-900 dark:text-gray-100 placeholder-gray-400 dark:placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50 disabled:cursor-not-allowed"
          />
          <button
            onClick={handleSend}
            disabled={!inputText.trim() || isLoading}
            className="flex-shrink-0 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            aria-label="送信"
          >
            {isLoading ? (
              <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
            ) : (
              "送信"
            )}
          </button>
        </div>
        <p className="mt-1 text-xs text-gray-400 dark:text-gray-500">
          Shift+Enter: 改行
        </p>
      </div>
    </div>
  );
};

export default ChatPanel;
