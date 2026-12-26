import assert from "node:assert/strict";
import {
  createSpeechRecognitionController,
  toBcp47,
  type BrowserSpeechRecognition,
  type PermissionStatusLike,
  type SpeechSnapshot,
} from "../src/utils/voice.ts";

class FakeRecognition implements BrowserSpeechRecognition {
  lang = "";
  interimResults = false;
  continuous = false;
  maxAlternatives = 1;
  onstart: (() => void) | null = null;
  onaudiostart: (() => void) | null = null;
  onspeechstart: (() => void) | null = null;
  onspeechend: (() => void) | null = null;
  onresult: BrowserSpeechRecognition["onresult"] = null;
  onerror: BrowserSpeechRecognition["onerror"] = null;
  onend: (() => void) | null = null;

  startCalls = 0;
  stopCalls = 0;
  abortCalls = 0;
  startThrow: Error | null = null;

  start(): void {
    this.startCalls += 1;
    if (this.startThrow) {
      throw this.startThrow;
    }
  }
  stop(): void {
    this.stopCalls += 1;
  }
  abort(): void {
    this.abortCalls += 1;
  }
}

class FakeTimers {
  private nextId = 1;
  private active = new Map<number, { fn: () => void; ms: number }>();

  setTimer = (fn: () => void, ms: number): number => {
    const id = this.nextId++;
    this.active.set(id, { fn, ms });
    return id;
  };
  clearTimer = (id: number): void => {
    this.active.delete(id);
  };
  count(): number {
    return this.active.size;
  }
  fireByMs(ms: number): void {
    for (const [id, entry] of Array.from(this.active.entries())) {
      if (entry.ms === ms) {
        this.active.delete(id);
        entry.fn();
      }
    }
  }
}

function makeHarness(opts?: {
  permissionState?: string;
  startupTimeoutMs?: number;
  silenceTimeoutMs?: number;
  maxSessionMs?: number;
}) {
  const instances: FakeRecognition[] = [];
  const states: SpeechSnapshot[] = [];
  const transcripts: Array<{ merged: string; interim: string }> = [];
  const notices: Array<string | null> = [];
  const timers = new FakeTimers();
  let beforeStartCalls = 0;
  const permStatus: PermissionStatusLike = {
    state: opts?.permissionState ?? "prompt",
    onchange: null,
  };

  function MockCtor() {
    const inst = new FakeRecognition();
    instances.push(inst);
    return inst;
  }

  const controller = createSpeechRecognitionController({
    onBeforeStart: () => {
      beforeStartCalls += 1;
    },
    onStateChange: (s) => states.push(s),
    onTranscript: (merged, interim) => transcripts.push({ merged, interim }),
    onNotice: (msg) => notices.push(msg),
    startupTimeoutMs: opts?.startupTimeoutMs ?? 8000,
    silenceTimeoutMs: opts?.silenceTimeoutMs ?? 15000,
    maxSessionMs: opts?.maxSessionMs ?? 90000,
    getConstructor: () => MockCtor as unknown as new () => BrowserSpeechRecognition,
    getPermissions: () => ({
      query: async () => permStatus,
    }),
    setTimer: timers.setTimer,
    clearTimer: timers.clearTimer,
  });

  return {
    controller,
    instances,
    states,
    transcripts,
    notices,
    timers,
    permStatus,
    getBeforeStartCalls: () => beforeStartCalls,
  };
}

// 1. Immediate starting state -> onstart -> onaudiostart (accurate readiness)
{
  const h = makeHarness();
  assert.equal(h.controller.start({ lang: toBcp47("en"), baseDraft: "" }), true);
  assert.equal(h.instances.length, 1);
  assert.equal(h.instances[0].startCalls, 1);
  assert.equal(h.instances[0].lang, "en-IN");
  assert.equal(h.instances[0].interimResults, true);
  assert.equal(h.instances[0].continuous, true);
  assert.equal(h.getBeforeStartCalls(), 1);

  // Immediately after click: state is "starting", NOT falsely "listening" or audioReady
  assert.equal(h.controller.getSnapshot().state, "starting");
  assert.equal(h.controller.getSnapshot().audioReady, false);

  // Browser confirms start
  h.instances[0].onstart?.();
  assert.equal(h.controller.getSnapshot().state, "listening");
  assert.equal(h.controller.getSnapshot().audioReady, false);
  assert.equal(h.controller.getSnapshot().permission, "granted");

  // Browser confirms audio hardware stream is live
  h.instances[0].onaudiostart?.();
  assert.equal(h.controller.getSnapshot().state, "listening");
  assert.equal(h.controller.getSnapshot().audioReady, true);

  h.controller.destroy();
}

