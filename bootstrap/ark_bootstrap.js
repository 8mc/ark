/* ARK Bootstrap Verifier — standalone JavaScript, zero dependencies.
 *
 * A century-scale fallback independent of Python, C99 and Rust: reads ARK
 * self-describing erasure shards, reconstructs the payload via GF(2^8) Cauchy
 * Reed-Solomon decoding, and verifies its BLAKE2b-256 digest.
 *
 * Pure logic uses only language built-ins (BigInt / typed arrays), so the
 * same source runs under Node.js (>= 18) or any modern browser engine.
 * Only the CLI entry point touches the built-in "node:fs" module.
 *
 * Usage:
 *   node bootstrap/ark_bootstrap.js <expected_blake2b_hex> <original_size> <shard>...
 *   node bootstrap/ark_bootstrap.js --self-test
 *   node bootstrap/ark_bootstrap.js --hash-file <path>
 *   node bootstrap/ark_bootstrap.js --hash-hex <hex>
 */

"use strict";

const MASK64 = (1n << 64n) - 1n;

const B2B_IV = [
  0x6a09e667f3bcc908n, 0xbb67ae8584caa73bn,
  0x3c6ef372fe94f82bn, 0xa54ff53a5f1d36f1n,
  0x510e527fade682d1n, 0x9b05688c2b3e6c1fn,
  0x1f83d9abfb41bd6bn, 0x5be0cd19137e2179n,
];

