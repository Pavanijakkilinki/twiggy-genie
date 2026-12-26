import type { LanguageCode, LanguagePreference } from "../types/api";

export type ConversationMode = "text_voice" | "text_only";

export interface VoicePreferences {
  mode: ConversationMode;
  autoSpeak: boolean;
  muted: boolean;
  language: LanguagePreference;
}

const VOICE_PREFS_KEY = "twiggy_genie_voice_prefs";

export const DEFAULT_VOICE_PREFS: VoicePreferences = {
  mode: "text_voice",
  autoSpeak: true,
  muted: false,
  language: "auto",
};

export const LANGUAGE_OPTIONS: Array<{
  value: LanguagePreference;
  label: string;
  nativeLabel: string;
  bcp47: string;
}> = [
  { value: "auto", label: "Auto Detect", nativeLabel: "Auto", bcp47: "en-IN" },
  { value: "en", label: "English", nativeLabel: "English", bcp47: "en-IN" },
  { value: "te", label: "Telugu", nativeLabel: "తెలుగు", bcp47: "te-IN" },
  { value: "hi", label: "Hindi", nativeLabel: "हिन्दी", bcp47: "hi-IN" },
];

export function loadVoicePrefs(): VoicePreferences {
  try {
    const raw = localStorage.getItem(VOICE_PREFS_KEY);
    if (!raw) return DEFAULT_VOICE_PREFS;
    const parsed = JSON.parse(raw);
    return {
      mode: parsed.mode === "text_only" ? "text_only" : "text_voice",
      autoSpeak: typeof parsed.autoSpeak === "boolean" ? parsed.autoSpeak : true,
      muted: typeof parsed.muted === "boolean" ? parsed.muted : false,
      language: ["auto", "en", "te", "hi"].includes(parsed.language) ? parsed.language : "auto",
    };
  } catch {
    return DEFAULT_VOICE_PREFS;
  }
}

