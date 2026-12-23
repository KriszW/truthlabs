// Runs on the audio thread. Hands over the sound as mono blocks of 100 ms at 16 kHz.
const BLOCK = 1600;

class Pcm extends AudioWorkletProcessor {
  block = new Float32Array(BLOCK);
  used = 0;

  process([channels]) {
    for (let i = 0; i < (channels[0]?.length ?? 0); i++) {
      this.block[this.used++] = channels.reduce((sum, c) => sum + c[i], 0) / channels.length;
      if (this.used === BLOCK) {
        this.port.postMessage(this.block);
        this.block = new Float32Array(BLOCK);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor("pcm", Pcm);
