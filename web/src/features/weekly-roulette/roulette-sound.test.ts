import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  createRouletteAudio,
  type RouletteAudio,
  type RouletteAudioTier,
} from "./roulette-sound";

const prefs = vi.hoisted(() => ({ sound: true, volume: 1 }));
vi.mock("../../preferences", () => ({ readPrefs: () => prefs }));

class Parameter {
  value = 0;
  events: { kind: string; value: number; time: number }[] = [];
  setValueAtTime(value: number, time: number) {
    this.events.push({ kind: "set", value, time });
    return this;
  }
  linearRampToValueAtTime(value: number, time: number) {
    this.events.push({ kind: "linear", value, time });
    return this;
  }
  exponentialRampToValueAtTime(value: number, time: number) {
    this.events.push({ kind: "exponential", value, time });
    return this;
  }
  setTargetAtTime(value: number, time: number) {
    this.events.push({ kind: "target", value, time });
    return this;
  }
  cancelScheduledValues() {
    return this;
  }
}
class Node {
  disconnected = false;
  connections: Node[] = [];
  connect(node: Node) {
    this.connections.push(node);
    return node;
  }
  disconnect() {
    this.disconnected = true;
  }
}
class Gain extends Node {
  gain = new Parameter();
}
class Source extends Node {
  onended: (() => void) | null = null;
  starts: number[] = [];
  stops: number[] = [];
  start(when = 0) {
    this.starts.push(when);
  }
  stop(when = 0) {
    this.stops.push(when);
  }
}
class Oscillator extends Source {
  frequency = new Parameter();
  type = "sine";
}
class BufferSource extends Source {
  buffer: unknown = null;
}
class Filter extends Node {
  type = "lowpass";
  frequency = new Parameter();
  Q = new Parameter();
}
class Compressor extends Node {
  threshold = new Parameter();
  knee = new Parameter();
  ratio = new Parameter();
  attack = new Parameter();
  release = new Parameter();
}
class FakeContext {
  static instances: FakeContext[] = [];
  static denyResume = false;
  currentTime = 0;
  sampleRate = 8000;
  state = "suspended";
  destination = new Node();
  gains: Gain[] = [];
  oscillators: Oscillator[] = [];
  buffers: BufferSource[] = [];
  filters: Filter[] = [];
  compressors: Compressor[] = [];
  sampleBuffers: Float32Array[] = [];
  resume = vi.fn(async () => {
    if (FakeContext.denyResume)
      throw new DOMException("Denied", "NotAllowedError");
    this.state = "running";
  });
  close = vi.fn(async () => {
    this.state = "closed";
  });
  constructor() {
    FakeContext.instances.push(this);
  }
  createGain() {
    const gain = new Gain();
    this.gains.push(gain);
    return gain;
  }
  createOscillator() {
    const node = new Oscillator();
    this.oscillators.push(node);
    return node;
  }
  createBufferSource() {
    const node = new BufferSource();
    this.buffers.push(node);
    return node;
  }
  createBiquadFilter() {
    const node = new Filter();
    this.filters.push(node);
    return node;
  }
  createDynamicsCompressor() {
    const node = new Compressor();
    this.compressors.push(node);
    return node;
  }
  createBuffer(_channels: number, size: number) {
    const data = new Float32Array(size);
    this.sampleBuffers.push(data);
    return { getChannelData: () => data };
  }
}

const controllers: RouletteAudio[] = [];
const instance = () => FakeContext.instances.at(-1)!;
const sources = (context = instance()) => [
  ...context.oscillators,
  ...context.buffers,
];
function audio() {
  const controller = createRouletteAudio();
  controllers.push(controller);
  return controller;
}

