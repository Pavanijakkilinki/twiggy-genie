import React, { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Globe,
  History,
  MessageSquare,
  Mic,
  MicOff,
  Pause,
  Play,
  Plus,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  Wrench,
  X,
} from "lucide-react";
import { ChatMessageContent } from "../components/ChatMessageContent";
import { useAuth } from "../context/AuthContext";
import { ApiError, api } from "../services/api";
import type {
  ChatMessage,
  ChatStatusResponse,
  ConversationSummary,
  LanguageCode,
  LanguagePreference,
} from "../types/api";
import {
  LANGUAGE_OPTIONS,
  createMediaRecorderController,
  detectTextLanguageClient,
  formatRecordingDuration,
  isMediaRecorderSupported,
  isSpeechSynthesisSupported,
  loadVoicePrefs,
  pickVoiceForLanguage,
  saveVoicePrefs,
  stripMarkdownForSpeech,
  toBcp47,
  type MediaRecorderController,
  type VoicePreferences,
  type VoiceRecorderState,
} from "../utils/voice";

const SUGGESTED_PROMPTS_BY_LANG: Record<LanguagePreference, string[]> = {
  auto: [
    "Find top-rated open restaurants under ₹400",
    "నాకు 300 రూపాయల లోపు వెజిటేరియన్ రెస్టారెంట్లు చూపించు",
    "मुझे 300 रुपये के अंदर शाकाहारी रेस्टोरेंट दिखाओ",
    "Show my cart and total",
  ],
  en: [
    "Find top-rated open restaurants in my city under ₹400",
    "Show me safe menu items from R001",
    "Show my cart and total",
    "Preview my order with ETA",
  ],
  te: [
    "నాకు 300 రూపాయల లోపు వెజిటేరియన్ రెస్టారెంట్లు చూపించు",
    "R001 మెనూ చూపించు",
    "నా కార్ట్ మరియు టోటల్ చూపించు",
    "నా ఆర్డర్ ఎక్కడ ఉంది?",
  ],
  hi: [
    "मुझे 300 रुपये के अंदर शाकाहारी रेस्टोरेंट दिखाओ",
    "R001 का मेनू दिखाओ",
    "मेरा कार्ट और कुल कीमत बताओ",
    "मेरा ऑर्डर कहाँ है?",
  ],
};

function extractRetrySeconds(err: ApiError): number {
  const fromDetails = Number(err.details?.retry_after_seconds);
  if (Number.isFinite(fromDetails) && fromDetails > 0) {
    return Math.ceil(fromDetails);
  }
  const match = err.message.match(/wait\s+(\d+)\s+second/i);
  if (match) {
    const parsed = Number(match[1]);
    if (Number.isFinite(parsed) && parsed > 0) return parsed;
  }
  return 10;
}