export function saveVoicePrefs(prefs: VoicePreferences): void {
  try {
    localStorage.setItem(VOICE_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota errors
  }
}

export function detectTextLanguageClient(text: string, fallback: LanguageCode = "en"): LanguageCode {
  const teMatches = (text.match(/[\u0C00-\u0C7F]/g) || []).length;
  const hiMatches = (text.match(/[\u0900-\u097F]/g) || []).length;
  const latinMatches = (text.match(/[A-Za-z]/g) || []).length;
  if (teMatches > 0 && teMatches >= hiMatches) return "te";
  if (hiMatches > 0 && hiMatches > teMatches) return "hi";
  if (latinMatches > 0) return "en";
  return fallback;
}

export function toBcp47(lang: LanguagePreference | LanguageCode): string {
  if (lang === "te") return "te-IN";
  if (lang === "hi") return "hi-IN";
  return "en-IN";
}

/**
 * Convert Markdown AI reply into natural spoken plain text (removes **, |, #, ```, URLs, <svg>).
 */
export function stripMarkdownForSpeech(markdown: string): string {
  return markdown
    .replace(/<svg[\s\S]*?<\/svg>/gi, "")
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, "$1")
    .replace(/^[#>*\-\s]+/gm, "")
    .replace(/\|/g, ", ")
    .replace(/[-]{3,}/g, " ")
    .replace(/[*_`~]/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

export type SpeechListeningState = "idle" | "starting" | "listening" | "stopping";
export type MicPermissionState = "granted" | "denied" | "prompt" | "unknown";

export const DEFAULT_SPEECH_STARTUP_TIMEOUT_MS = 8000;
export const DEFAULT_SPEECH_SILENCE_TIMEOUT_MS = 15000;
export const DEFAULT_SPEECH_MAX_SESSION_MS = 90000;

export interface SpeechRecognitionAlternativeLike {
  transcript: string;
  confidence?: number;
}

export interface SpeechRecognitionResultLike {
  isFinal: boolean;
  length: number;
  0: SpeechRecognitionAlternativeLike;
}

export interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

export interface SpeechRecognitionErrorEventLike {
  error: string;
  message?: string;
}

export interface BrowserSpeechRecognition {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onaudiostart: (() => void) | null;
  onspeechstart: (() => void) | null;
  onspeechend: (() => void) | null;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: ((ev: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

export type BrowserSpeechRecognitionConstructor = new () => BrowserSpeechRecognition;

export function getSpeechRecognitionConstructor(): BrowserSpeechRecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as Record<string, unknown>;
  const ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  return typeof ctor === "function" ? (ctor as BrowserSpeechRecognitionConstructor) : null;
}

export function isSpeechRecognitionSupported(): boolean {
  return getSpeechRecognitionConstructor() !== null;
}

export function normalizeSpeechWhitespace(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

/**
 * Append a speech segment without duplicating consecutive identical segments or
 * overlapping boundary words (common Chrome/Edge interim-to-final transition quirks).
 */
export function dedupeAppendSegment(existing: string, incoming: string): string {
  const left = normalizeSpeechWhitespace(existing);
  const right = normalizeSpeechWhitespace(incoming);
  if (!left) return right;
  if (!right) return left;

  const leftLower = left.toLowerCase();
  const rightLower = right.toLowerCase();

  // Exact repeat of entire accumulated transcript or trailing substring
  if (leftLower === rightLower || leftLower.endsWith(` ${rightLower}`)) {
    return left;
  }
  // Browser emitted a cumulative replacement starting with the existing text
  if (rightLower.startsWith(`${leftLower} `)) {
    return right;
  }

  // Word-level suffix/prefix overlap deduplication (e.g., "order masala dosa" + "masala dosa please")
  const leftWords = left.split(" ");
  const rightWords = right.split(" ");
  const maxOverlap = Math.min(leftWords.length, rightWords.length, 8);
  for (let overlap = maxOverlap; overlap >= 1; overlap--) {
    const leftTail = leftWords.slice(-overlap).join(" ").toLowerCase();
    const rightHead = rightWords.slice(0, overlap).join(" ").toLowerCase();
    if (leftTail === rightHead) {
      const remainder = rightWords.slice(overlap).join(" ");
      return remainder ? `${left} ${remainder}` : left;
    }
  }

  return `${left} ${right}`;
}

/**
 * Process a Web Speech API `onresult` event into deduplicated final and live interim text.
 * Finalized indices are tracked in `finalSegments` so continuous sessions never double-append.
 */
export function extractTranscriptFromEvent(
  event: SpeechRecognitionEventLike,
  finalSegments: Map<number, string>
): { finalText: string; interimText: string } {
  const startIdx = Math.max(0, event.resultIndex || 0);
  const interimParts: string[] = [];

  for (let i = startIdx; i < event.results.length; i++) {
    const result = event.results[i];
    if (!result || !result[0]) continue;
    const chunk = normalizeSpeechWhitespace(result[0].transcript || "");
    if (!chunk) continue;

    if (result.isFinal) {
      finalSegments.set(i, chunk);
    }
  }

  // Gather any currently unfinalized interim results across the active result list
  for (let i = 0; i < event.results.length; i++) {
    const result = event.results[i];
    if (!result || result.isFinal || !result[0]) continue;
    const chunk = normalizeSpeechWhitespace(result[0].transcript || "");
    if (chunk) {
      interimParts.push(chunk);
    }
  }

  // Rebuild finalized text in strict chronological result-index order with deduplication
  const orderedIndices = Array.from(finalSegments.keys()).sort((a, b) => a - b);
  let finalText = "";
  for (const idx of orderedIndices) {
    finalText = dedupeAppendSegment(finalText, finalSegments.get(idx) || "");
  }

  let interimText = "";
  for (const part of interimParts) {
    interimText = dedupeAppendSegment(interimText, part);
  }

  return { finalText, interimText };
}

/**
 * Merge the user's pre-existing draft, finalized transcript, and live interim words cleanly.
 */
export function mergeComposerTranscript(
  baseDraft: string,
  finalTranscript: string,
  interimTranscript: string
): string {
  const withFinal = dedupeAppendSegment(baseDraft, finalTranscript);
  if (!interimTranscript) return withFinal;
  return dedupeAppendSegment(withFinal, interimTranscript);
}

export interface ClassifiedSpeechError {
  message: string;
  isSilence: boolean;
  isFatal: boolean;
  shouldIgnore: boolean;
}

export function classifySpeechError(errorCode: string): ClassifiedSpeechError {
  switch (errorCode) {
    case "aborted":
      return {
        message: "",
        isSilence: false,
        isFatal: false,
        shouldIgnore: true,
      };
    case "no-speech":
      return {
        message: "No speech detected. Tap the mic and speak clearly, or type your message.",
        isSilence: true,
        isFatal: false,
        shouldIgnore: false,
      };
    case "not-allowed":
    case "service-not-allowed":
      return {
        message:
          "Microphone permission denied. Allow microphone access in browser settings or type normally.",
        isSilence: false,
        isFatal: true,
        shouldIgnore: false,
      };
    case "audio-capture":
      return {
        message:
          "Microphone unavailable — no mic was found or it is busy in another app. Check your mic and try again.",
        isSilence: false,
        isFatal: true,
        shouldIgnore: false,
      };
    case "network":
      return {
        message:
          "Speech recognition network error. Web Speech API requires an internet connection — check your connection or type instead.",
        isSilence: false,
        isFatal: true,
        shouldIgnore: false,
      };
    case "language-not-supported":
      return {
        message:
          "Selected language is not supported for voice input in this browser. Try English or type your message.",
        isSilence: false,
        isFatal: true,
        shouldIgnore: false,
      };
    default:
      return {
        message: `Voice input stopped (${errorCode || "unknown error"}). You can try again or keep typing.`,
        isSilence: false,
        isFatal: true,
        shouldIgnore: false,
      };
  }
}

export interface SpeechSnapshot {
  state: SpeechListeningState;
  audioReady: boolean;
  interimText: string;
  permission: MicPermissionState;
}

export interface SpeechStartOptions {
  lang: string;
  baseDraft: string;
}

export interface PermissionStatusLike {
  state: string;
  onchange: (() => void) | null;
}

export interface PermissionsLike {
  query: (descriptor: { name: PermissionName }) => Promise<PermissionStatusLike>;
}

export interface SpeechControllerOptions {
  onStateChange: (snapshot: SpeechSnapshot) => void;
  onTranscript: (mergedText: string, interimText: string) => void;
  onNotice: (message: string | null) => void;
  onBeforeStart?: () => void;
  startupTimeoutMs?: number;
  silenceTimeoutMs?: number;
  maxSessionMs?: number;
  getConstructor?: () => BrowserSpeechRecognitionConstructor | null;
  getPermissions?: () => PermissionsLike | null;
  setTimer?: (fn: () => void, ms: number) => number;
  clearTimer?: (id: number) => void;
}

export interface SpeechRecognitionController {
  start: (options: SpeechStartOptions) => boolean;
  stop: (preserveEditedInput?: boolean) => void;
  cancel: () => void;
  checkPermission: () => Promise<MicPermissionState>;
  getSnapshot: () => SpeechSnapshot;
  isActive: () => boolean;
  destroy: () => void;
}

function defaultGetPermissions(): PermissionsLike | null {
  if (typeof navigator === "undefined") return null;
  const perms = (navigator as Navigator & { permissions?: PermissionsLike }).permissions;
  return perms && typeof perms.query === "function" ? perms : null;
}

function normalizePermissionState(raw: string): MicPermissionState {
  if (raw === "granted" || raw === "denied" || raw === "prompt") return raw;
  return "unknown";
}

/**
 * Reusable single-instance Web Speech API controller.
 *
 * Key optimizations:
 * - Lazily creates and reuses ONE `SpeechRecognition` instance across turns (avoids
 *   repeated object allocation and recognizer teardown/recreation overhead).
 * - Checks cached Permissions API state synchronously without awaiting before `start()`
 *   so browser user-gesture activation is preserved and startup fires on the click tick.
 * - Tracks `starting` -> `listening` (onstart) -> `audioReady` (onaudiostart / speech / result)
 *   so the UI responds immediately without falsely claiming the mic is ready before confirmation.
 * - Guards every callback with a monotonic `sessionId` and instance check to prevent
 *   duplicate sessions, stale handlers, and memory leaks.
 */
export function createSpeechRecognitionController(
  options: SpeechControllerOptions
): SpeechRecognitionController {
  const startupTimeoutMs = options.startupTimeoutMs ?? DEFAULT_SPEECH_STARTUP_TIMEOUT_MS;
  const silenceTimeoutMs = options.silenceTimeoutMs ?? DEFAULT_SPEECH_SILENCE_TIMEOUT_MS;
  const maxSessionMs = options.maxSessionMs ?? DEFAULT_SPEECH_MAX_SESSION_MS;
  const getCtor = options.getConstructor ?? getSpeechRecognitionConstructor;
  const getPerms = options.getPermissions ?? defaultGetPermissions;
  const scheduleTimer =
    options.setTimer ??
    ((fn: () => void, ms: number) => window.setTimeout(fn, ms) as unknown as number);
  const cancelTimer =
    options.clearTimer ?? ((id: number) => window.clearTimeout(id));

  let destroyed = false;
  let instance: BrowserSpeechRecognition | null = null;
  let permissionStatus: PermissionStatusLike | null = null;
  let permissionCheckInFlight: Promise<MicPermissionState> | null = null;

  let state: SpeechListeningState = "idle";
  let audioReady = false;
  let permission: MicPermissionState = "unknown";
  let interimText = "";

  let activeSessionId = 0;
  let baseDraft = "";
  let finalSegments = new Map<number, string>();
  let committedFinal = "";
  let lastInterim = "";
  let cancelRequested = false;
  let userStopped = false;
  let errorShown = false;
  let pendingRestart: SpeechStartOptions | null = null;

  let startupTimer: number | null = null;
  let silenceTimer: number | null = null;
  let maxSessionTimer: number | null = null;

  function emitState(): void {
    if (destroyed) return;
    options.onStateChange({ state, audioReady, interimText, permission });
  }

  function clearAllTimers(): void {
    if (startupTimer !== null) {
      cancelTimer(startupTimer);
      startupTimer = null;
    }
    if (silenceTimer !== null) {
      cancelTimer(silenceTimer);
      silenceTimer = null;
    }
    if (maxSessionTimer !== null) {
      cancelTimer(maxSessionTimer);
      maxSessionTimer = null;
    }
  }

  function detachAndDropInstance(shouldAbort: boolean): void {
    const rec = instance;
    instance = null;
    if (!rec) return;
    rec.onstart = null;
    rec.onaudiostart = null;
    rec.onspeechstart = null;
    rec.onspeechend = null;
    rec.onresult = null;
    rec.onerror = null;
    rec.onend = null;
    if (shouldAbort) {
      try {
        rec.abort();
      } catch {
        // Ignore abort errors on inactive or torn-down instances
      }
    }
  }

  function resetToIdle(): void {
    clearAllTimers();
    state = "idle";
    audioReady = false;
    interimText = "";
    lastInterim = "";
    emitState();
  }

  function resetSilenceWatchdog(sessionId: number): void {
    if (silenceTimer !== null) {
      cancelTimer(silenceTimer);
    }
    silenceTimer = scheduleTimer(() => {
      if (destroyed || sessionId !== activeSessionId || state !== "listening") return;
      errorShown = true;
      const hadWords = Boolean(committedFinal.trim() || lastInterim.trim());
      options.onNotice(
        hadWords
          ? "Paused listening after silence. Your text is ready to review or send."
          : "No speech detected. Tap the mic to try again or type your message."
      );
      stop(false);
    }, silenceTimeoutMs);
  }

  function bindInstanceHandlers(rec: BrowserSpeechRecognition): void {
    rec.onstart = () => {
      if (destroyed || rec !== instance || state !== "starting") return;
      if (startupTimer !== null) {
        cancelTimer(startupTimer);
        startupTimer = null;
      }
      permission = "granted";
      state = "listening";
      emitState();

      const mySession = activeSessionId;
      resetSilenceWatchdog(mySession);
      maxSessionTimer = scheduleTimer(() => {
        if (destroyed || mySession !== activeSessionId || state !== "listening") return;
        errorShown = true;
        options.onNotice(
          "Reached the 90-second voice limit. Review your text, send it, or tap the mic to continue."
        );
        stop(false);
      }, maxSessionMs);
    };

    rec.onaudiostart = () => {
      if (destroyed || rec !== instance || state === "idle" || state === "stopping") return;
      if (startupTimer !== null) {
        cancelTimer(startupTimer);
        startupTimer = null;
      }
      permission = "granted";
      state = "listening";
      audioReady = true;
      emitState();
    };

    rec.onspeechstart = () => {
      if (destroyed || rec !== instance || state === "idle" || state === "stopping") return;
      if (!audioReady || state !== "listening") {
        if (startupTimer !== null) {
          cancelTimer(startupTimer);
          startupTimer = null;
        }
        permission = "granted";
        state = "listening";
        audioReady = true;
        emitState();
      }
      resetSilenceWatchdog(activeSessionId);
    };

    rec.onresult = (event) => {
      if (destroyed || rec !== instance || cancelRequested || state === "idle") return;
      if (startupTimer !== null) {
        cancelTimer(startupTimer);
        startupTimer = null;
      }
      if (!audioReady || state === "starting") {
        permission = "granted";
        state = "listening";
        audioReady = true;
      }
      resetSilenceWatchdog(activeSessionId);

      const { finalText, interimText: liveInterim } = extractTranscriptFromEvent(
        event,
        finalSegments
      );
      committedFinal = finalText;
      lastInterim = liveInterim;
      interimText = liveInterim;
      emitState();

      const merged = mergeComposerTranscript(baseDraft, finalText, liveInterim);
      options.onTranscript(merged, liveInterim);
    };

    rec.onerror = (ev) => {
      if (destroyed || rec !== instance || state === "idle") return;
      const errorCode = ev?.error || "";
      if (errorCode === "not-allowed" || errorCode === "service-not-allowed") {
        permission = "denied";
      }

      const classified = classifySpeechError(errorCode);
      if (classified.shouldIgnore || cancelRequested || userStopped) {
        return;
      }

      errorShown = true;
      pendingRestart = null;
      clearAllTimers();
      options.onNotice(classified.message);

      if (classified.isFatal || classified.isSilence) {
        if (state === "starting") {
          // Fatal error before browser confirmed start: abort & release immediately
          detachAndDropInstance(true);
          resetToIdle();
          return;
        }
        try {
          state = "stopping";
          emitState();
          rec.stop();
        } catch {
          detachAndDropInstance(false);
          resetToIdle();
        }
      }
    };

    rec.onend = () => {
      if (destroyed || rec !== instance || state === "idle") return;
      clearAllTimers();

      const hadTranscript = Boolean(committedFinal.trim() || lastInterim.trim());
      if (!cancelRequested) {
        const finalMerged = mergeComposerTranscript(baseDraft, committedFinal, lastInterim);
        if (finalMerged) {
          options.onTranscript(finalMerged, "");
        }
      }

      const unexpectedEmptyStop =
        !cancelRequested && !userStopped && !errorShown && !hadTranscript;

      const queuedRestart = pendingRestart;
      pendingRestart = null;
      resetToIdle();

      if (queuedRestart && permission !== "denied") {
        // Immediate restart queued when user tapped mic while stopping
        start(queuedRestart);
        return;
      }

      if (unexpectedEmptyStop) {
        options.onNotice("Listening ended. Tap the mic to speak again or type your message.");
      }
    };
  }

  function ensureInstance(): BrowserSpeechRecognition | null {
    if (instance) {
      return instance;
    }
    const Ctor = getCtor();
    if (!Ctor) return null;
    const created = new Ctor();
    created.interimResults = true;
    created.continuous = true;
    created.maxAlternatives = 1;
    bindInstanceHandlers(created);
    instance = created;
    return created;
  }

  function checkPermission(): Promise<MicPermissionState> {
    if (destroyed) return Promise.resolve(permission);
    if (permissionCheckInFlight) return permissionCheckInFlight;

    const perms = getPerms();
    if (!perms) {
      return Promise.resolve(permission);
    }

    permissionCheckInFlight = perms
      .query({ name: "microphone" as PermissionName })
      .then((status) => {
        if (destroyed) return permission;
        if (permissionStatus && permissionStatus !== status) {
          permissionStatus.onchange = null;
        }
        permissionStatus = status;
        permission = normalizePermissionState(status.state);
        status.onchange = () => {
          if (destroyed) return;
          permission = normalizePermissionState(status.state);
          emitState();
        };
        emitState();
        return permission;
      })
      .catch(() => permission)
      .finally(() => {
        permissionCheckInFlight = null;
      });

    return permissionCheckInFlight;
  }

  function start(startOpts: SpeechStartOptions): boolean {
    if (destroyed) return false;

    // Duplicate click while starting or listening -> ignore safely (no duplicate session)
    if (state === "starting" || state === "listening") {
      return false;
    }

    // Clicked again while previous session is still releasing -> queue one immediate restart
    if (state === "stopping") {
      pendingRestart = startOpts;
      return false;
    }

    options.onNotice(null);

    const Ctor = getCtor();
    if (!Ctor) {
      options.onNotice(
        "Voice recognition is not supported in this browser. Try Chrome or Edge, or continue typing."
      );
      return false;
    }

    // Fast-fail if Permissions API already reported denial (avoids waiting for browser failure)
    if (permission === "denied") {
      options.onNotice(classifySpeechError("not-allowed").message);
      emitState();
      return false;
    }

    options.onBeforeStart?.();
    clearAllTimers();

    const rec = ensureInstance();
    if (!rec) {
      options.onNotice("Microphone unavailable in this browser. Please continue typing.");
      return false;
    }

    // Reuse existing instance settings; update lang only when changed
    if (rec.lang !== startOpts.lang) {
      rec.lang = startOpts.lang;
    }
    rec.interimResults = true;
    rec.continuous = true;
    rec.maxAlternatives = 1;

    activeSessionId += 1;
    const mySession = activeSessionId;
    baseDraft = startOpts.baseDraft;
    finalSegments = new Map();
    committedFinal = "";
    lastInterim = "";
    interimText = "";
    cancelRequested = false;
    userStopped = false;
    errorShown = false;
    pendingRestart = null;
    audioReady = false;
    state = "starting";
    emitState();

    // Prevent indefinite "Starting microphone..." UI if browser/driver hangs before onstart
    startupTimer = scheduleTimer(() => {
      if (destroyed || mySession !== activeSessionId || state !== "starting") return;
      errorShown = true;
      detachAndDropInstance(true);
      resetToIdle();
      options.onNotice(
        "Microphone took too long to start. Check your microphone and internet connection, or type your message."
      );
    }, startupTimeoutMs);

    try {
      rec.start();
      return true;
    } catch (err) {
      const errName = (err as { name?: string } | null)?.name || "";
      if (errName === "InvalidStateError") {
        // Stale browser recognizer state: tear down so next click starts cleanly
        detachAndDropInstance(true);
        resetToIdle();
        options.onNotice("Microphone was busy resetting. Please tap the mic once more.");
        return false;
      }
      if (errName === "NotAllowedError" || errName === "SecurityError") {
        permission = "denied";
        detachAndDropInstance(true);
        resetToIdle();
        options.onNotice(classifySpeechError("not-allowed").message);
        return false;
      }
      detachAndDropInstance(true);
      resetToIdle();
      options.onNotice("Could not start microphone listening. Please try again.");
      return false;
    }
  }

  function stop(preserveEditedInput = false): void {
    if (destroyed) return;
    pendingRestart = null;
    clearAllTimers();
    userStopped = true;

    if (preserveEditedInput) {
      lastInterim = "";
      committedFinal = "";
      cancelRequested = true;
    }

    if (state === "idle") return;

    const rec = instance;
    if (!rec) {
      resetToIdle();
      return;
    }

    // Cancelling during "starting" aborts immediately instead of waiting for onstart/onend.
    // Detach so a delayed browser `onend` from abort() can never affect a subsequent start().
    if (state === "starting") {
      activeSessionId += 1;
      detachAndDropInstance(true);
      resetToIdle();
      return;
    }

    state = "stopping";
    emitState();
    try {
      rec.stop();
    } catch {
      detachAndDropInstance(false);
      resetToIdle();
    }
  }

  function cancel(): void {
    if (destroyed) return;
    pendingRestart = null;
    clearAllTimers();
    cancelRequested = true;
    userStopped = true;
    activeSessionId += 1;
    finalSegments.clear();
    committedFinal = "";
    lastInterim = "";

    detachAndDropInstance(true);

    options.onTranscript(baseDraft, "");
    options.onNotice(null);
    resetToIdle();
  }

  function destroy(): void {
    if (destroyed) return;
    destroyed = true;
    pendingRestart = null;
    activeSessionId += 1;
    clearAllTimers();
    detachAndDropInstance(true);
    if (permissionStatus) {
      permissionStatus.onchange = null;
      permissionStatus = null;
    }
  }

  return {
    start,
    stop,
    cancel,
    checkPermission,
    getSnapshot: () => ({ state, audioReady, interimText, permission }),
    isActive: () => state === "starting" || state === "listening",
    destroy,
  };
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

export function pickVoiceForLanguage(langCode: LanguageCode): SpeechSynthesisVoice | null {
  if (!isSpeechSynthesisSupported()) return null;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return null;

  const target = toBcp47(langCode).toLowerCase(); // e.g., te-in, hi-in, en-in
  const shortCode = langCode.toLowerCase(); // te, hi, en

  return (
    voices.find((v) => v.lang.toLowerCase() === target) ||
    voices.find((v) => v.lang.toLowerCase().startsWith(shortCode)) ||
    voices.find((v) => v.lang.toLowerCase().startsWith("en-in")) ||
    voices.find((v) => v.lang.toLowerCase().startsWith("en")) ||
    voices[0] ||
    null
  );
}

// ============================================================================
// High-Accuracy MediaRecorder -> Backend Groq Whisper (whisper-large-v3) STT
// ============================================================================

export type VoiceRecorderState =
  | "idle"
  | "requesting_permission"
  | "recording"
  | "processing"
  | "transcribing"
  | "completed"
  | "error";

export const DEFAULT_MAX_RECORDING_SECONDS = 120;
export const DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const MIN_RECORDING_BLOB_BYTES = 256;

export interface AudioFormatChoice {
  mimeType: string;
  extension: string;
}

const PREFERRED_AUDIO_FORMATS: AudioFormatChoice[] = [
  { mimeType: "audio/webm;codecs=opus", extension: "webm" },
  { mimeType: "audio/webm", extension: "webm" },
  { mimeType: "audio/ogg;codecs=opus", extension: "ogg" },
  { mimeType: "audio/mp4", extension: "m4a" },
];

export function isMediaRecorderSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof MediaRecorder !== "undefined" &&
    typeof navigator !== "undefined" &&
    Boolean(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function")
  );
}

export function pickSupportedAudioFormat(
  isTypeSupported?: (mime: string) => boolean
): AudioFormatChoice {
  const checker =
    isTypeSupported ??
    (typeof MediaRecorder !== "undefined" && typeof MediaRecorder.isTypeSupported === "function"
      ? (m: string) => MediaRecorder.isTypeSupported(m)
      : () => false);

  for (const candidate of PREFERRED_AUDIO_FORMATS) {
    try {
      if (checker(candidate.mimeType)) {
        return candidate;
      }
    } catch {
      // Ignore browser quirks
    }
  }
  return { mimeType: "", extension: "webm" };
}

export function extensionFromMimeType(mimeType: string): string {
  const clean = (mimeType || "").split(";", 1)[0].trim().toLowerCase();
  if (clean.includes("ogg") || clean.includes("opus")) return "ogg";
  if (clean.includes("mp4") || clean.includes("m4a") || clean.includes("aac")) return "m4a";
  if (clean.includes("wav")) return "wav";
  if (clean.includes("mpeg") || clean.includes("mp3")) return "mp3";
  if (clean.includes("flac")) return "flac";
  return "webm";
}

export function formatRecordingDuration(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function classifyMediaError(err: unknown): string {
  const name = (err as { name?: string } | null)?.name || "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
    return "Microphone permission denied. Please allow microphone access in your browser settings and try again.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No microphone was found on this device. Connect a microphone or continue typing.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Your microphone is busy in another application. Close other audio apps and try again.";
  }
  if (name === "OverconstrainedError") {
    return "Your microphone does not support the requested audio settings. Please try again.";
  }
  return "Could not access the microphone. Check your browser settings or continue typing.";
}

export interface RecordedAudioResult {
  blob: Blob;
  mimeType: string;
  extension: string;
  durationSeconds: number;
}

export interface MediaRecorderSnapshot {
  state: VoiceRecorderState;
  durationSeconds: number;
  error: string | null;
}

export interface MediaRecorderControllerOptions {
  onStateChange: (snapshot: MediaRecorderSnapshot) => void;
  onAudioReady: (audio: RecordedAudioResult) => Promise<void>;
  onBeforeStart?: () => void;
  maxDurationSeconds?: number;
  maxUploadBytes?: number;
}

export interface MediaRecorderController {
  start: () => Promise<boolean>;
  stop: () => void;
  cancel: () => void;
  setStatus: (state: VoiceRecorderState, error?: string | null) => void;
  getSnapshot: () => MediaRecorderSnapshot;
  isBusy: () => boolean;
  destroy: () => void;
}

/**
 * Safe browser MediaRecorder controller for Groq Whisper transcription.
 *
 * - Requests microphone access ONLY when the user explicitly clicks the mic button.
 * - Releases every MediaStreamTrack immediately on Stop, Cancel, error, or unmount.
 * - Prevents overlapping recordings and duplicate uploads.
 * - Never saves audio to disk, localStorage, or logs.
 */
export function createMediaRecorderController(
  options: MediaRecorderControllerOptions
): MediaRecorderController {
  const maxDurationSeconds = options.maxDurationSeconds ?? DEFAULT_MAX_RECORDING_SECONDS;
  const maxUploadBytes = options.maxUploadBytes ?? DEFAULT_MAX_UPLOAD_BYTES;

  let destroyed = false;
  let state: VoiceRecorderState = "idle";
  let durationSeconds = 0;
  let error: string | null = null;

  let activeStream: MediaStream | null = null;
  let activeRecorder: MediaRecorder | null = null;
  let chunks: Blob[] = [];
  let startedAtMs = 0;
  let tickTimer: number | null = null;
  let resetTimer: number | null = null;
  let sessionId = 0;
  let cancelRequested = false;

  function emit(): void {
    if (destroyed) return;
    options.onStateChange({ state, durationSeconds, error });
  }

  function clearTimers(): void {
    if (tickTimer !== null) {
      window.clearInterval(tickTimer);
      tickTimer = null;
    }
    if (resetTimer !== null) {
      window.clearTimeout(resetTimer);
      resetTimer = null;
    }
  }

  function releaseStream(): void {
    if (activeStream) {
      try {
        activeStream.getTracks().forEach((track) => {
          try {
            track.stop();
          } catch {
            // ignore
          }
        });
      } catch {
        // ignore
      }
      activeStream = null;
    }
  }

  function setStatus(nextState: VoiceRecorderState, nextError: string | null = null): void {
    if (destroyed) return;
    if (resetTimer !== null) {
      window.clearTimeout(resetTimer);
      resetTimer = null;
    }
    state = nextState;
    error = nextError;
    emit();

    if (nextState === "completed") {
      resetTimer = window.setTimeout(() => {
        if (!destroyed && state === "completed") {
          state = "idle";
          durationSeconds = 0;
          error = null;
          emit();
        }
      }, 2200);
    }
  }

  function cleanupRecorder(shouldStop: boolean): void {
    const rec = activeRecorder;
    activeRecorder = null;
    if (rec) {
      rec.ondataavailable = null;
      rec.onerror = null;
      rec.onstop = null;
      if (shouldStop && rec.state !== "inactive") {
        try {
          rec.stop();
        } catch {
          // ignore
        }
      }
    }
    releaseStream();
  }

  async function start(): Promise<boolean> {
    if (destroyed) return false;
    if (
      state === "requesting_permission" ||
      state === "recording" ||
      state === "processing" ||
      state === "transcribing"
    ) {
      return false;
    }

    if (!isMediaRecorderSupported()) {
      setStatus(
        "error",
        "Audio recording is not supported in this browser. Try Chrome, Edge, or Firefox, or continue typing."
      );
      return false;
    }

    options.onBeforeStart?.();
    clearTimers();
    sessionId += 1;
    const mySession = sessionId;
    cancelRequested = false;
    chunks = [];
    durationSeconds = 0;
    error = null;
    state = "requesting_permission";
    emit();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
    } catch (err) {
      if (destroyed || mySession !== sessionId) return false;
      setStatus("error", classifyMediaError(err));
      return false;
    }

    // If cancelled or destroyed while the permission prompt was open, immediately release mic!
    if (destroyed || mySession !== sessionId || cancelRequested) {
      stream.getTracks().forEach((t) => {
        try {
          t.stop();
        } catch {
          // ignore
        }
      });
      return false;
    }

    activeStream = stream;
    const format = pickSupportedAudioFormat();
    let recorder: MediaRecorder;
    try {
      recorder = format.mimeType
        ? new MediaRecorder(stream, { mimeType: format.mimeType, audioBitsPerSecond: 64000 })
        : new MediaRecorder(stream);
    } catch {
      try {
        recorder = new MediaRecorder(stream);
      } catch {
        releaseStream();
        setStatus("error", "Could not initialize audio recording. Please try another browser or type.");
        return false;
      }
    }

    activeRecorder = recorder;
    startedAtMs = Date.now();

    recorder.ondataavailable = (ev: BlobEvent) => {
      if (destroyed || mySession !== sessionId || cancelRequested) return;
      if (ev.data && ev.data.size > 0) {
        chunks.push(ev.data);
      }
    };

    recorder.onerror = () => {
      if (destroyed || mySession !== sessionId) return;
      clearTimers();
      cleanupRecorder(false);
      chunks = [];
      setStatus("error", "An error occurred while recording audio. Please try again.");
    };

    recorder.onstop = () => {
      if (destroyed || mySession !== sessionId) return;
      clearTimers();
      const recordedChunks = chunks;
      chunks = [];
      const actualMime = recorder.mimeType || format.mimeType || "audio/webm";
      const ext = extensionFromMimeType(actualMime);
      const elapsedSec = Math.max(0, (Date.now() - startedAtMs) / 1000);
      cleanupRecorder(false);

      if (cancelRequested) {
        state = "idle";
        durationSeconds = 0;
        error = null;
        emit();
        return;
      }

      const blob = new Blob(recordedChunks, { type: actualMime });
      if (blob.size < MIN_RECORDING_BLOB_BYTES || elapsedSec < 0.25) {
        setStatus("error", "Recording was too short or empty. Speak clearly, then tap Stop.");
        return;
      }
      if (blob.size > maxUploadBytes) {
        setStatus(
          "error",
          `Recording exceeded the ${Math.round(maxUploadBytes / (1024 * 1024))} MB limit. Try a shorter message.`
        );
        return;
      }

      state = "processing";
      durationSeconds = elapsedSec;
      error = null;
      emit();

      void options.onAudioReady({
        blob,
        mimeType: actualMime,
        extension: ext,
        durationSeconds: elapsedSec,
      });
    };

    try {
      // Request periodic chunks every 250ms so Stop captures complete audio immediately
      recorder.start(250);
    } catch {
      cleanupRecorder(false);
      setStatus("error", "Could not start recording. Check your microphone and try again.");
      return false;
    }

    state = "recording";
    error = null;
    emit();

    tickTimer = window.setInterval(() => {
      if (destroyed || mySession !== sessionId || state !== "recording") return;
      const elapsed = Math.floor((Date.now() - startedAtMs) / 1000);
      durationSeconds = elapsed;
      emit();
      if (elapsed >= maxDurationSeconds) {
        stop();
      }
    }, 500);

    return true;
  }

  function stop(): void {
    if (destroyed) return;
    if (state === "requesting_permission") {
      cancel();
      return;
    }
    if (state !== "recording") return;

    clearTimers();
    state = "processing";
    emit();

    if (activeRecorder && activeRecorder.state !== "inactive") {
      try {
        activeRecorder.stop();
      } catch {
        cleanupRecorder(false);
        setStatus("error", "Could not finalize the recording. Please try again.");
      }
    } else {
      cleanupRecorder(false);
      setStatus("error", "Recording was empty. Please try again.");
    }
  }

  function cancel(): void {
    if (destroyed) return;
    cancelRequested = true;
    sessionId += 1;
    clearTimers();
    chunks = [];
    cleanupRecorder(true);
    state = "idle";
    durationSeconds = 0;
    error = null;
    emit();
  }

  function destroy(): void {
    if (destroyed) return;
    destroyed = true;
    cancelRequested = true;
    sessionId += 1;
    clearTimers();
    chunks = [];
    cleanupRecorder(true);
  }

  return {
    start,
    stop,
    cancel,
    setStatus,
    getSnapshot: () => ({ state, durationSeconds, error }),
    isBusy: () =>
      state === "requesting_permission" ||
      state === "recording" ||
      state === "processing" ||
      state === "transcribing",
    destroy,
  };
}
