import React, { useEffect, useRef, useState, useCallback, memo } from "react";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

const ChatBubble = memo(({ role, text }) => (
  <div className={`bubble ${role}`}>
    <div className="bubble-text">{text}</div>
  </div>
));
ChatBubble.displayName = "ChatBubble";

const TypingIndicator = () => (
  <div className="bubble assistant typing">
    <div className="bubble-text">
      <span /><span /><span />
    </div>
  </div>
);

export default function App() {
  const [sessionId, setSessionId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [connected, setConnected] = useState(false);
  const chatEndRef = useRef(null);
  const inputRef = useRef(null);
  const initSentRef = useRef(false);

  const scrollToBottom = useCallback(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  const appendAssistant = useCallback((text) => {
    if (!text || !text.trim()) return;
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "assistant" && last.text === text) return prev;
      return [...prev, { role: "assistant", text }];
    });
  }, []);

  // Create session on mount
  useEffect(() => {
    async function createSession() {
      for (let attempt = 0; attempt < 5; attempt++) {
        try {
          const res = await fetch(`${API_BASE}/v1/sessions`, { method: "POST" });
          if (!res.ok) throw new Error(`${res.status}`);
          const data = await res.json();
          setSessionId(data.session_id);
          setConnected(true);
          return;
        } catch {
          if (attempt === 4) {
            setMessages([{
              role: "assistant",
              text: "No se pudo conectar con el servidor. Por favor, recarga la página.",
            }]);
          } else {
            await new Promise((r) => setTimeout(r, 600));
          }
        }
      }
    }
    createSession();
  }, []);

  // SSE stream + initial greeting
  useEffect(() => {
    if (!sessionId) return;
    const es = new EventSource(`${API_BASE}/v1/sessions/${sessionId}/events`);

    es.onopen = async () => {
      if (initSentRef.current) return;
      initSentRef.current = true;
      try {
        const res = await fetch(`${API_BASE}/v1/sessions/${sessionId}/messages`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: "" }),
        });
        const data = await res.json();
        appendAssistant(
          data?.response ||
          "Hola, soy el cotizador de seguros de auto de Mutua. ¿Qué edad tiene el conductor principal?"
        );
      } catch {}
    };

    es.addEventListener("adk_event", (ev) => {
      try {
        const data = JSON.parse(ev.data);
        if (data?.text && data?.author !== "UX_InputInterpreter") {
          appendAssistant(data.text);
        }
      } catch {}
    });

    return () => es.close();
  }, [sessionId, appendAssistant]);

  // Auto-scroll whenever messages or typing state change
  useEffect(() => {
    scrollToBottom();
  }, [messages, isTyping, scrollToBottom]);

  const sendMessage = useCallback(async () => {
    const text = input.trim();
    if (!text || !sessionId || isTyping) return;

    setMessages((prev) => [...prev, { role: "user", text }]);
    setInput("");
    setIsTyping(true);
    inputRef.current?.focus();

    try {
      const res = await fetch(`${API_BASE}/v1/sessions/${sessionId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (data?.response) appendAssistant(data.response);
    } catch {
      appendAssistant("Lo siento, ha habido un error de conexión. Por favor, intenta de nuevo.");
    } finally {
      setIsTyping(false);
    }
  }, [input, sessionId, isTyping, appendAssistant]);

  const handleKeyDown = useCallback(
    (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    },
    [sendMessage]
  );

  return (
    <div className="app">
      <header className="header">
        <div className="logo">
          <div className="logo-mark">M</div>
          <div>
            <div className="logo-title">Cotizador de Auto</div>
            <div className="logo-sub">Mutua · Seguro online</div>
          </div>
        </div>
        <div className={`status-badge ${connected ? "online" : "offline"}`}>
          <span className="status-dot" />
          {connected ? "En línea" : "Conectando…"}
        </div>
      </header>

      <main className="chat-wrap">
        <div className="messages">
          {messages.map((msg, i) => (
            <ChatBubble key={i} role={msg.role} text={msg.text} />
          ))}
          {isTyping && <TypingIndicator />}
          <div ref={chatEndRef} />
        </div>

        <div className="input-bar">
          <input
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Escribe tu respuesta…"
            disabled={!connected || isTyping}
            autoComplete="off"
          />
          <button
            onClick={sendMessage}
            disabled={!input.trim() || !connected || isTyping}
            aria-label="Enviar"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
          </button>
        </div>
      </main>
    </div>
  );
}
