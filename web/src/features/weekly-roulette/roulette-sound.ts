import { readPrefs } from "../../preferences";

export type RouletteAudioTier = "common" | "rare" | "epic" | "legendary";
export type RouletteAudio = {
  /** Call directly from the spin button's user gesture. */
  arm(): Promise<void>;
  start(): void;
  /** One call per actual card crossing; speed is optional, in the range 0..1. */
  tick(speed?: number): void;
  reveal(tier: RouletteAudioTier): void;
  stop(): void;
  dispose(): void;
};

// Original synthesized effects. No samples, game audio, global listeners,
// repeating tick clock or application imports. The reel owns tick timing.
const MASTER = 0.22;
const VOICE_BUDGET = 0.85;
const MAX_VOICES = 24;
const FLOOR = 0.0001;

const revealNotes: Record<RouletteAudioTier, readonly number[]> = {
  common: [392, 493.88, 587.33],
  rare: [440, 554.37, 659.25, 880],
  epic: [329.63, 493.88, 659.25, 830.61, 987.77, 1318.51],
  legendary: [261.63, 392, 523.25, 659.25, 783.99, 1046.5, 1318.51, 1567.98],
};

type Voice = {
  source: AudioScheduledSourceNode;
  gain: GainNode;
  extra: AudioNode[];
  peak: number;
  timer: ReturnType<typeof setTimeout> | null;
  done: boolean;
};

