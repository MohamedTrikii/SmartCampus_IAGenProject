"use client";

import Link from "next/link";
import { FormEvent, KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import MessageFeedback from "@/components/MessageFeedback";
import VoiceInput from "@/components/VoiceInput";
import { ApiError, ChatMessage, InputMode, listConversations, listMessages, sendMessage } from "@/lib/api";
import { CANCEL_WORD, CONFIRM_WORD, actionState, keepSources, sourceHref, sourceLabel } from "@/lib/answer";
import { chatHistory } from "@/lib/chatHistory";
import { ChatErrorInfo, MESSAGE_MAX_LENGTH, describeChatError } from "@/lib/chatErrors";
import { PendingResume, accountLinks, demarcheLabel, pendingResume } from "@/lib/resume";
import { canJudge, withFeedback } from "@/lib/feedback";
import { useCurrentUser } from "@/lib/useCurrentUser";
import { addTranscript } from "@/lib/voice";

const SUGGESTIONS = [
  "Quelle est la différence entre la Prépa et la Licence ?", // français
  "نحب نقرا informatique، شنوة تنصحني؟", // tunisien (lettres arabes)
  "chnowa el far9 bin prepa w licence ?", // Arabizi
];

const LANG_LABELS: Record<string, string> = { fr: "français", ar: "arabe", tn: "tunisien", arabizi: "Arabizi" };

const WELCOME: ChatMessage = {
  role: "assistant",
  content:
    "Ahla ! Je suis SmartCampus AI. Posez-moi vos questions sur les formations de l'IIT, de l'ISB et des écoles partenaires, en français, en tunisien ou en Arabizi.",
};

type HistoryItem = { id: string; title: string; updatedAt: string };

const withoutWelcome = (messages: ChatMessage[]) => messages.filter((m) => m !== WELCOME);

/** Conversations de cet appareil (localStorage) complétées par celles que le serveur connaît pour la session. */
function mergeHistory(local: HistoryItem[], server: HistoryItem[]): HistoryItem[] {
  const byId = new Map(local.map((c) => [c.id, c]));
  for (const c of server) if (!byId.has(c.id)) byId.set(c.id, c);
  return Array.from(byId.values()).sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
}

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME]);
  const [input, setInput] = useState("");
  const [inputMode, setInputMode] = useState<InputMode>("text");
  const [conversationId, setConversationId] = useState<string>();
  // conversation affichée depuis le navigateur mais disparue du serveur (session expirée) : lecture seule
  const [localOnly, setLocalOnly] = useState(false);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  // message non envoyé (LLM indisponible, serveur injoignable…) : gardé à l'écran pour « Réessayer » (SA-83)
  const [failed, setFailed] = useState<(ChatErrorInfo & { text: string; mode: InputMode }) | null>(null);
  // démarche commencée avant la connexion (SA-84) : proposée à la reprise de la conversation
  const [resume, setResume] = useState<PendingResume | null>(null);
  const { user, loading: userLoading } = useCurrentUser();
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  // relance l'affichage quand une action proposée expire (les boutons disparaissent d'eux-mêmes)
  const [, setClock] = useState(0);
  // incrémenté à chaque changement de discussion : une réponse serveur arrivée trop tard est ignorée
  const viewSeq = useRef(0);

  const refreshHistory = useCallback(() => {
    const local = chatHistory.list().map(({ id, title, updatedAt }) => ({ id, title, updatedAt }));
    setHistory(local);
    listConversations()
      .then((server) =>
        setHistory(
          mergeHistory(
            local,
            server.map((c) => ({ id: c.id, title: c.title ?? "Conversation", updatedAt: c.updated_at })),
          ),
        ),
      )
      .catch(() => undefined); // hors ligne : l'historique local suffit
  }, []);

  const openConversation = useCallback((id: string) => {
    const seq = ++viewSeq.current;
    setFailed(null);
    setError(undefined);
    setNotice(undefined);
    setLocalOnly(false);
    const cached = chatHistory.get(id);
    // affichage immédiat depuis le navigateur, puis mise à jour depuis le serveur (source de vérité)
    setMessages([WELCOME, ...(cached?.messages ?? [])]);
    setConversationId(id);
    window.history.replaceState(null, "", `/?c=${id}`);
    listMessages(id)
      .then((serverMessages) => {
        if (seq !== viewSeq.current) return;
        const withSources = keepSources(serverMessages, cached?.messages);
        setMessages([WELCOME, ...withSources]);
        chatHistory.save(id, withSources, cached?.title);
      })
      .catch((e: Error) => {
        if (seq !== viewSeq.current) return;
        if (!cached) {
          setConversationId(undefined);
          setError(e.message);
        } else if (e instanceof ApiError && e.status === 0) {
          setNotice("Serveur injoignable : discussion affichée depuis cet appareil.");
        } else {
          setLocalOnly(true);
          setConversationId(undefined);
          setNotice(
            "Cette discussion est gardée sur cet appareil mais n'est plus disponible sur le serveur : " +
              "votre prochain message ouvrira une nouvelle conversation.",
          );
        }
      });
  }, []);

  // au chargement : /?c=<id> (lien depuis « Mon espace »), sinon la dernière discussion de cet appareil
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("c") ?? chatHistory.lastId();
    if (id) openConversation(id);
    refreshHistory();
  }, [openConversation, refreshHistory]);

  useEffect(() => {
    const last = messages[messages.length - 1];
    if (!last?.pendingAction) return;
    const delay = Date.parse(last.pendingAction.expiresAt) - Date.now();
    if (!(delay > 0)) return;
    const timer = window.setTimeout(() => setClock((c) => c + 1), Math.min(delay + 500, 2_147_000_000));
    return () => window.clearTimeout(timer);
  }, [messages]);

  useEffect(() => {
    // retour de la connexion ou de l'inscription sur /?c=<id> : la démarche commencée est proposée (SA-84)
    if (userLoading) return;
    setResume(user && conversationId ? pendingResume.peek(conversationId) : null);
  }, [user, userLoading, conversationId]);

  useEffect(() => {
    // accolades obligatoires : scrollIntoView renvoie une Promise dans les Chrome récents,
    // et un useEffect ne doit rien renvoyer d'autre qu'une fonction de nettoyage
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, failed]);

  // texte écrit avant la fin du chargement (connexion lente) : sans cela, « Envoyer » reste grisé
  useEffect(() => {
    const typed = inputRef.current?.value;
    if (typed) setInput((current) => current || typed);
  }, []);

  // le champ grandit avec le texte : une transcription se relit en entier (hauteur maximale dans globals.css)
  useEffect(() => {
    const field = inputRef.current;
    if (!field) return;
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  }, [input]);

  function newConversation() {
    viewSeq.current++;
    chatHistory.forgetLast();
    setMessages([WELCOME]);
    setConversationId(undefined);
    setLocalOnly(false);
    setFailed(null);
    setError(undefined);
    setNotice(undefined);
    window.history.replaceState(null, "", "/");
  }

  async function submit(text: string, mode: InputMode = "text") {
    const message = text.trim();
    if (!message || loading) return;
    setError(undefined);
    setFailed(null);
    setNotice(undefined);
    setResume(null);
    pendingResume.clear();
    setInput("");
    setInputMode("text");
    const base = localOnly ? [WELCOME] : messages; // l'ancienne discussion reste dans l'historique
    setLocalOnly(false);
    viewSeq.current++;
    const withQuestion: ChatMessage[] = [...base, { role: "user", content: message }];
    setMessages(withQuestion);
    setLoading(true);
    try {
      const res = await sendMessage(message, conversationId, mode);
      const updated: ChatMessage[] = [
        ...withQuestion,
        {
          id: res.message_id,
          role: "assistant",
          content: res.reply,
          language: res.language,
          sources: res.sources,
          ...(res.login_required ? { loginRequired: res.login_required } : {}),
          ...(res.pending_action
            ? { pendingAction: { name: res.pending_action.name, expiresAt: res.pending_action.expires_at } }
            : {}),
        },
      ];
      setConversationId(res.conversation_id);
      setMessages(updated);
      chatHistory.save(res.conversation_id, withoutWelcome(updated));
      window.history.replaceState(null, "", `/?c=${res.conversation_id}`);
      refreshHistory();
    } catch (e) {
      // la question reste affichée, marquée « non envoyé », sans être ajoutée à l'historique
      setMessages(base);
      setFailed({ text: message, mode, ...describeChatError(e) });
    } finally {
      setLoading(false);
    }
  }

  function editFailed() {
    if (!failed) return;
    setInput(failed.text);
    setInputMode(failed.mode);
    setFailed(null);
    inputRef.current?.focus();
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit(input, inputMode);
  };

  // Entrée envoie, Maj + Entrée passe à la ligne (isComposing : saisie assistée en cours)
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
    e.preventDefault();
    submit(input, inputMode);
  };

  return (
    <main className="chat">
      <header>
        <h1>SmartCampus AI</h1>
        <p>Orientation IIT · ISB · ISA · 2I2S, sans création de compte. Vos discussions restent sur cet appareil.</p>
      </header>

      <div className="history-bar">
        {history.length > 0 && (
          <details className="history">
            <summary>Mes discussions ({history.length})</summary>
            <ul>
              {history.map((c) => (
                <li key={c.id}>
                  <button
                    className={c.id === conversationId ? "active" : undefined}
                    onClick={() => openConversation(c.id)}
                    dir="auto"
                  >
                    {c.title}
                  </button>
                  <span className="muted">{new Date(c.updatedAt).toLocaleString("fr-FR")}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
        {messages.length > 1 && (
          <button className="link" onClick={newConversation}>
            + Nouvelle conversation
          </button>
        )}
      </div>

      <section className="messages" aria-live="polite">
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}`} dir="auto">
            {m.content}
            {m.role === "assistant" && m.sources && m.sources.length > 0 && (
              <ol className="sources" aria-label="Sources officielles">
                {m.sources.map((s) => {
                  const href = sourceHref(s);
                  return (
                    <li key={s.ref} value={s.ref}>
                      {href ? (
                        <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`${sourceLabel(s)} (nouvel onglet)`}>
                          {sourceLabel(s)}
                        </a>
                      ) : (
                        sourceLabel(s)
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
            {m.role === "assistant" && m.loginRequired && !user && !userLoading && conversationId && (
              <AccountPrompt
                demarche={m.loginRequired}
                conversationId={conversationId}
                question={previousQuestion(messages, i)}
              />
            )}
            {actionState(messages, i) === "actionable" && !loading && !failed && (
              <div className="confirm-actions" dir="ltr">
                <button type="button" className="btn" onClick={() => submit(CONFIRM_WORD)}>
                  Confirmer
                </button>
                <button type="button" className="btn secondary" onClick={() => submit(CANCEL_WORD)}>
                  Annuler
                </button>
                <span className="muted">ou répondez « oui » / « non »</span>
              </div>
            )}
            {actionState(messages, i) === "expired" && (
              <span className="lang">Proposition expirée : redemandez-la si vous la voulez toujours.</span>
            )}
            {m.role === "assistant" && m.language && (
              <span className="lang">langue détectée : {LANG_LABELS[m.language] ?? m.language}</span>
            )}
            {canJudge(m) && !localOnly && (
              <MessageFeedback
                key={m.id}
                messageId={m.id!}
                value={m.feedback}
                onChange={(value) => setMessages((current) => withFeedback(current, m.id!, value))}
              />
            )}
          </div>
        ))}
        {failed && (
          <div className="bubble user failed" dir="auto">
            {failed.text}
            <span className="lang">non envoyé</span>
          </div>
        )}
        {loading && (
          <div className="bubble assistant typing" aria-label="L'assistant écrit">
            <span />
            <span />
            <span />
          </div>
        )}
        <div ref={endRef} />
      </section>

      {messages.length === 1 && (
        <div className="suggestions">
          {SUGGESTIONS.map((s) => (
            <button key={s} onClick={() => submit(s)} dir="auto">
              {s}
            </button>
          ))}
        </div>
      )}

      {resume && (
        <div className="resume" role="status">
          <span>Vous êtes connecté(e) : la discussion continue ici, votre historique est gardé dans votre compte.</span>
          <div className="resume-actions">
            <button type="button" className="btn" onClick={() => submit(resume.message)} disabled={loading} dir="auto">
              Reprendre : « {resume.message} »
            </button>
            <button type="button" className="link" onClick={() => { pendingResume.clear(); setResume(null); }}>
              Plus tard
            </button>
          </div>
        </div>
      )}
      {notice && <p className="muted">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {failed && (
        <div className="send-error" role="alert">
          <span>{failed.message}</span>
          <div className="send-error-actions">
            {failed.retryable && (
              <button type="button" className="btn" onClick={() => submit(failed.text, failed.mode)} disabled={loading}>
                Réessayer
              </button>
            )}
            <button type="button" className="link" onClick={editFailed}>
              Modifier le message
            </button>
          </div>
        </div>
      )}

      <form onSubmit={onSubmit} className="chat-form">
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => {
            setInput(e.target.value);
            if (!e.target.value.trim()) setInputMode("text");
          }}
          onKeyDown={onKeyDown}
          rows={1}
          placeholder="Écrivez votre message…"
          dir="auto"
          aria-label="Message"
          maxLength={MESSAGE_MAX_LENGTH}
          enterKeyHint="send"
          autoComplete="off"
        />
        <VoiceInput
          disabled={loading}
          onError={setError}
          onTranscript={(text) => {
            setInput((current) => addTranscript(current, text, MESSAGE_MAX_LENGTH));
            setInputMode("audio");
            inputRef.current?.focus();
          }}
        />
        <button type="submit" disabled={loading || !input.trim()}>
          Envoyer
        </button>
      </form>
      {inputMode === "audio" && (
        <p className="muted counter" role="status">
          Relisez et corrigez la transcription avant d&apos;envoyer.
        </p>
      )}
      {input.length > MESSAGE_MAX_LENGTH - 500 && (
        <p className="muted counter">
          {input.length} / {MESSAGE_MAX_LENGTH} caractères
        </p>
      )}
    </main>
  );
}

/** Message du candidat auquel répond la bulle `index` (à reprendre après la connexion). */
function previousQuestion(messages: ChatMessage[], index: number): string {
  for (let i = index - 1; i >= 0; i--) if (messages[i].role === "user") return messages[i].content;
  return "";
}

/**
 * Connexion progressive (SA-84) : la démarche demande un compte ; la conversation est gardée et reprend ici
 * après la connexion ou l'inscription (le backend la rattache au compte).
 */
function AccountPrompt({ demarche, conversationId, question }: { demarche: string; conversationId: string; question: string }) {
  const links = accountLinks(conversationId);
  const remember = () => pendingResume.save({ conversationId, message: question, demarche });
  return (
    <div className="account-prompt" dir="ltr">
      <p>
        Pour {demarcheLabel(demarche)}, il faut un compte candidat. Votre discussion est gardée et reprendra ici.
      </p>
      <div className="account-actions">
        <Link href={links.login} className="btn" onClick={remember}>
          Se connecter
        </Link>
        <Link href={links.register} onClick={remember}>
          Créer un compte
        </Link>
      </div>
    </div>
  );
}