beforeEach(() => {
  vi.useFakeTimers();
  prefs.sound = true;
  prefs.volume = 1;
  FakeContext.instances = [];
  FakeContext.denyResume = false;
  vi.stubGlobal("AudioContext", FakeContext);
});
afterEach(() => {
  controllers.splice(0).forEach((controller) => controller.dispose());
  Reflect.deleteProperty(navigator, "userActivation");
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("creates no context, nodes, timers or autoplay until explicitly armed", () => {
  const sound = audio();
  sound.start();
  sound.tick();
  sound.reveal("legendary");
  sound.stop();
  expect(FakeContext.instances).toHaveLength(0);
  expect(vi.getTimerCount()).toBe(0);
});

it("muted and zero-volume gestures create no audio resources", async () => {
  const sound = audio();
  prefs.sound = false;
  await sound.arm();
  sound.start();
  sound.tick();
  sound.reveal("rare");
  prefs.sound = true;
  prefs.volume = 0;
  await sound.arm();
  sound.start();
  expect(FakeContext.instances).toHaveLength(0);
  expect(vi.getTimerCount()).toBe(0);
  prefs.volume = 0.5;
  await sound.arm();
  expect(FakeContext.instances).toHaveLength(1);
});

it("rejects non-gesture arming when the browser exposes user activation", async () => {
  Object.defineProperty(navigator, "userActivation", {
    configurable: true,
    value: { isActive: false },
  });
  await audio().arm();
  expect(FakeContext.instances).toHaveLength(0);
});

it("reuses one context across concurrent arming and subsequent spins", async () => {
  const sound = audio();
  await Promise.all([sound.arm(), sound.arm()]);
  const context = instance();
  await sound.arm();
  sound.start();
  sound.stop();
  sound.start();
  expect(FakeContext.instances).toHaveLength(1);
  expect(context.resume).toHaveBeenCalledOnce();
  expect(context.gains[0].connections[0]).toBe(context.compressors[0]);
  expect(context.compressors[0].ratio.value).toBe(12);
});

it("makes ticks only for supplied crossings, de-duplicates bursts and changes timbre as the reel slows", async () => {
  const sound = audio();
  await sound.arm();
  sound.start();
  const context = instance(),
    baseline = context.oscillators.length;
  sound.tick(1);
  sound.tick(1); // same crossing timestamp must not stack
  expect(context.oscillators).toHaveLength(baseline + 1);
  expect(context.oscillators.at(-1)?.frequency.events[0].value).toBe(1250);
  context.currentTime = 0.2;
  sound.tick(0);
  expect(context.oscillators).toHaveLength(baseline + 2);
  expect(context.oscillators.at(-1)?.frequency.events[0].value).toBe(650);
  // Preference watching never synthesizes extra ticks itself.
  vi.advanceTimersByTime(75);
  expect(context.oscillators).toHaveLength(baseline + 2);
  expect(context.sampleBuffers).toHaveLength(1);
});

it("each reveal tier has its own harmonic signature and increasingly long shimmer", async () => {
  const signatures: number[][] = [],
    tails: number[] = [],
    voiceCounts: number[] = [];
  for (const tier of [
    "common",
    "rare",
    "epic",
    "legendary",
  ] as RouletteAudioTier[]) {
    const sound = audio();
    await sound.arm();
    sound.reveal(tier);
    const context = instance();
    signatures.push(
      context.oscillators.map((note) => note.frequency.events[0].value),
    );
    tails.push(Math.max(...sources(context).flatMap((note) => note.stops)));
    voiceCounts.push(sources(context).length);
    sound.dispose();
  }
  expect(new Set(signatures.map((notes) => notes.join(","))).size).toBe(4);
  expect(voiceCounts).toEqual([5, 6, 11, 14]);
  expect(tails).toEqual([...tails].sort((a, b) => a - b));
  expect(signatures[3]).toContain(2093);
  expect(tails[3]).toBeLessThan(1.6);
});

it("limits aggregate voice amplitude before the master gain and compressor", async () => {
  const sound = audio();
  await sound.arm();
  sound.start();
  for (let crossing = 0; crossing < 100; crossing++) {
    instance().currentTime = crossing * 0.02;
    sound.tick(crossing / 100);
  }
  const context = instance();
  expect(sources(context).length).toBeLessThanOrEqual(24);
  const peaks = context.gains
    .slice(1)
    .map((gain) =>
      Math.max(
        ...gain.gain.events
          .filter((e) => e.kind === "linear")
          .map((e) => e.value),
        0,
      ),
    );
  expect(peaks.reduce((sum, peak) => sum + peak, 0)).toBeLessThanOrEqual(0.851);
  const masterTargets = context.gains[0].gain.events.filter(
    (e) => e.kind === "target",
  );
  expect(masterTargets.every((event) => event.value <= 0.22)).toBe(true);
  expect(peaks.reduce((sum, peak) => sum + peak, 0) * 0.22).toBeLessThan(0.19);
});

it("adopts volume and mute changes during the spin without replacing the context", async () => {
  const sound = audio();
  await sound.arm();
  sound.start();
  const context = instance(),
    master = context.gains[0].gain;
  prefs.volume = 0.2;
  vi.advanceTimersByTime(50);
  expect(master.events.at(-1)?.value).toBeCloseTo(0.044);
  prefs.sound = false;
  vi.advanceTimersByTime(75);
  const count = sources(context).length;
  sound.tick();
  sound.reveal("epic");
  expect(sources(context)).toHaveLength(count);
  expect(master.events.at(-1)?.value).toBe(0);
  expect(sources(context).every((node) => node.disconnected)).toBe(true);
  prefs.sound = true;
  prefs.volume = 0.5;
  sound.start();
  expect(FakeContext.instances).toHaveLength(1);
  expect(master.events.at(-1)?.value).toBeCloseTo(0.11);
});

it("muting a long reveal cancels its scheduled notes and leaves no running guard", async () => {
  const sound = audio();
  await sound.arm();
  sound.reveal("legendary");
  prefs.sound = false;
  vi.advanceTimersByTime(125);
  expect(
    sources().every((node) => node.disconnected && node.onended === null),
  ).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
});

it("stop cancels every future note and dispose is repeatable with no later resurrection", async () => {
  const sound = audio();
  await sound.arm();
  sound.reveal("legendary");
  const context = instance();
  sound.stop();
  vi.advanceTimersByTime(25);
  expect(sources(context).every((node) => node.disconnected)).toBe(true);
  expect(context.filters.every((node) => node.disconnected)).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
  sound.dispose();
  sound.dispose();
  await sound.arm();
  sound.start();
  sound.tick();
  sound.reveal("common");
  expect(context.close).toHaveBeenCalledOnce();
  expect(FakeContext.instances).toHaveLength(1);
  expect(context.gains.every((node) => node.disconnected)).toBe(true);
});

it("a refused audio resume is swallowed and can be retried by another gesture", async () => {
  FakeContext.denyResume = true;
  const sound = audio();
  await expect(sound.arm()).resolves.toBeUndefined();
  sound.start();
  sound.tick();
  sound.reveal("legendary");
  expect(sources()).toHaveLength(0);
  FakeContext.denyResume = false;
  await sound.arm();
  sound.start();
  expect(FakeContext.instances).toHaveLength(1);
  expect(sources().length).toBeGreaterThan(0);
});

it("unsupported and failed AudioContext constructors never break the reel", async () => {
  vi.stubGlobal("AudioContext", undefined);
  const unsupported = audio();
  await expect(unsupported.arm()).resolves.toBeUndefined();
  expect(() => {
    unsupported.start();
    unsupported.tick();
    unsupported.reveal("rare");
    unsupported.stop();
    unsupported.dispose();
  }).not.toThrow();
  vi.stubGlobal(
    "AudioContext",
    class {
      constructor() {
        throw new Error("Unavailable audio device");
      }
    },
  );
  await expect(audio().arm()).resolves.toBeUndefined();
});