// 2. Single instance reuse across multiple sessions & Telugu/Hindi/English switching
{
  const h = makeHarness();
  h.controller.start({ lang: toBcp47("en"), baseDraft: "" });
  const inst = h.instances[0];
  inst.onstart?.();
  inst.onaudiostart?.();
  inst.onresult?.({
    resultIndex: 0,
    results: [{ isFinal: true, length: 1, 0: { transcript: "find dosa" } }],
  });
  h.controller.stop();
  assert.equal(h.controller.getSnapshot().state, "stopping");
  inst.onend?.();
  assert.equal(h.controller.getSnapshot().state, "idle");

  // Second session switches to Telugu — MUST reuse the exact same SpeechRecognition instance!
  assert.equal(h.controller.start({ lang: toBcp47("te"), baseDraft: "హలో" }), true);
  assert.equal(h.instances.length, 1);
  assert.equal(inst.startCalls, 2);
  assert.equal(inst.lang, "te-IN");
  inst.onstart?.();
  inst.onresult?.({
    resultIndex: 0,
    results: [{ isFinal: false, length: 1, 0: { transcript: "వెజ్ ఫుడ్ చూపించు" } }],
  });
  assert.equal(h.transcripts.at(-1)?.merged, "హలో వెజ్ ఫుడ్ చూపించు");
  h.controller.stop();
  inst.onend?.();

  // Third session switches to Hindi — still same instance!
  assert.equal(h.controller.start({ lang: toBcp47("hi"), baseDraft: "" }), true);
  assert.equal(h.instances.length, 1);
  assert.equal(inst.startCalls, 3);
  assert.equal(inst.lang, "hi-IN");
  h.controller.destroy();
}

// 3. Repeated mic clicks while starting or listening never spawn duplicate sessions
{
  const h = makeHarness();
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), true);
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), false);
  assert.equal(h.instances.length, 1);
  assert.equal(h.instances[0].startCalls, 1);

  h.instances[0].onstart?.();
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), false);
  assert.equal(h.instances[0].startCalls, 1);

  // Rapid restart clicked while stopping queues one clean restart in onend
  h.controller.stop();
  assert.equal(h.controller.getSnapshot().state, "stopping");
  assert.equal(h.controller.start({ lang: "hi-IN", baseDraft: "hi" }), false);
  h.instances[0].onend?.();
  assert.equal(h.instances[0].startCalls, 2);
  assert.equal(h.instances[0].lang, "hi-IN");
  assert.equal(h.controller.getSnapshot().state, "starting");

  h.controller.destroy();
}

// 4. Cached denied permission fast-fails immediately without calling recognition.start()
{
  const h = makeHarness({ permissionState: "denied" });
  const perm = await h.controller.checkPermission();
  assert.equal(perm, "denied");
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), false);
  assert.equal(h.instances.length, 0);
  assert.match(h.notices.at(-1) || "", /permission denied/i);

  // Permission later changed to granted in browser settings -> recovers cleanly
  h.permStatus.state = "granted";
  h.permStatus.onchange?.();
  assert.equal(h.controller.getSnapshot().permission, "granted");
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), true);
  assert.equal(h.instances.length, 1);
  h.controller.destroy();
}

// 5. Permission denial via onerror updates cache and releases session cleanly
{
  const h = makeHarness();
  h.controller.start({ lang: "en-IN", baseDraft: "" });
  const inst = h.instances[0];
  inst.onerror?.({ error: "not-allowed" });
  assert.equal(h.controller.getSnapshot().state, "idle");
  assert.equal(h.controller.getSnapshot().permission, "denied");
  assert.match(h.notices.at(-1) || "", /permission denied/i);
  assert.equal(inst.abortCalls, 1);
  assert.equal(h.timers.count(), 0);
  h.controller.destroy();
}

// 6. Synchronous start() errors (InvalidStateError, NotAllowedError) recover cleanly
{
  const h = makeHarness();
  function ErrCtor() {
    const inst = new FakeRecognition();
    inst.startThrow = Object.assign(new Error("already started"), { name: "InvalidStateError" });
    return inst;
  }
  const ctrl = createSpeechRecognitionController({
    onStateChange: (s) => h.states.push(s),
    onTranscript: (m, i) => h.transcripts.push({ merged: m, interim: i }),
    onNotice: (msg) => h.notices.push(msg),
    getConstructor: () => ErrCtor as unknown as new () => BrowserSpeechRecognition,
    getPermissions: () => null,
    setTimer: h.timers.setTimer,
    clearTimer: h.timers.clearTimer,
  });
  assert.equal(ctrl.start({ lang: "en-IN", baseDraft: "" }), false);
  assert.equal(ctrl.getSnapshot().state, "idle");
  assert.equal(h.timers.count(), 0);
  assert.match(h.notices.at(-1) || "", /busy resetting/i);
  ctrl.destroy();
}

