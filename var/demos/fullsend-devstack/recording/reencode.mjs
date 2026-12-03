// Re-encode a recorded clip from its frames: node reencode.mjs <clip dir>
// Uses frames.txt and segments.json ({segments, end}); writes <clip dir>.mp4.
import fs from 'fs';
import path from 'path';
import { encode } from './lib.mjs';
const dir = path.resolve(process.argv[2]);
const saved = JSON.parse(fs.readFileSync(path.join(dir, 'segments.json'), 'utf8'));
const { segments, end } = Array.isArray(saved) ? { segments: saved, end: Number(process.env.END) } : saved;
if (!end) { console.error('segments.json has no end time; set END=<epoch seconds>'); process.exit(2); }
console.log(await encode({ name: path.basename(dir), dir, segments, end }));