/** A component owns one lazy context and must dispose it on unmount. */
export function createRouletteAudio(): RouletteAudio {
  let context: AudioContext | null = null;
  let master: GainNode | null = null;
  let limiter: DynamicsCompressorNode | null = null;
  let noise: AudioBuffer | null = null;
  let arming: Promise<void> | null = null;
  let disposed = false;
  let spinning = false;
  let lastTick = -Infinity;
  let volume = -1;
  let guard: ReturnType<typeof setTimeout> | null = null;
  const voices = new Set<Voice>();

  function preferredVolume() {
    const prefs = readPrefs();
    return prefs.sound && Number.isFinite(prefs.volume)
      ? Math.min(1, Math.max(0, prefs.volume)) * MASTER
      : 0;
  }

  function cleanup(voice: Voice) {
    if (voice.done) return;
    voice.done = true;
    if (voice.timer !== null) clearTimeout(voice.timer);
    voice.source.onended = null;
    try {
      voice.source.stop();
    } catch {
      /* Already ended or never started. */
    }
    for (const node of [voice.source, ...voice.extra, voice.gain]) {
      try {
        node.disconnect();
      } catch {
        /* A partial graph is also disposable. */
      }
    }
    voices.delete(voice);
  }

  function silence(immediate = false) {
    for (const voice of [...voices]) {
      if (immediate || !context || context.state !== "running") {
        cleanup(voice);
        continue;
      }
      try {
        const now = context.currentTime;
        voice.gain.gain.cancelScheduledValues(now);
        voice.gain.gain.setTargetAtTime(FLOOR, now, 0.002);
        voice.source.stop(now + 0.012);
        if (voice.timer !== null) clearTimeout(voice.timer);
        voice.timer = setTimeout(() => cleanup(voice), 24);
      } catch {
        cleanup(voice);
      }
    }
  }

  function syncPreferences() {
    const next = preferredVolume();
    if (context && master && volume !== next) {
      try {
        master.gain.cancelScheduledValues(context.currentTime);
        master.gain.setTargetAtTime(next, context.currentTime, 0.008);
        volume = next;
      } catch {
        return false;
      }
    }
    if (!next) silence();
    return next > 0 && context?.state === "running";
  }

  function watchPreferences() {
    if (disposed || guard !== null || (!spinning && !voices.size)) return;
    // Only while a reel/sound is active: muting also silences a reveal tail.
    guard = setTimeout(() => {
      guard = null;
      if (disposed) return;
      syncPreferences();
      watchPreferences();
    }, 50);
  }

  function track(
    source: AudioScheduledSourceNode,
    gain: GainNode,
    extra: AudioNode[],
    peak: number,
    when: number,
    duration: number,
  ) {
    if (!context) return;
    const voice: Voice = {
      source,
      gain,
      extra,
      peak,
      timer: null,
      done: false,
    };
    voices.add(voice);
    source.onended = () => cleanup(voice);
    // Wall-clock fallback also disconnects scheduled notes if a tab suspends.
    voice.timer = setTimeout(
      () => cleanup(voice),
      Math.ceil((when - context.currentTime + duration) * 1000) + 100,
    );
    try {
      source.start(when);
      source.stop(when + duration);
    } catch {
      cleanup(voice);
    }
    watchPreferences();
  }

  function envelope(
    when: number,
    duration: number,
    requested: number,
    attack = 0.006,
  ) {
    if (!context || !master || voices.size >= MAX_VOICES) return null;
    const used = [...voices].reduce((total, voice) => total + voice.peak, 0);
    const peak = Math.min(requested, VOICE_BUDGET - used);
    if (peak < 0.008) return null;
    const gain = context.createGain();
    gain.gain.setValueAtTime(FLOOR, when);
    gain.gain.linearRampToValueAtTime(
      peak,
      when + Math.min(attack, duration / 3),
    );
    gain.gain.exponentialRampToValueAtTime(FLOOR, when + duration);
    gain.connect(master);
    return { gain, peak };
  }

  function tone(
    frequency: number,
    at: number,
    duration: number,
    peak: number,
    type: OscillatorType = "sine",
    glide?: number,
  ) {
    if (!context) return;
    const when = context.currentTime + 0.005 + at;
    const amp = envelope(when, duration, peak);
    if (!amp) return;
    let source: OscillatorNode | null = null;
    try {
      source = context.createOscillator();
      source.type = type;
      source.frequency.setValueAtTime(frequency, when);
      if (glide)
        source.frequency.exponentialRampToValueAtTime(glide, when + duration);
      source.connect(amp.gain);
      track(source, amp.gain, [], amp.peak, when, duration);
    } catch {
      source?.disconnect();
      amp.gain.disconnect();
    }
  }

  function breath(
    at: number,
    duration: number,
    peak: number,
    frequency: number,
    sweep?: number,
  ) {
    if (!context) return;
    const when = context.currentTime + 0.005 + at;
    const amp = envelope(when, duration, peak, 0.015);
    if (!amp) return;
    let source: AudioBufferSourceNode | null = null;
    let filter: BiquadFilterNode | null = null;
    try {
      if (!noise) {
        noise = context.createBuffer(
          1,
          Math.ceil(context.sampleRate * 0.45),
          context.sampleRate,
        );
        const data = noise.getChannelData(0);
        for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
      }
      source = context.createBufferSource();
      source.buffer = noise;
      filter = context.createBiquadFilter();
      filter.type = "bandpass";
      filter.Q.value = 0.8;
      filter.frequency.setValueAtTime(frequency, when);
      if (sweep)
        filter.frequency.exponentialRampToValueAtTime(sweep, when + duration);
      source.connect(filter).connect(amp.gain);
      track(source, amp.gain, [filter], amp.peak, when, duration);
    } catch {
      source?.disconnect();
      filter?.disconnect();
      amp.gain.disconnect();
    }
  }

  function playable() {
    return (
      !disposed && context !== null && master !== null && syncPreferences()
    );
  }

  const api: RouletteAudio = {
    arm() {
      if (disposed || !preferredVolume() || typeof window === "undefined")
        return Promise.resolve();
      // Supported browsers expose whether this really is a button gesture.
      if (navigator.userActivation && !navigator.userActivation.isActive)
        return Promise.resolve();
      if (arming) return arming;
      arming = (async () => {
        try {
          const Constructor =
            window.AudioContext ||
            (window as unknown as { webkitAudioContext?: typeof AudioContext })
              .webkitAudioContext;
          if (!Constructor) return;
          if (!context || context.state === "closed") {
            context = new Constructor();
            master = context.createGain();
            master.gain.value = 0;
            limiter = context.createDynamicsCompressor();
            limiter.threshold.value = -16;
            limiter.knee.value = 12;
            limiter.ratio.value = 12;
            limiter.attack.value = 0.003;
            limiter.release.value = 0.18;
            master.connect(limiter).connect(context.destination);
            volume = -1;
          }
          if (context.state === "suspended") await context.resume();
          if (!disposed) syncPreferences();
        } catch {
          // A denied gesture or unsupported graph must never break the reel.
          silence(true);
        }
      })().finally(() => {
        arming = null;
      });
      return arming;
    },
    start() {
      if (!playable()) return;
      silence(true);
      spinning = true;
      lastTick = -Infinity;
      try {
        tone(110, 0, 0.28, 0.17, "triangle", 220);
        tone(1320, 0.02, 0.24, 0.04, "sine", 1980);
        breath(0, 0.32, 0.15, 320, 1800);
        watchPreferences();
      } catch {
        silence(true);
      }
    },
    tick(speed = 1) {
      if (
        !spinning ||
        !playable() ||
        !context ||
        context.currentTime - lastTick < 0.018
      )
        return;
      const pace = Number.isFinite(speed) ? Math.min(1, Math.max(0, speed)) : 1;
      lastTick = context.currentTime;
      try {
        tone(
          650 + pace * 600,
          0,
          0.022 + (1 - pace) * 0.015,
          0.075,
          "triangle",
          300 + pace * 220,
        );
        breath(0, 0.012, 0.025, 1700 + pace * 1400);
      } catch {
        /* A missed tick never affects the visual crossing. */
      }
    },
    reveal(tier) {
      spinning = false;
      if (!playable() || !Object.hasOwn(revealNotes, tier)) return;
      silence(true);
      try {
        const rank = ["common", "rare", "epic", "legendary"].indexOf(tier);
        tone(
          110 - rank * 12,
          0,
          0.16 + rank * 0.04,
          0.15,
          "triangle",
          70 - rank * 5,
        );
        breath(0, 0.055 + rank * 0.015, 0.07, 700 + rank * 180);
        const notes = revealNotes[tier];
        notes.forEach((frequency, index) => {
          tone(
            frequency,
            0.035 + index * (0.045 + rank * 0.012),
            0.22 + rank * 0.2,
            rank < 2 ? 0.085 : 0.05,
            index % 2 ? "triangle" : "sine",
          );
        });
        if (rank >= 2) {
          const chord =
            rank === 3 ? [523.25, 659.25, 783.99] : [659.25, 830.61, 987.77];
          chord.forEach((frequency) =>
            tone(frequency, 0.22, rank === 3 ? 1.15 : 0.72, 0.025),
          );
        }
        if (rank === 3) tone(2093, 0.6, 0.7, 0.025);
      } catch {
        silence(true);
      }
    },
    stop() {
      spinning = false;
      if (guard !== null) clearTimeout(guard);
      guard = null;
      silence();
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      spinning = false;
      if (guard !== null) clearTimeout(guard);
      guard = null;
      silence(true);
      for (const node of [master, limiter]) {
        try {
          node?.disconnect();
        } catch {
          /* Already disconnected. */
        }
      }
      const closing = context;
      context = null;
      master = null;
      limiter = null;
      noise = null;
      try {
        void closing?.close().catch(() => {});
      } catch {
        /* Browser shutdown. */
      }
    },
  };
  return api;
}