// 7. Startup timeout watchdog prevents stuck "Starting microphone..." state
{
  const h = makeHarness({ startupTimeoutMs: 5000 });
  h.controller.start({ lang: "en-IN", baseDraft: "" });
  const inst = h.instances[0];
  assert.equal(h.controller.getSnapshot().state, "starting");
  h.timers.fireByMs(5000);
  assert.equal(h.controller.getSnapshot().state, "idle");
  assert.equal(inst.abortCalls, 1);
  assert.equal(inst.onstart, null);
  assert.match(h.notices.at(-1) || "", /too long to start/i);
  h.controller.destroy();
}

// 8. Stop while "starting" aborts & detaches so late onend cannot corrupt a fresh start
{
  const h = makeHarness();
  h.controller.start({ lang: "en-IN", baseDraft: "" });
  const staleInst = h.instances[0];
  h.controller.stop();
  assert.equal(h.controller.getSnapshot().state, "idle");
  assert.equal(staleInst.abortCalls, 1);
  assert.equal(staleInst.onend, null);

  // Immediately start a new session -> creates fresh instance safely
  assert.equal(h.controller.start({ lang: "te-IN", baseDraft: "" }), true);
  assert.equal(h.instances.length, 2);
  staleInst.onend?.(); // Must be ignored completely
  assert.equal(h.controller.getSnapshot().state, "starting");
  h.controller.destroy();
}

// 9. Cancel restores baseDraft and clears timers
{
  const h = makeHarness();
  h.controller.start({ lang: "en-IN", baseDraft: "original draft" });
  const inst = h.instances[0];
  inst.onstart?.();
  inst.onresult?.({
    resultIndex: 0,
    results: [{ isFinal: false, length: 1, 0: { transcript: "add biryani" } }],
  });
  h.controller.cancel();
  assert.equal(h.controller.getSnapshot().state, "idle");
  assert.equal(h.transcripts.at(-1)?.merged, "original draft");
  assert.equal(h.timers.count(), 0);
  h.controller.destroy();
}

// 10. Manual edit protection (stop(true)) does not overwrite user edits on onend
{
  const h = makeHarness();
  h.controller.start({ lang: "en-IN", baseDraft: "" });
  const inst = h.instances[0];
  inst.onstart?.();
  inst.onresult?.({
    resultIndex: 0,
    results: [{ isFinal: false, length: 1, 0: { transcript: "old speech" } }],
  });
  const countBefore = h.transcripts.length;
  h.controller.stop(true);
  inst.onend?.();
  assert.equal(h.transcripts.length, countBefore);
  assert.equal(h.controller.getSnapshot().state, "idle");
  h.controller.destroy();
}

// 11. Destroy removes all handlers, unhooks permission listener, ignores stale events
{
  const h = makeHarness({ permissionState: "prompt" });
  await h.controller.checkPermission();
  assert.notEqual(h.permStatus.onchange, null);

  h.controller.start({ lang: "en-IN", baseDraft: "" });
  const inst = h.instances[0];
  inst.onstart?.();
  const statesBefore = h.states.length;

  h.controller.destroy();
  assert.equal(h.timers.count(), 0);
  assert.equal(h.permStatus.onchange, null);
  assert.equal(inst.onstart, null);
  assert.equal(inst.onaudiostart, null);
  assert.equal(inst.onspeechstart, null);
  assert.equal(inst.onresult, null);
  assert.equal(inst.onerror, null);
  assert.equal(inst.onend, null);
  assert.equal(inst.abortCalls, 1);

  // Subsequent start() after destroy returns false
  assert.equal(h.controller.start({ lang: "en-IN", baseDraft: "" }), false);
  assert.equal(h.states.length, statesBefore);
}

// 12. audio-capture / network / no-speech error handling
{
  for (const [code, pattern] of [
    ["audio-capture", /unavailable/i],
    ["network", /network/i],
    ["no-speech", /No speech detected/i],
  ] as const) {
    const h = makeHarness();
    h.controller.start({ lang: "en-IN", baseDraft: "" });
    const inst = h.instances[0];
    inst.onerror?.({ error: code });
    assert.equal(h.controller.getSnapshot().state, "idle");
    assert.match(h.notices.at(-1) || "", pattern);
    h.controller.destroy();
  }
}

console.log("ALL 12 VOICE CONTROLLER TESTS PASSED!");
