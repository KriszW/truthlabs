const BLOCKS_PER_SECOND = 10;

/**
 * Cuts a stream of 100 ms blocks of 16 kHz sound into pieces, without losing or repeating anything.
 *
 * It cuts in the first pause after 6 seconds, so that words stay whole. If there is no pause by 14
 * seconds, for example over music, it cuts at the quietest moment of the last 5 seconds.
 */
export class Cutter {
  static MIN = 6 * BLOCKS_PER_SECOND;
  static MAX = 14 * BLOCKS_PER_SECOND;
  static LOOK_BACK = 5 * BLOCKS_PER_SECOND;
  static PAUSE = 3;

  /** `emit` receives { samples, peak, start, end }, with times in seconds since the first block. */
  constructor(emit) {
    this.emit = emit;
    this.blocks = [];
    this.levels = [];
    this.start = 0;
  }

  push(block) {
    this.blocks.push(block);
    this.levels.push(Math.sqrt(block.reduce((sum, x) => sum + x * x, 0) / block.length));
    const count = this.blocks.length;
    if (count < Cutter.MIN) return;
    // A pause is quiet compared with the rest of the piece, so this also works at a low volume.
    const loud = this.levels.toSorted((a, b) => a - b)[Math.floor(count * 0.9)];
    if (this.levels.slice(-Cutter.PAUSE).every((level) => level <= loud * 0.08)) {
      this.cut(count - 1);
    } else if (count >= Cutter.MAX) {
      const from = count - Cutter.LOOK_BACK;
      const recent = this.levels.slice(from);
      this.cut(from + recent.indexOf(Math.min(...recent)) + 1);
    }
  }

  /** Emit what has been collected so far. */
  flush() {
    if (this.blocks.length) this.cut(this.blocks.length);
  }

  cut(count) {
    const size = this.blocks[0].length;
    const samples = new Int16Array(count * size);
    let peak = 0;
    this.blocks.splice(0, count).forEach((block, i) =>
      block.forEach((x, j) => {
        peak = Math.max(peak, Math.abs(x));
        samples[i * size + j] = Math.max(-1, Math.min(1, x)) * 32767;
      }),
    );
    this.levels.splice(0, count);
    const start = this.start / BLOCKS_PER_SECOND;
    this.start += count;
    this.emit({ samples, peak, start, end: this.start / BLOCKS_PER_SECOND });
  }
}
