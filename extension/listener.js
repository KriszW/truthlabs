import { Cutter } from "./cutter.js";

const SILENCE = 0.003; // The loudest sample of a piece that is not worth sending

/**
 * Writes down what is said in a tab that the user picks. The transcript exists only in this object.
 *
 * `transcribe` turns sound into text on the server. `onText` runs when there is more in `pieces`.
 * `onEnd` runs once, with an error if there was one.
 */
export class Listener {
  pieces = []; // { start, end, text }, with times in seconds since listening began
  #stream;
  #context;
  #cutter;
  #work = Promise.resolve();

  constructor({ transcribe, onText, onEnd }) {
    Object.assign(this, { transcribe, onText, onEnd });
  }

  /** Call this directly from a click: Chrome only shows its picker while it is handling one. */
  async start() {
    this.#stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: "browser" }, // Chrome does not offer sound alone.
      audio: true,
      monitorTypeSurfaces: "exclude",
      selfBrowserSurface: "exclude",
      surfaceSwitching: "exclude",
    });
    const [sound] = this.#stream.getAudioTracks();
    if (!sound) {
      this.#release();
      throw new Error("That has no sound. Pick a tab, and leave the switch for its audio on.");
    }
    // Only the sound is needed, so let go of the picture at once.
    this.#stream.getVideoTracks().forEach((track) => track.stop());
    sound.addEventListener("ended", () => this.stop());

    this.#context = new AudioContext({ sampleRate: 16_000 });
    await this.#context.audioWorklet.addModule("pcm-worklet.js");
    const tap = new AudioWorkletNode(this.#context, "pcm");
    this.#cutter = new Cutter((piece) => this.#send(piece));
    tap.port.onmessage = ({ data }) => this.#cutter?.push(data);
    this.#context.createMediaStreamSource(new MediaStream([sound])).connect(tap);
  }

  /** What was said in the last `seconds`, up to this moment. */
  async lastWords(seconds) {
    this.#cutter?.flush();
    await this.#work;
    const now = this.pieces.at(-1)?.end ?? 0;
    return this.pieces
      .filter((piece) => piece.end > now - seconds)
      .map((piece) => piece.text)
      .join(" ")
      .trim();
  }

  /** Stop listening. What was said until now is still written down. */
  stop(error) {
    if (!this.#cutter) return;
    if (!error) this.#cutter.flush();
    this.#cutter = null;
    this.#release();
    this.onEnd(error);
  }

  #release() {
    this.#stream.getTracks().forEach((track) => track.stop());
    this.#context?.close();
  }

  #send({ samples, peak, start, end }) {
    // One at a time, so that the pieces stay in order.
    this.#work = this.#work.then(async () => {
      if (this.failed) return;
      try {
        const text = peak > SILENCE ? await this.transcribe(samples.buffer) : "";
        this.pieces.push({ start, end, text });
        if (text) this.onText();
      } catch (error) {
        this.failed = true;
        this.stop(error);
      }
    });
  }
}