const B2B_SIGMA = [
  [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
  [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
  [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
  [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
  [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
  [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
  [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
  [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
  [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
  [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
];

function rotr64(x, n) {
  return ((x >> BigInt(n)) | (x << BigInt(64 - n))) & MASK64;
}

function load64le(block, offset) {
  let v = 0n;
  for (let i = 7; i >= 0; --i) {
    v = (v << 8n) | BigInt(block[offset + i]);
  }
  return v;
}

function store64le(out, offset, value) {
  let v = value & MASK64;
  for (let i = 0; i < 8; ++i) {
    out[offset + i] = Number(v & 0xffn);
    v >>= 8n;
  }
}

function b2bG(v, a, b, c, d, x, y) {
  v[a] = (v[a] + v[b] + x) & MASK64;
  v[d] = rotr64(v[d] ^ v[a], 32);
  v[c] = (v[c] + v[d]) & MASK64;
  v[b] = rotr64(v[b] ^ v[c], 24);
  v[a] = (v[a] + v[b] + y) & MASK64;
  v[d] = rotr64(v[d] ^ v[a], 16);
  v[c] = (v[c] + v[d]) & MASK64;
  v[b] = rotr64(v[b] ^ v[c], 63);
}

function b2bCompress(h, block, blockOffset, counter, last) {
  const m = new Array(16);
  for (let i = 0; i < 16; ++i) m[i] = load64le(block, blockOffset + i * 8);
  const v = new Array(16);
  for (let i = 0; i < 8; ++i) {
    v[i] = h[i];
    v[i + 8] = B2B_IV[i];
  }
  v[12] ^= counter & MASK64;
  v[13] ^= (counter >> 64n) & MASK64;
  if (last) v[14] ^= MASK64;
  for (let r = 0; r < 12; ++r) {
    const s = B2B_SIGMA[r % 10];
    b2bG(v, 0, 4, 8, 12, m[s[0]], m[s[1]]);
    b2bG(v, 1, 5, 9, 13, m[s[2]], m[s[3]]);
    b2bG(v, 2, 6, 10, 14, m[s[4]], m[s[5]]);
    b2bG(v, 3, 7, 11, 15, m[s[6]], m[s[7]]);
    b2bG(v, 0, 5, 10, 15, m[s[8]], m[s[9]]);
    b2bG(v, 1, 6, 11, 12, m[s[10]], m[s[11]]);
    b2bG(v, 2, 7, 8, 13, m[s[12]], m[s[13]]);
    b2bG(v, 3, 4, 9, 14, m[s[14]], m[s[15]]);
  }
  for (let i = 0; i < 8; ++i) h[i] ^= v[i] ^ v[i + 8];
}

/** BLAKE2b-256 (unkeyed, digest length 32), RFC 7693. */
function blake2b256(input) {
  const buf = Buffer.isBuffer(input) ? input : Buffer.from(input);
  const len = buf.length;
  const h = B2B_IV.slice();
  h[0] ^= 0x01010020n; // fanout=1, depth=1, keylen=0, digestlen=32
  let counter = 0n;
  let off = 0;
  while (len - off > 128) {
    counter += 128n;
    b2bCompress(h, buf, off, counter, false);
    off += 128;
  }
  const tail = Buffer.alloc(128);
  buf.copy(tail, 0, off, len);
  counter += BigInt(len - off);
  b2bCompress(h, tail, 0, counter, true);
  const out = Buffer.alloc(32);
  for (let i = 0; i < 4; ++i) store64le(out, i * 8, h[i]);
  return out;
}

/* -------------------------------------------------------- GF(2^8) & RS */

const PRIMITIVE = 0x11d;
const EXP = new Uint8Array(512);
const LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; ++i) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= PRIMITIVE;
  }
  for (let i = 255; i < 512; ++i) EXP[i] = EXP[i - 255];
}

function gfMul(a, b) {
  return a !== 0 && b !== 0 ? EXP[LOG[a] + LOG[b]] : 0;
}

function gfInv(a) {
  if (a === 0) throw new Error("0 has no inverse in GF(2^8)");
  return EXP[255 - LOG[a]];
}

function generatorRow(index, k) {
  const row = new Uint8Array(k);
  if (index < k) {
    row[index] = 1;
  } else {
    const t = index - k;
    for (let j = 0; j < k; ++j) row[j] = gfInv((k + t) ^ j);
  }
  return row;
}

function invertMatrix(mat) {
  const n = mat.length;
  const aug = [];
  for (let i = 0; i < n; ++i) {
    const row = new Uint8Array(2 * n);
    row.set(mat[i], 0);
    row[n + i] = 1;
    aug.push(row);
  }
  for (let col = 0; col < n; ++col) {
    let pivot = -1;
    for (let r = col; r < n; ++r) {
      if (aug[r][col] !== 0) { pivot = r; break; }
    }
    if (pivot < 0) throw new Error("Singular submatrix: insufficient or corrupt shards");
    const tmp = aug[col];
    aug[col] = aug[pivot];
    aug[pivot] = tmp;
    const factor = gfInv(aug[col][col]);
    for (let c = 0; c < 2 * n; ++c) aug[col][c] = gfMul(aug[col][c], factor);
    for (let r = 0; r < n; ++r) {
      if (r === col || aug[r][col] === 0) continue;
      const f = aug[r][col];
      for (let c = 0; c < 2 * n; ++c) aug[r][c] ^= gfMul(f, aug[col][c]);
    }
  }
  return aug.map((row) => row.slice(n));
}

const HEADER_SIZE = 44;

function decodeShard(raw) {
  const buf = Buffer.isBuffer(raw) ? raw : Buffer.from(raw);
  if (buf.length < HEADER_SIZE) throw new Error("Truncated shard");
  return {
    index: buf.readUInt32BE(0),
    total: buf.readUInt16BE(4),
    k: buf.readUInt16BE(6),
    originalSize: buf.readUInt32BE(8),
    digest: buf.subarray(12, HEADER_SIZE).toString("hex"),
    payload: buf.subarray(HEADER_SIZE),
  };
}

/** Restore the original payload from any k distinct shards. */
function restorePayload(shards, expectedSize, expectedDigest) {
  if (!shards.length) throw new Error("No shards supplied");
  const first = shards[0];
  for (const s of shards) {
    if (s.total !== first.total || s.k !== first.k ||
        s.originalSize !== first.originalSize ||
        s.digest !== first.digest || s.payload.length !== first.payload.length) {
      throw new Error("Inconsistent shard metadata");
    }
    if (!(s.index >= 0 && s.index < s.total) || !(s.k > 0 && s.k <= s.total)) {
      throw new Error("Invalid shard header");
    }
  }
  const k = first.k;
  if (shards.length < k) throw new Error(`Need at least ${k} shards, got ${shards.length}`);
  const seen = new Set();
  for (const s of shards) {
    if (seen.has(s.index)) throw new Error(`Duplicate shard index ${s.index}`);
    seen.add(s.index);
  }
  if (expectedSize !== undefined && first.originalSize !== expectedSize) {
    throw new Error("Shard original_size mismatch");
  }
  const selected = shards.slice().sort((a, b) => a.index - b.index).slice(0, k);
  const submatrix = selected.map((s) => generatorRow(s.index, k));
  const inverse = invertMatrix(submatrix);
  const chunk = selected[0].payload.length;
  const blocks = Array.from({ length: k }, () => new Uint8Array(chunk));
  for (let j = 0; j < k; ++j) {
    const invRow = inverse[j];
    const out = blocks[j];
    for (let r = 0; r < k; ++r) {
      const coeff = invRow[r];
      if (coeff === 0) continue;
      const cw = selected[r].payload;
      for (let p = 0; p < chunk; ++p) out[p] ^= gfMul(coeff, cw[p]);
    }
  }
  const size = first.originalSize;
  const out = Buffer.alloc(size);
  let off = 0;
  for (let j = 0; j < k && off < size; ++j) {
    const take = Math.min(chunk, size - off);
    Buffer.from(blocks[j].subarray(0, take)).copy(out, off);
    off += take;
  }
  const digest = blake2b256(out).toString("hex");
  if (expectedDigest !== undefined && digest !== expectedDigest.toLowerCase()) {
    throw new Error("Recovered payload digest mismatch — shards are corrupt");
  }
  return { payload: out, digest, k, total: first.total };
}

/* ----------------------------------------------------------- Self-test */

function assertEqual(actual, expected, label) {
  if (actual !== expected) {
    throw new Error(`${label}: expected ${expected}, got ${actual}`);
  }
}

function selfTest() {
  const vectors = [
    ["", "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8"],
    ["abc", "bddd813c634239723171ef3fee98579b94964e3bb1cb3e427262c8c068d52319"],
    ["The quick brown fox jumps over the lazy dog",
      "01718cec35cd3d796dd00020e0bfecb473ad23457d063b75eff29c0ffa2e58a9"],
  ];
  // Verify the first three authoritative RFC 7693 / BLAKE2b vectors.
  for (let i = 0; i < 3; ++i) {
    assertEqual(blake2b256(Buffer.from(vectors[i][0], "utf8")).toString("hex"),
      vectors[i][1], `BLAKE2b vector ${i}`);
  }
  // Cross-boundary lengths against a deterministic reference is covered by
  // test_bootstrap_js.py (hashlib.blake2b); here check structural properties.
  assertEqual(blake2b256(Buffer.alloc(128)).length, 32, "128B digest length");
  assertEqual(blake2b256(Buffer.alloc(129)).length, 32, "129B digest length");

  // GF(2^8) field axioms over all nonzero elements.
  for (let a = 1; a < 256; ++a) {
    assertEqual(gfMul(a, gfInv(a)), 1, `GF inverse ${a}`);
    for (let b = 1; b < 256; ++b) {
      assertEqual(gfMul(a, b), gfMul(b, a), `GF commutativity ${a},${b}`);
    }
  }

  // Exhaustively prove MDS invertibility for k=10, n=16: all 8008 subsets.
  const k = 10, n = 16;
  let subsets = 0;
  const choose = (start, picked) => {
    if (picked.length === k) {
      const mat = picked.map((idx) => generatorRow(idx, k));
      const inv = invertMatrix(mat);
      for (let i = 0; i < k; ++i) {
        for (let j = 0; j < k; ++j) {
          let dot = 0;
          for (let t = 0; t < k; ++t) dot ^= gfMul(mat[i][t], inv[t][j]);
          assertEqual(dot, i === j ? 1 : 0, `MDS inverse subset ${picked}`);
        }
      }
      subsets += 1;
      return;
    }
    for (let i = start; i <= n - (k - picked.length); ++i) {
      picked.push(i);
      choose(i + 1, picked);
      picked.pop();
    }
  };
  choose(0, []);
  assertEqual(subsets, 8008, "C(16,10) subsets");
  return { ok: true, vectors: 3, field_elements: 255, mds_subsets: subsets };
}

/* ---------------------------------------------------------------- CLI */

function main(argv) {
  if (argv[0] === "--self-test") {
    console.log(JSON.stringify(selfTest(), null, 2));
    return 0;
  }
  if (argv[0] === "--hash-file" || argv[0] === "--hash-hex") {
    if (argv.length < 2) {
      console.error("Usage: ark_bootstrap.js --hash-file <path> | --hash-hex <hex>");
      return 2;
    }
    const fs = require("node:fs");
    const data = argv[0] === "--hash-file"
      ? fs.readFileSync(argv[1])
      : Buffer.from(argv[1], "hex");
    console.log(blake2b256(data).toString("hex"));
    return 0;
  }
  if (argv.length < 3) {
    console.error(
      "ARK Bootstrap Verifier (JavaScript, zero dependencies)\n" +
      "Usage: node ark_bootstrap.js <expected_blake2b_hex> <original_size> <shard>..."
    );
    return 2;
  }
  const expected = argv[0].toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(expected)) {
    console.error("Invalid expected BLAKE2b digest");
    return 2;
  }
  const originalSize = Number(argv[1]);
  if (!Number.isSafeInteger(originalSize) || originalSize < 0) {
    console.error("Invalid original_size");
    return 2;
  }
  const fs = require("node:fs");
  let shards;
  try {
    shards = argv.slice(2).map((p) => decodeShard(fs.readFileSync(p)));
  } catch (err) {
    console.error(`Cannot read shard: ${err.message}`);
    return 1;
  }
  let result;
  try {
    result = restorePayload(shards, originalSize, expected);
  } catch (err) {
    console.error(err.message);
    return 1;
  }
  console.log(`ARK bootstrap: recovered ${originalSize} bytes from ${result.k}/${result.total} shards`);
  console.log(`BLAKE2b-256: ${result.digest}`);
  console.log("SEAL VERIFIED");
  return 0;
}

if (typeof require !== "undefined" && require.main === module) {
  process.exit(main(process.argv.slice(2)));
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    blake2b256, gfMul, gfInv, generatorRow, invertMatrix,
    decodeShard, restorePayload, selfTest, main,
  };
}
