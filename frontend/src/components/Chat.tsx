import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type ChatResponse } from "../api";
import { useLang, useT } from "../i18n";
import { CitationList } from "./CitationList";

interface Turn {
  question: string;
  response?: ChatResponse;
  error?: string;
  feedbackSent?: boolean;
}

const SPEECH_LANG = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" } as const;

// The Web Speech API isn't in TypeScript's DOM types everywhere; this is the part we use.
interface Recognition {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null; onerror: (() => void) | null;
  start(): void; stop(): void;
}
const RecognitionCtor: (new () => Recognition) | undefined =
  (window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition })
    .SpeechRecognition ??
  (window as unknown as { webkitSpeechRecognition?: new () => Recognition }).webkitSpeechRecognition;

/** Voice typing through the browser's speech service. Only offered where the browser has one. */
function useVoiceInput(lang: keyof typeof SPEECH_LANG, onText: (t: string) => void) {
  const [listening, setListening] = useState(false);
  const rec = useRef<Recognition | null>(null);
  useEffect(() => () => rec.current?.stop(), []);
  function toggle() {
    if (!RecognitionCtor) return;
    if (listening) {
      rec.current?.stop();
      return;
    }
    const r = new RecognitionCtor();
    r.lang = SPEECH_LANG[lang];
    r.interimResults = false;
    r.continuous = false;
    r.onresult = (e) => onText(Array.from(e.results).map((res) => res[0].transcript).join(" "));
    r.onend = r.onerror = () => setListening(false);
    rec.current = r;
    setListening(true);
    r.start();
  }
  return { supported: Boolean(RecognitionCtor), listening, toggle };
}

function ListenButton({ text, lang }: { text: string; lang: keyof typeof SPEECH_LANG }) {
  const t = useT();
  const [speaking, setSpeaking] = useState(false);
  if (!("speechSynthesis" in window)) return null;
  function toggle() {
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    // Read the answer without the [S1] markers.
    const u = new SpeechSynthesisUtterance(text.replace(/\[S\d+\]/g, ""));
    u.lang = SPEECH_LANG[lang];
    u.onend = u.onerror = () => setSpeaking(false);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
    setSpeaking(true);
  }
  return <button type="button" className="chip" aria-pressed={speaking} onClick={toggle}>{speaking ? t("stopAudio") : t("listen")}</button>;
}

export function Chat({ jurisdiction }: { jurisdiction: string }) {
  const lang = useLang();
  const t = useT();
  const [input, setInput] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const voice = useVoiceInput(lang, (text) => setInput((prev) => (prev ? `${prev} ${text}` : text)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const question = input.trim();
    if (!question || busy) return;
    setInput("");
    setBusy(true);
    // The last few exchanges, so follow-ups like "what documents?" make sense. They live only in
    // this tab's memory and are sent with each question; the server doesn't keep them.
    const history = turns
      .filter((t) => t.response)
      .slice(-3)
      .flatMap((t) => [
        { role: "user" as const, text: t.question.slice(0, 2000) },
        { role: "assistant" as const, text: t.response!.answer.slice(0, 2000) },
      ]);
    setTurns((prev) => [...prev, { question }]);
    const update = (patch: Partial<Turn>) =>
      setTurns((prev) => prev.map((turn, i) => (i === prev.length - 1 ? { ...turn, ...patch } : turn)));
    try {
      update({ response: await api.chat({ message: question, language: lang, jurisdiction, history }) });
    } catch {
      update({ error: t("error") });
    } finally {
      setBusy(false);
    }
  }

  async function sendFeedback(index: number, rating: "helpful" | "not_helpful") {
    const r = turns[index].response;
    if (!r) return;
    setTurns((prev) => prev.map((turn, i) => (i === index ? { ...turn, feedbackSent: true } : turn)));
    await api
      .feedback({ rating, intent: r.intent, citation_source_ids: r.citations.map((c) => c.source_id) })
      .catch(() => undefined);
  }

  return (
    <div className="chat">
      {turns.length === 0 && <p className="chat-empty">{t("askEmpty")}</p>}
      <div className="turns" aria-live="polite">
        {turns.map((turn, i) => (
          <article key={i} className="turn">
            <p className="bubble">{turn.question}</p>
            {turn.error && <p className="error">{turn.error}</p>}
            {!turn.response && !turn.error && <p className="muted">{t("thinking")}</p>}
            {turn.response && (
              <div className="answer">
                {turn.response.generation_mode.startsWith("extractive") && <p className="quoted-tag">{t("quoted")}</p>}
                <p className="answer-text">{turn.response.answer}</p>
                <CitationList citations={turn.response.citations} />
                <p className="disclaimer">{turn.response.disclaimer}</p>
                <div className="feedback">
                  <ListenButton text={turn.response.answer} lang={lang} />
                  {turn.feedbackSent ? (
                    <span className="muted">{t("thanks")}</span>
                  ) : (
                    <>
                      <button type="button" className="chip" onClick={() => sendFeedback(i, "helpful")}>
                        {t("helpful")}
                      </button>
                      <button type="button" className="chip" onClick={() => sendFeedback(i, "not_helpful")}>
                        {t("notHelpful")}
                      </button>
                    </>
                  )}
                </div>
              </div>
            )}
          </article>
        ))}
      </div>
      <form className="ask" onSubmit={submit}>
        <label htmlFor="question" className="sr-only">{t("askTitle")}</label>
        <textarea
          id="question"
          rows={2}
          maxLength={2000}
          value={input}
          placeholder={t("placeholder")}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }}
        />
        <div className="ask-buttons">
          {voice.supported && (
            <button type="button" className={voice.listening ? "mic on" : "mic"} aria-pressed={voice.listening}
              aria-label={voice.listening ? t("stopSpeaking") : t("speak")} title={voice.listening ? t("stopSpeaking") : t("speak")}
              onClick={voice.toggle}>
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2Z"/></svg>
            </button>
          )}
          <button type="submit" className="primary" disabled={busy || !input.trim()}>{t("send")}</button>
        </div>
      </form>
      {voice.listening && <p className="voice-note" role="status">{t("voiceNote")}</p>}
    </div>
  );
}