function formatMessageTime(iso?: string): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatRelativeDate(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const now = new Date();
  if (dt.toDateString() === now.toDateString()) {
    return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return dt.toLocaleDateString([], { month: "short", day: "numeric" });
}

export function GenieChatPage() {
  const { user, refreshCart, showToast } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [status, setStatus] = useState<ChatStatusResponse | null>(null);

  // Persistent conversation history loaded from SQLite backend
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [loadingMessages, setLoadingMessages] = useState(false);

  // Mobile history drawer & delete confirmation modal
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ConversationSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  // Chat composer & rate-limit state
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const [openTraceIdx, setOpenTraceIdx] = useState<number | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  // Voice & Multilingual preferences
  const [voicePrefs, setVoicePrefs] = useState<VoicePreferences>(loadVoicePrefs);
  const [showVoiceSettings, setShowVoiceSettings] = useState(false);
  const [lastDetectedLang, setLastDetectedLang] = useState<LanguageCode>("en");

  // Voice input (Groq Whisper STT via MediaRecorder)
  const [recorderState, setRecorderState] = useState<VoiceRecorderState>("idle");
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [maxRecordSeconds, setMaxRecordSeconds] = useState(120);
  const recorderRef = useRef<MediaRecorderController | null>(null);
  const transcribeAbortRef = useRef<AbortController | null>(null);
  const voiceLangRef = useRef<LanguagePreference>(voicePrefs.language);
  voiceLangRef.current = voicePrefs.language;
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [sttSupported] = useState(() => isMediaRecorderSupported());
  const [ttsSupported] = useState(() => isSpeechSynthesisSupported());
  const isRecording = recorderState === "recording";
  const isTranscribing = recorderState === "processing" || recorderState === "transcribing";
  const isMicActive = recorderState === "requesting_permission" || isRecording;

  // Voice output (TTS) playback state
  const [speakingKey, setSpeakingKey] = useState<string | null>(null);
  const [isPaused, setIsPaused] = useState(false);

  const isRateLimited = cooldownSeconds > 0;
  const voiceEnabled = voicePrefs.mode === "text_voice";

  const updateVoicePrefs = useCallback((patch: Partial<VoicePreferences>) => {
    setVoicePrefs((prev) => {
      const next = { ...prev, ...patch };
      saveVoicePrefs(next);
      return next;
    });
  }, []);

  // Auto-resize composer textarea cleanly as streaming speech or typing grows
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 112)}px`;
  }, [input]);

  // Stop speech synthesis, abort pending upload, & release mic tracks cleanly on unmount
  useEffect(() => {
    return () => {
      transcribeAbortRef.current?.abort();
      transcribeAbortRef.current = null;
      recorderRef.current?.destroy();
      recorderRef.current = null;
      if (isSpeechSynthesisSupported()) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  // Load safe server limits for Groq Whisper voice input
  useEffect(() => {
    api
      .getVoiceStatus()
      .then((vs) => {
        if (vs.max_duration_seconds > 0) {
          setMaxRecordSeconds(vs.max_duration_seconds);
        }
      })
      .catch(() => {});
  }, []);

  // Stop TTS immediately if muted or switched to Text Only
  useEffect(() => {
    if ((voicePrefs.muted || !voiceEnabled) && isSpeechSynthesisSupported()) {
      window.speechSynthesis.cancel();
      setSpeakingKey(null);
      setIsPaused(false);
    }
  }, [voicePrefs.muted, voiceEnabled]);

  const stopSpeaking = useCallback(() => {
    if (!isSpeechSynthesisSupported()) return;
    window.speechSynthesis.cancel();
    setSpeakingKey(null);
    setIsPaused(false);
  }, []);

  const speakMessage = useCallback(
    (msgKey: string, rawContent: string, langHint?: LanguageCode) => {
      if (!isSpeechSynthesisSupported()) {
        showToast("Text-to-speech is not supported in this browser.", "info");
        return;
      }
      if (!voiceEnabled) {
        showToast("Switch Conversation Mode to Text + Voice to listen.", "info");
        return;
      }
      const spokenText = stripMarkdownForSpeech(rawContent);
      if (!spokenText) return;

      window.speechSynthesis.cancel();
      const targetLang =
        langHint ||
        (voicePrefs.language !== "auto"
          ? voicePrefs.language
          : detectTextLanguageClient(spokenText, lastDetectedLang));

      const utterance = new SpeechSynthesisUtterance(spokenText);
      utterance.lang = toBcp47(targetLang);
      const matchedVoice = pickVoiceForLanguage(targetLang);
      if (matchedVoice) {
        utterance.voice = matchedVoice;
      }
      utterance.rate = 0.98;
      utterance.pitch = 1.0;

      utterance.onstart = () => {
        setSpeakingKey(msgKey);
        setIsPaused(false);
      };
      utterance.onend = () => {
        setSpeakingKey(null);
        setIsPaused(false);
      };
      utterance.onerror = () => {
        setSpeakingKey(null);
        setIsPaused(false);
      };

      window.speechSynthesis.speak(utterance);
    },
    [voiceEnabled, voicePrefs.language, lastDetectedLang, showToast]
  );

  const togglePauseResume = useCallback(() => {
    if (!isSpeechSynthesisSupported() || !speakingKey) return;
    if (window.speechSynthesis.paused) {
      window.speechSynthesis.resume();
      setIsPaused(false);
    } else {
      window.speechSynthesis.pause();
      setIsPaused(true);
    }
  }, [speakingKey]);

  const ensureRecorder = useCallback((): MediaRecorderController => {
    if (!recorderRef.current) {
      recorderRef.current = createMediaRecorderController({
        maxDurationSeconds: maxRecordSeconds,
        onBeforeStart: stopSpeaking,
        onStateChange: (snapshot) => {
          setRecorderState(snapshot.state);
          setRecordSeconds(snapshot.durationSeconds);
          if (snapshot.state === "error" && snapshot.error) {
            setVoiceNotice(snapshot.error);
          }
        },
        onAudioReady: async (audio) => {
          const ctrl = recorderRef.current;
          if (!ctrl) return;
          setVoiceNotice(null);
          ctrl.setStatus("transcribing");

          const abortCtrl = new AbortController();
          transcribeAbortRef.current = abortCtrl;
          const timeoutId = window.setTimeout(() => abortCtrl.abort(), 40_000);

          try {
            const resp = await api.transcribeAudio(
              audio.blob,
              voiceLangRef.current,
              audio.durationSeconds,
              audio.extension,
              abortCtrl.signal
            );
            const transcribed = resp.text.trim();
            if (!transcribed) {
              setVoiceNotice("No clear speech was detected. Please try again.");
              ctrl.setStatus("error", "No clear speech detected.");
              return;
            }
            if (resp.detected_language) {
              setLastDetectedLang(resp.detected_language);
            }
            // Append cleanly to existing draft without ever auto-sending!
            setInput((prev) => {
              const base = prev.trim();
              return base ? `${base} ${transcribed}` : transcribed;
            });
            ctrl.setStatus("completed");
            window.setTimeout(() => textareaRef.current?.focus(), 0);
          } catch (err) {
            if ((err as { name?: string })?.name === "AbortError") {
              ctrl.setStatus(
                "error",
                "Voice transcription timed out or was cancelled. Please try again."
              );
              setVoiceNotice("Voice transcription timed out or was cancelled. Please try again.");
              return;
            }
            const msg =
              err instanceof ApiError
                ? err.message
                : "Could not transcribe audio. Check your connection and try again.";
            setVoiceNotice(msg);
            ctrl.setStatus("error", msg);
          } finally {
            window.clearTimeout(timeoutId);
            if (transcribeAbortRef.current === abortCtrl) {
              transcribeAbortRef.current = null;
            }
          }
        },
      });
    }
    return recorderRef.current;
  }, [maxRecordSeconds, stopSpeaking]);

  const startVoiceInput = useCallback(() => {
    setVoiceNotice(null);
    const ctrl = ensureRecorder();
    void ctrl.start();
  }, [ensureRecorder]);

  const stopVoiceInput = useCallback(() => {
    recorderRef.current?.stop();
  }, []);

  const cancelVoiceInput = useCallback(() => {
    if (transcribeAbortRef.current) {
      transcribeAbortRef.current.abort();
      transcribeAbortRef.current = null;
    }
    recorderRef.current?.cancel();
    setVoiceNotice(null);
  }, []);

  const handleLanguageChange = useCallback(
    async (nextLang: LanguagePreference) => {
      updateVoicePrefs({ language: nextLang });
      if (nextLang !== "auto") {
        setLastDetectedLang(nextLang);
      }
      if (activeConversationId) {
        try {
          await api.updateConversationLanguage(activeConversationId, nextLang);
          setConversations((prev) =>
            prev.map((c) =>
              c.id === activeConversationId ? { ...c, language_preference: nextLang } : c
            )
          );
        } catch {
          // Non-fatal: still sent with next POST /api/chat
        }
      }
    },
    [activeConversationId, updateVoicePrefs]
  );

  const greetingMessage: ChatMessage = {
    role: "assistant",
    content: `Hi ${user?.name?.split(" ")[0] || "there"}! I'm Twiggy Genie, your multilingual AI food-ordering assistant.\n\nSpeak or type in **English**, **తెలుగు**, or **हिन्दी**. I automatically enforce your **${user?.diet || "diet"}** preference${
      user?.allergens?.length ? ` and avoid **${user.allergens.join(", ")}**` : ""
    }. What would you like to order today?`,
    timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
  };

  const loadConversationMessages = useCallback(
    async (convId: string) => {
      setLoadingMessages(true);
      setError(null);
      setOpenTraceIdx(null);
      stopSpeaking();
      try {
        const detail = await api.getConversation(convId);
        setActiveConversationId(detail.id);
        if (detail.language_preference) {
          updateVoicePrefs({ language: detail.language_preference });
          if (detail.language_preference !== "auto") {
            setLastDetectedLang(detail.language_preference);
          }
        }
        const restored = detail.messages.map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
          tool_calls: m.tool_calls || [],
          created_at: m.created_at,
          timestamp: formatMessageTime(m.created_at),
        }));
        setMessages(restored);
        const lastMsg = restored[restored.length - 1];
        if (lastMsg) {
          setLastDetectedLang(detectTextLanguageClient(lastMsg.content, "en"));
        }
        setSearchParams({ c: detail.id }, { replace: true });
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : "Could not load conversation.";
        setError(msg);
        showToast(msg, "error");
        setActiveConversationId(null);
        setMessages([]);
      } finally {
        setLoadingMessages(false);
      }
    },
    [setSearchParams, showToast, stopSpeaking, updateVoicePrefs]
  );

  useEffect(() => {
    api.getChatStatus().then(setStatus).catch(() => {});
  }, []);

  // Load authenticated user's persisted conversations (StrictMode-safe!)
  useEffect(() => {
    if (!user?.id) {
      setConversations([]);
      setActiveConversationId(null);
      setMessages([]);
      setLoadingHistory(false);
      return;
    }

    let cancelled = false;
    async function bootstrapConversations() {
      setLoadingHistory(true);
      setHistoryError(null);
      try {
        const list = await api.listConversations();
        if (cancelled) return;
        setConversations(list);

        const urlConvId = searchParams.get("c");
        const prefillPrompt = searchParams.get("prompt");

        if (prefillPrompt) {
          setInput(prefillPrompt);
          setActiveConversationId(null);
          setMessages([]);
          setSearchParams({}, { replace: true });
        } else if (urlConvId && list.some((c) => c.id === urlConvId)) {
          await loadConversationMessages(urlConvId);
        } else if (list.length > 0) {
          await loadConversationMessages(list[0].id);
        } else {
          setActiveConversationId(null);
          setMessages([]);
        }
      } catch (err) {
        if (!cancelled) {
          const msg = err instanceof ApiError ? err.message : "Failed to load chat history.";
          setHistoryError(msg);
          showToast(msg, "error");
        }
      } finally {
        if (!cancelled) setLoadingHistory(false);
      }
    }

    bootstrapConversations();
    return () => {
      cancelled = true;
    };
  }, [user?.id]);

  // Handle dashboard ?prompt=... navigation
  useEffect(() => {
    const prefill = searchParams.get("prompt");
    if (prefill) {
      setInput(prefill);
      setActiveConversationId(null);
      setMessages([]);
      setSearchParams({}, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  // Live 1-second rate-limit countdown
  useEffect(() => {
    if (cooldownSeconds <= 0) return;
    const timer = window.setInterval(() => {
      setCooldownSeconds((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldownSeconds > 0]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending, cooldownSeconds]);

  const refreshConversationList = useCallback(async () => {
    try {
      setHistoryError(null);
      const list = await api.listConversations();
      setConversations(list);
    } catch (err) {
      setHistoryError(err instanceof ApiError ? err.message : "Failed to refresh chat history.");
    }
  }, []);

  function handleStartNewChat() {
    if (recorderRef.current?.isBusy()) {
      cancelVoiceInput();
    }
    stopSpeaking();
    setActiveConversationId(null);
    setMessages([]);
    setError(null);
    setOpenTraceIdx(null);
    setHistoryDrawerOpen(false);
    setSearchParams({}, { replace: true });
  }

  async function handleSelectConversation(convId: string) {
    if (convId === activeConversationId && messages.length > 0) {
      setHistoryDrawerOpen(false);
      return;
    }
    setHistoryDrawerOpen(false);
    await loadConversationMessages(convId);
  }

  async function confirmDeleteConversation() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const targetId = deleteTarget.id;
      await api.deleteConversation(targetId);
      const remaining = conversations.filter((c) => c.id !== targetId);
      setConversations(remaining);
      setDeleteTarget(null);
      showToast("Conversation deleted.", "info");

      if (activeConversationId === targetId) {
        stopSpeaking();
        if (remaining.length > 0) {
          await loadConversationMessages(remaining[0].id);
        } else {
          handleStartNewChat();
        }
      }
    } catch (err) {
      showToast(
        err instanceof ApiError ? err.message : "Could not delete conversation.",
        "error"
      );
    } finally {
      setDeleting(false);
    }
  }

  async function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending || cooldownSeconds > 0 || isMicActive || isTranscribing) return;

    stopSpeaking();
    setError(null);
    setVoiceNotice(null);

    const tempUserMsg: ChatMessage = {
      role: "user",
      content: trimmed,
      timestamp: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
    };

    const historyForApi = messages
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, tempUserMsg]);
    setInput("");
    setSending(true);

    try {
      const res = await api.sendChatMessage({
        message: trimmed,
        history: historyForApi,
        conversation_id: activeConversationId,
        language: voicePrefs.language,
      });

      const serverConvId = res.conversation_id || activeConversationId;
      if (serverConvId && serverConvId !== activeConversationId) {
        setActiveConversationId(serverConvId);
        setSearchParams({ c: serverConvId }, { replace: true });
      }

      const detectedLang: LanguageCode =
        res.detected_language || detectTextLanguageClient(res.reply, lastDetectedLang);
      setLastDetectedLang(detectedLang);

      const nowTime = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      const persistedUserMsg: ChatMessage = {
        ...tempUserMsg,
        id: res.user_message_id ?? tempUserMsg.id,
        timestamp: nowTime,
      };
      const assistantMsg: ChatMessage = {
        id: res.assistant_message_id ?? undefined,
        role: "assistant",
        content: res.reply,
        tool_calls: res.tool_calls,
        timestamp: nowTime,
      };

      setMessages((prev) => [
        ...prev.filter((m) => m !== tempUserMsg),
        persistedUserMsg,
        assistantMsg,
      ]);

      await refreshConversationList();

      if (res.cart_updated || res.order_updated) {
        await refreshCart();
      }
      if (res.order_updated) {
        showToast("Order updated by AI Genie!", "success");
      }

      // Auto-speak concise replies when Text + Voice + Auto-Play are enabled & not muted
      const msgKey = String(assistantMsg.id ?? `last-${Date.now()}`);
      const spokenLength = stripMarkdownForSpeech(res.reply).length;
      if (
        voiceEnabled &&
        voicePrefs.autoSpeak &&
        !voicePrefs.muted &&
        spokenLength > 0 &&
        spokenLength <= 600
      ) {
        speakMessage(msgKey, res.reply, detectedLang);
      }
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m !== tempUserMsg));
      setInput(trimmed);

      if (err instanceof ApiError && err.status === 429) {
        const waitSec = extractRetrySeconds(err);
        setCooldownSeconds(waitSec);
        setError(null);
        const unit = waitSec === 1 ? "second" : "seconds";
        showToast(`I'm briefly busy. Please wait ${waitSec} ${unit} and resend.`, "info");
      } else {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Something went wrong. Your message was kept in the input box.";
        setError(msg);
        showToast(msg, "error");
      }
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    sendMessage(input);
  }

  const waitLabel = cooldownSeconds === 1 ? "second" : "seconds";
  const displayedMessages = messages.length > 0 ? messages : [greetingMessage];
  const suggestedPrompts =
    SUGGESTED_PROMPTS_BY_LANG[voicePrefs.language] || SUGGESTED_PROMPTS_BY_LANG.auto;

  const historySidebarContent = (
    <div className="flex h-full flex-col bg-stone-50/90 border-r border-stone-200/80">
      <div className="flex items-center justify-between gap-2 p-3 border-b border-stone-200/70">
        <button
          type="button"
          onClick={handleStartNewChat}
          className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-stone-900 px-3 py-2.5 text-xs font-bold text-white shadow-sm transition hover:bg-orange-600"
        >
          <Plus className="h-4 w-4" />
          New Chat
        </button>
        <button
          type="button"
          onClick={() => setHistoryDrawerOpen(false)}
          className="md:hidden rounded-lg p-2 text-stone-500 hover:bg-stone-200"
          aria-label="Close chat history"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="px-3 pt-3 pb-1.5 text-[11px] font-bold uppercase tracking-wider text-stone-400">
        Recent Chats
      </div>

      <div className="flex-1 overflow-y-auto px-2 pb-3 space-y-1">
        {loadingHistory ? (
          <div className="space-y-2 px-1 pt-1">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-11 animate-pulse rounded-xl bg-stone-200/70" />
            ))}
          </div>
        ) : historyError ? (
          <div className="mx-1 my-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-center text-xs text-rose-700 space-y-2">
            <div>{historyError}</div>
            <button
              type="button"
              onClick={async () => {
                setLoadingHistory(true);
                await refreshConversationList();
                setLoadingHistory(false);
              }}
              className="rounded-lg bg-white border border-rose-200 px-3 py-1 font-semibold text-rose-700 hover:bg-rose-100"
            >
              Retry
            </button>
          </div>
        ) : conversations.length === 0 ? (
          <div className="px-3 py-8 text-center text-xs text-stone-400 leading-relaxed">
            No conversations yet. Send a message to start your first chat!
          </div>
        ) : (
          conversations.map((conv) => {
            const active = conv.id === activeConversationId;
            return (
              <div
                key={conv.id}
                className={`group flex items-center gap-1 rounded-xl px-2.5 py-2 transition ${
                  active
                    ? "bg-white text-stone-900 shadow-sm border border-orange-200"
                    : "text-stone-600 hover:bg-white/80 hover:text-stone-900 border border-transparent"
                }`}
              >
                <button
                  type="button"
                  onClick={() => handleSelectConversation(conv.id)}
                  className="flex min-w-0 flex-1 items-start gap-2 text-left"
                >
                  <MessageSquare
                    className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${
                      active ? "text-orange-500" : "text-stone-400"
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12.5px] font-semibold leading-snug">
                      {conv.title}
                    </div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-stone-400">
                      <span>{formatRelativeDate(conv.updated_at)}</span>
                      <span>·</span>
                      <span>{conv.message_count} msgs</span>
                    </div>
                  </div>
                </button>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setDeleteTarget(conv);
                  }}
                  className="shrink-0 rounded-lg p-1.5 text-stone-400 opacity-70 md:opacity-0 md:group-hover:opacity-100 transition hover:bg-rose-50 hover:text-rose-600"
                  title="Delete conversation"
                  aria-label={`Delete ${conv.title}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <div className="relative flex h-[calc(100vh-5rem)] lg:h-[calc(100vh-3rem)] rounded-3xl border border-stone-200/80 bg-white shadow-sm overflow-hidden">
      {/* Desktop Chat History Sidebar */}
      <aside className="hidden md:flex md:w-64 lg:w-72 shrink-0 flex-col">
        {historySidebarContent}
      </aside>

      {/* Mobile Chat History Drawer */}
      {historyDrawerOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-stone-950/50 backdrop-blur-sm"
            onClick={() => setHistoryDrawerOpen(false)}
          />
          <aside className="relative z-10 flex w-72 max-w-[85vw] flex-col bg-white shadow-2xl">
            {historySidebarContent}
          </aside>
        </div>
      )}

      {/* Main Conversation Pane */}
      <div className="flex flex-1 min-w-0 flex-col">
        {/* Header with Language Selector + Voice Controls */}
        <div className="relative flex flex-wrap items-center justify-between gap-2.5 border-b border-stone-100 bg-white px-4 sm:px-5 py-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setHistoryDrawerOpen(true)}
              className="md:hidden rounded-xl border border-stone-200 p-2 text-stone-600 hover:bg-stone-50"
              aria-label="Open chat history"
            >
              <History className="h-4 w-4" />
            </button>
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-orange-500 to-rose-500 text-white shadow-sm">
              <Sparkles className="h-[18px] w-[18px]" />
            </div>
            <div className="min-w-0">
              <h1 className="truncate text-[14.5px] font-bold text-stone-900 leading-tight">
                {activeConversationId
                  ? conversations.find((c) => c.id === activeConversationId)?.title ||
                    "Twiggy Genie"
                  : "Twiggy Genie"}
              </h1>
              <p className="truncate text-[11.5px] text-stone-500">
                {status?.configured
                  ? `${voiceEnabled ? "Text + Voice" : "Text Only"} · AI Food Assistant`
                  : "Assistant unavailable — check configuration"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2">
            {/* Language Selector */}
            <div className="inline-flex items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2.5 py-1">
              <Globe className="h-3.5 w-3.5 text-orange-500 shrink-0" />
              <select
                aria-label="Response language"
                value={voicePrefs.language}
                onChange={(e) => handleLanguageChange(e.target.value as LanguagePreference)}
                className="bg-transparent text-[11.5px] font-semibold text-stone-700 outline-none cursor-pointer"
              >
                {LANGUAGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.value === "auto" ? "Auto Detect" : opt.nativeLabel}
                  </option>
                ))}
              </select>
            </div>

            {/* Mute / Unmute */}
            {ttsSupported && voiceEnabled && (
              <button
                type="button"
                onClick={() => updateVoicePrefs({ muted: !voicePrefs.muted })}
                className={`rounded-full border p-1.5 transition ${
                  voicePrefs.muted
                    ? "border-rose-200 bg-rose-50 text-rose-600"
                    : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-orange-50 hover:text-orange-600"
                }`}
                title={voicePrefs.muted ? "Unmute Genie voice" : "Mute Genie voice"}
                aria-label={voicePrefs.muted ? "Unmute voice" : "Mute voice"}
              >
                {voicePrefs.muted ? (
                  <VolumeX className="h-3.5 w-3.5" />
                ) : (
                  <Volume2 className="h-3.5 w-3.5" />
                )}
              </button>
            )}

            {/* Voice Settings Toggle */}
            <button
              type="button"
              onClick={() => setShowVoiceSettings((v) => !v)}
              className={`rounded-full border p-1.5 transition ${
                showVoiceSettings
                  ? "border-orange-300 bg-orange-50 text-orange-700"
                  : "border-stone-200 bg-stone-50 text-stone-600 hover:bg-stone-100"
              }`}
              title="Voice & Language Settings"
              aria-label="Voice settings"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
            </button>

            <button
              type="button"
              onClick={handleStartNewChat}
              className="md:hidden inline-flex items-center gap-1 rounded-full border border-stone-200 bg-stone-50 px-2.5 py-1 text-[11px] font-semibold text-stone-700"
            >
              <Plus className="h-3.5 w-3.5" /> New
            </button>

            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                isRateLimited
                  ? "bg-amber-50 text-amber-700 border border-amber-200"
                  : status?.configured
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200/80"
                  : "bg-amber-50 text-amber-700 border border-amber-200"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isRateLimited
                    ? "bg-amber-500 animate-pulse"
                    : status?.configured
                    ? "bg-emerald-500"
                    : "bg-amber-500"
                }`}
              />
              {isRateLimited
                ? `Wait ${cooldownSeconds}s`
                : status?.configured
                ? "Online"
                : "Key Needed"}
            </span>
          </div>

          {/* Voice Preferences Popover */}
          {showVoiceSettings && (
            <div className="absolute right-4 top-full z-40 mt-2 w-72 rounded-2xl border border-stone-200 bg-white p-4 shadow-xl space-y-3.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-bold text-stone-900">Voice & Language Settings</span>
                <button
                  type="button"
                  onClick={() => setShowVoiceSettings(false)}
                  className="rounded-lg p-1 text-stone-400 hover:bg-stone-100"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>

              <div className="space-y-1.5">
                <div className="font-semibold text-stone-600">Conversation Mode</div>
                <div className="grid grid-cols-2 gap-1.5">
                  <button
                    type="button"
                    onClick={() => updateVoicePrefs({ mode: "text_voice" })}
                    className={`rounded-xl border py-2 font-bold transition ${
                      voicePrefs.mode === "text_voice"
                        ? "border-orange-500 bg-orange-50 text-orange-700"
                        : "border-stone-200 text-stone-600 hover:bg-stone-50"
                    }`}
                  >
                    Text + Voice
                  </button>
                  <button
                    type="button"
                    onClick={() => updateVoicePrefs({ mode: "text_only" })}
                    className={`rounded-xl border py-2 font-bold transition ${
                      voicePrefs.mode === "text_only"
                        ? "border-orange-500 bg-orange-50 text-orange-700"
                        : "border-stone-200 text-stone-600 hover:bg-stone-50"
                    }`}
                  >
                    Text Only
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="font-semibold text-stone-700">Automatic Voice Replies</div>
                  <div className="text-[10.5px] text-stone-400">Read concise replies aloud</div>
                </div>
                <button
                  type="button"
                  onClick={() => updateVoicePrefs({ autoSpeak: !voicePrefs.autoSpeak })}
                  className={`rounded-full px-3 py-1 text-[11px] font-bold transition ${
                    voicePrefs.autoSpeak
                      ? "bg-emerald-500 text-white"
                      : "bg-stone-200 text-stone-600"
                  }`}
                >
                  {voicePrefs.autoSpeak ? "Enabled" : "Disabled"}
                </button>
              </div>

              <div className="space-y-1.5">
                <div className="font-semibold text-stone-600">Input & Reply Language</div>
                <select
                  value={voicePrefs.language}
                  onChange={(e) => handleLanguageChange(e.target.value as LanguagePreference)}
                  className="w-full rounded-xl border border-stone-200 px-3 py-2 font-semibold text-stone-700 outline-none focus:border-orange-400"
                >
                  {LANGUAGE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label} {opt.value !== "auto" && opt.value !== "en" ? `(${opt.nativeLabel})` : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="rounded-xl bg-stone-50 p-2.5 text-[10.5px] text-stone-500 leading-relaxed">
                Voice stays in your browser (Web Speech API). No audio recordings are stored or uploaded.
              </div>
            </div>
          )}
        </div>

        {/* Config Warning Banner */}
        {status && !status.configured && (
          <div className="flex items-start gap-2.5 border-b border-amber-200 bg-amber-50 px-5 py-2.5 text-xs text-amber-900">
            <AlertCircle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
            <div>
              <span className="font-semibold">GROQ_API_KEY not configured yet.</span> Add your key
              to <code className="rounded bg-amber-100 px-1 font-mono">backend/.env</code> and
              restart the backend server to chat live with AI Genie.
            </div>
          </div>
        )}

        {/* Conversation Thread */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-6 bg-[#FCFAF7]">
          {loadingMessages ? (
            <div className="mx-auto max-w-3xl space-y-4">
              {[1, 2, 3].map((n) => (
                <div
                  key={n}
                  className={`h-16 animate-pulse rounded-2xl ${
                    n % 2 === 0
                      ? "ml-auto w-2/3 bg-stone-200/80"
                      : "w-3/4 bg-white border border-stone-200/60"
                  }`}
                />
              ))}
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-6">
              {displayedMessages.map((msg, idx) => {
                const isUser = msg.role === "user";
                const msgKey = String(msg.id ?? `tmp-${idx}`);
                const isThisSpeaking = speakingKey === msgKey;

                return (
                  <div
                    key={msgKey}
                    className={`flex gap-3 sm:gap-3.5 ${
                      isUser ? "justify-end" : "justify-start items-start"
                    }`}
                  >
                    {!isUser && (
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-rose-500 text-white shadow-sm">
                        <Sparkles
                          className={`h-4 w-4 ${isThisSpeaking ? "animate-pulse" : ""}`}
                        />
                      </div>
                    )}

                    <div
                      className={`min-w-0 space-y-2 ${
                        isUser
                          ? "max-w-[82%] sm:max-w-[70%] flex flex-col items-end"
                          : "max-w-[88%] sm:max-w-[82%] flex-1"
                      }`}
                    >
                      <div
                        className={
                          isUser
                            ? "rounded-2xl rounded-br-md bg-stone-900 px-4 py-2.5 text-white shadow-sm"
                            : `rounded-2xl rounded-tl-md border bg-white px-4 sm:px-5 py-3.5 text-stone-800 shadow-[0_1px_2px_rgba(0,0,0,0.03)] transition ${
                                isThisSpeaking
                                  ? "border-orange-300 ring-2 ring-orange-100"
                                  : "border-stone-200/70"
                              }`
                        }
                      >
                        <ChatMessageContent content={msg.content} isUser={isUser} />
                      </div>

                      {/* AI Action Bar: Voice Playback Controls + Collapsible MCP Tool Trace */}
                      {!isUser && (
                        <div className="flex flex-wrap items-center gap-2">
                          {ttsSupported && voiceEnabled && (
                            <div className="inline-flex items-center gap-1 rounded-xl border border-stone-200/80 bg-white px-2 py-1 text-[11px] font-medium text-stone-600">
                              {isThisSpeaking ? (
                                <>
                                  <span className="mr-1 inline-flex items-center gap-1 text-orange-600 font-semibold">
                                    <span className="h-1.5 w-1.5 rounded-full bg-orange-500 animate-ping" />
                                    {isPaused ? "Paused" : "Speaking"}
                                  </span>
                                  <button
                                    type="button"
                                    onClick={togglePauseResume}
                                    className="rounded-lg p-1 hover:bg-stone-100 text-stone-700"
                                    title={isPaused ? "Resume" : "Pause"}
                                    aria-label={isPaused ? "Resume audio" : "Pause audio"}
                                  >
                                    {isPaused ? (
                                      <Play className="h-3.5 w-3.5" />
                                    ) : (
                                      <Pause className="h-3.5 w-3.5" />
                                    )}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={stopSpeaking}
                                    className="rounded-lg p-1 hover:bg-rose-50 text-rose-600"
                                    title="Stop"
                                    aria-label="Stop audio"
                                  >
                                    <Square className="h-3 w-3 fill-rose-600" />
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => speakMessage(msgKey, msg.content)}
                                  className="inline-flex items-center gap-1 px-1 py-0.5 text-stone-600 hover:text-orange-600 transition"
                                  title="Listen to this response"
                                >
                                  <Volume2 className="h-3.5 w-3.5" />
                                  <span>Listen</span>
                                </button>
                              )}
                            </div>
                          )}

                          {msg.tool_calls && msg.tool_calls.length > 0 && (
                            <div className="w-fit max-w-full rounded-xl border border-stone-200/70 bg-white/80 text-xs overflow-hidden">
                              <button
                                type="button"
                                onClick={() => setOpenTraceIdx(openTraceIdx === idx ? null : idx)}
                                className="flex items-center gap-2 px-3 py-1.5 font-medium text-stone-500 transition hover:bg-stone-50 hover:text-stone-800"
                              >
                                <Wrench className="h-3.5 w-3.5 text-orange-500" />
                                <span>
                                  Checked {msg.tool_calls.length}{" "}
                                  {msg.tool_calls.length === 1 ? "tool" : "tools"}
                                </span>
                                {openTraceIdx === idx ? (
                                  <ChevronUp className="h-3.5 w-3.5" />
                                ) : (
                                  <ChevronDown className="h-3.5 w-3.5" />
                                )}
                              </button>
                              {openTraceIdx === idx && (
                                <div className="border-t border-stone-100 divide-y divide-stone-100 px-3 py-2 space-y-1.5">
                                  {msg.tool_calls.map((tc, tIdx) => (
                                    <div key={tIdx} className="pt-1.5 first:pt-0">
                                      <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-stone-700">
                                        {tc.is_error ? (
                                          <AlertCircle className="h-3.5 w-3.5 text-rose-500" />
                                        ) : (
                                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                                        )}
                                        {tc.tool_name}
                                      </div>
                                      <div className="pl-5 text-[11.5px] text-stone-500 leading-snug">
                                        {tc.result_summary}
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {msg.timestamp && (
                        <div
                          className={`px-1 text-[10.5px] text-stone-400 ${
                            isUser ? "text-right" : "text-left"
                          }`}
                        >
                          {msg.timestamp}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {sending && (
                <div className="flex items-start gap-3 sm:gap-3.5">
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-orange-500 to-rose-500 text-white shadow-sm">
                    <Sparkles className="h-4 w-4 animate-pulse" />
                  </div>
                  <div className="inline-flex items-center gap-2.5 rounded-2xl rounded-tl-md border border-stone-200/70 bg-white px-4 py-3 shadow-[0_1px_2px_rgba(0,0,0,0.03)]">
                    <span className="flex items-center gap-1">
                      <span className="h-1.5 w-1.5 rounded-full bg-orange-400 animate-bounce" />
                      <span className="h-1.5 w-1.5 rounded-full bg-orange-400 animate-bounce [animation-delay:150ms]" />
                      <span className="h-1.5 w-1.5 rounded-full bg-orange-400 animate-bounce [animation-delay:300ms]" />
                    </span>
                    <span className="text-[13.5px] text-stone-500">Genie is thinking…</span>
                  </div>
                </div>
              )}

              {isRateLimited && (
                <div
                  role="alert"
                  className="flex items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-[13px] font-medium text-amber-900"
                >
                  <Clock className="h-4 w-4 shrink-0 text-amber-600 animate-pulse" />
                  <div>
                    Genie is briefly busy.{" "}
                    <span className="font-semibold">
                      Please wait {cooldownSeconds} {waitLabel}
                    </span>{" "}
                    and try again. Your message is saved in the box below.
                  </div>
                </div>
              )}

              {error && (
                <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] font-medium text-rose-700">
                  {error} Your message has been kept in the input box so you can retry.
                </div>
              )}

              <div ref={endRef} />
            </div>
          )}
        </div>

        {/* Bottom Suggested Prompts + Voice Bar + Composer */}
        <div className="border-t border-stone-100 bg-white px-4 sm:px-6 pt-3 pb-4">
          <div className="mx-auto max-w-3xl space-y-2.5">
            {/* Active Voice Recording / Processing / Transcribing / Completed Bar */}
            {recorderState !== "idle" && recorderState !== "error" && (
              <div
                className={`flex flex-wrap items-center justify-between gap-2.5 rounded-2xl border px-4 py-2 text-xs font-semibold ${
                  recorderState === "recording"
                    ? "border-rose-200 bg-rose-50 text-rose-800"
                    : recorderState === "completed"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-amber-200 bg-amber-50 text-amber-900"
                }`}
              >
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <span
                    className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                      recorderState === "recording"
                        ? "bg-rose-500 animate-ping"
                        : recorderState === "completed"
                        ? "bg-emerald-500"
                        : "bg-amber-500 animate-pulse"
                    }`}
                  />
                  <span className="truncate">
                    {recorderState === "requesting_permission"
                      ? "Requesting microphone permission…"
                      : recorderState === "recording"
                      ? `Recording (${
                          LANGUAGE_OPTIONS.find((o) => o.value === voicePrefs.language)?.label ||
                          "Auto Detect"
                        }) · ${formatRecordingDuration(recordSeconds)} / ${formatRecordingDuration(maxRecordSeconds)} — tap Stop to transcribe`
                      : recorderState === "processing"
                      ? "Processing recorded audio…"
                      : recorderState === "transcribing"
                      ? "Transcribing speech with Groq Whisper…"
                      : "Completed ✓ Review or edit your text below, then click Send."}
                  </span>
                </div>
                {(recorderState === "requesting_permission" || recorderState === "recording") && (
                  <div className="flex shrink-0 items-center gap-1.5">
                    {recorderState === "recording" && (
                      <button
                        type="button"
                        onClick={stopVoiceInput}
                        className="rounded-lg bg-stone-900 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-stone-700"
                      >
                        Stop &amp; Transcribe
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={cancelVoiceInput}
                      className="rounded-lg border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-bold text-rose-700 hover:bg-rose-100"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Friendly Voice Error / Permission Notice */}
            {voiceNotice && !isMicActive && !isTranscribing && (
              <div className="flex items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-medium text-amber-900">
                <span>{voiceNotice}</span>
                <button
                  type="button"
                  onClick={() => setVoiceNotice(null)}
                  className="text-amber-600 hover:text-amber-900"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            {/* Suggested Prompts */}
            <div className="flex gap-2 overflow-x-auto pb-0.5">
              {suggestedPrompts.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => sendMessage(p)}
                  disabled={sending || isRateLimited || isMicActive || isTranscribing}
                  className="shrink-0 rounded-full border border-stone-200 bg-stone-50 px-3 py-1.5 text-[12px] font-medium text-stone-700 transition hover:border-orange-300 hover:bg-orange-50 hover:text-orange-800 disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  {p}
                </button>
              ))}
            </div>

            {/* Rounded Composer with Editable Auto-Resize Textarea & Mic Button */}
            <form
              onSubmit={handleSubmit}
              className="flex items-end gap-2 rounded-2xl border border-stone-200 bg-[#FCFAF7] p-1.5 pl-4 transition focus-within:border-orange-400 focus-within:bg-white focus-within:ring-4 focus-within:ring-orange-100/70"
            >
              <textarea
                ref={textareaRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (!sending && !isRateLimited && !isMicActive && !isTranscribing && input.trim()) {
                      sendMessage(input);
                    }
                  }
                }}
                placeholder={
                  isRateLimited
                    ? `Please wait ${cooldownSeconds} ${waitLabel} (your message is saved)…`
                    : recorderState === "requesting_permission"
                    ? "Requesting microphone access…"
                    : isRecording
                    ? `Recording ${formatRecordingDuration(recordSeconds)}… tap Stop to transcribe`
                    : isTranscribing
                    ? "Transcribing your speech with Groq Whisper…"
                    : "Message Twiggy Genie in English, తెలుగు, or हिन्दी…"
                }
                disabled={sending}
                className="max-h-28 flex-1 resize-none bg-transparent py-2 text-[15px] leading-snug text-stone-900 placeholder:text-stone-400 outline-none"
              />

              {/* Microphone Voice Recording Button (Groq Whisper) */}
              {voiceEnabled && (
                <button
                  type="button"
                  onClick={() => (isRecording ? stopVoiceInput() : isMicActive ? cancelVoiceInput() : startVoiceInput())}
                  disabled={sending || isRateLimited || isTranscribing}
                  className={`inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition disabled:opacity-40 ${
                    isRecording
                      ? "bg-rose-500 text-white animate-pulse shadow-sm"
                      : recorderState === "requesting_permission"
                      ? "bg-amber-500 text-white animate-pulse shadow-sm"
                      : isTranscribing
                      ? "bg-amber-100 text-amber-700"
                      : sttSupported
                      ? "bg-orange-50 text-orange-600 hover:bg-orange-100"
                      : "bg-stone-100 text-stone-400 hover:bg-stone-200"
                  }`}
                  title={
                    isRecording
                      ? "Stop recording and transcribe"
                      : recorderState === "requesting_permission"
                      ? "Cancel microphone request"
                      : isTranscribing
                      ? "Transcribing speech…"
                      : sttSupported
                      ? "Record voice (Groq Whisper — English, తెలుగు, हिन्दी)"
                      : "Audio recording unavailable in this browser"
                  }
                  aria-label={isRecording ? "Stop recording" : "Start voice recording"}
                >
                  {isRecording ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                </button>
              )}

              <button
                type="submit"
                disabled={sending || isRateLimited || isMicActive || isTranscribing || !input.trim()}
                className="inline-flex h-9 min-w-[36px] shrink-0 items-center justify-center rounded-xl bg-stone-900 px-2.5 text-xs font-semibold text-white transition hover:bg-orange-600 disabled:bg-stone-200 disabled:text-stone-400 disabled:cursor-not-allowed"
                aria-label="Send message"
              >
                {isRateLimited ? `${cooldownSeconds}s` : <ArrowUp className="h-[18px] w-[18px]" />}
              </button>
            </form>
          </div>
        </div>
      </div>

      {/* Delete Conversation Confirmation Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/50 p-4 backdrop-blur-sm">
          <div className="w-full max-w-sm rounded-2xl bg-white p-5 shadow-2xl space-y-4">
            <div className="space-y-1">
              <h2 className="text-base font-bold text-stone-900">Delete conversation?</h2>
              <p className="text-xs text-stone-500 leading-relaxed">
                This will permanently delete{" "}
                <span className="font-semibold text-stone-800">“{deleteTarget.title}”</span> and
                all of its saved messages.
              </p>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                className="rounded-xl border border-stone-200 px-4 py-2 text-xs font-bold text-stone-700 hover:bg-stone-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={confirmDeleteConversation}
                className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {deleting ? "Deleting…" : "Delete"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
