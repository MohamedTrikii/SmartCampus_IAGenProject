"use client";

// Message vocal : enregistre, fait transcrire par le backend, puis remet le texte dans le champ de saisie.
// Rien n'est envoyé à l'assistant sans que le candidat ait relu. Le bouton n'apparaît que si la voix est activée
// sur le serveur et si le navigateur sait enregistrer (HTTPS ou localhost obligatoire).
import { useEffect, useRef, useState } from "react";
import { transcribeAudio, voiceStatus } from "@/lib/api";
import { describeMicError, describeVoiceError, formatSeconds } from "@/lib/voice";

type Props = { disabled?: boolean; onTranscript: (text: string) => void; onError: (message?: string) => void };
type State = "hidden" | "idle" | "asking" | "recording" | "transcribing";

export default function VoiceInput({ disabled, onTranscript, onError }: Props) {
  const [state, setState] = useState<State>("hidden");
  const [seconds, setSeconds] = useState(0);
  const maxSeconds = useRef(60);
  const recorder = useRef<MediaRecorder | null>(null);
  const keep = useRef(false); // faux : enregistrement annulé, ou page quittée → le son est jeté
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    if (typeof navigator.mediaDevices?.getUserMedia === "function" && typeof window.MediaRecorder === "function") {
      voiceStatus()
        .then((voice) => {
          if (!mounted.current || !voice.enabled) return;
          maxSeconds.current = voice.max_seconds;
          setState("idle");
        })
        .catch(() => undefined); // serveur injoignable : le chat écrit reste possible
    }
    return () => {
      mounted.current = false;
      stop(false);
    };
  }, []);

  useEffect(() => {
    if (state !== "recording") return;
    const timer = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(timer);
  }, [state]);

  useEffect(() => {
    if (state === "recording" && seconds >= maxSeconds.current) stop(true);
  }, [state, seconds]);

  function stop(send: boolean) {
    keep.current = send;
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  async function start() {
    onError(undefined);
    setState("asking");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) return stream.getTracks().forEach((t) => t.stop());
      const microphone = stream;
      const rec = new MediaRecorder(microphone);
      const chunks: Blob[] = [];
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = () => {
        microphone.getTracks().forEach((t) => t.stop()); // éteint le voyant du micro
        recorder.current = null;
        if (keep.current) transcribe(new Blob(chunks, { type: rec.mimeType }));
        else if (mounted.current) setState("idle");
      };
      rec.start();
      recorder.current = rec;
      setSeconds(0);
      setState("recording");
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());
      if (!mounted.current) return;
      setState("idle");
      onError(describeMicError(e));
    }
  }

  async function transcribe(audio: Blob) {
    setState("transcribing");
    try {
      const { text } = await transcribeAudio(audio);
      if (mounted.current) onTranscript(text);
    } catch (e) {
      if (mounted.current) onError(describeVoiceError(e));
    } finally {
      if (mounted.current) setState("idle");
    }
  }

  if (state === "hidden") return null;
  if (state === "recording")
    return (
      <div className="voice-recording">
        <span className="voice-time" role="timer" aria-label="Durée de l'enregistrement">
          {formatSeconds(seconds)}
        </span>
        <button type="button" className="voice-stop" onClick={() => stop(true)}>
          Terminer
        </button>
        <button type="button" className="voice-cancel" onClick={() => stop(false)} aria-label="Annuler l'enregistrement">
          ✕
        </button>
      </div>
    );
  return (
    <button
      type="button"
      className="voice"
      onClick={start}
      disabled={disabled || state !== "idle"}
      aria-label={state === "transcribing" ? "Transcription en cours" : "Dicter un message"}
      title="Dicter un message"
    >
      {state === "transcribing" ? (
        "…"
      ) : (
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </svg>
      )}
    </button>
  );
}
