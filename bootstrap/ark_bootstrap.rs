//! ARK Bootstrap Verifier — pure Rust, zero crates, zero external libraries.
//!
//! An independent, century-scale fallback implementation of BLAKE2b-256 and
//! GF(2^8) Cauchy Reed-Solomon recovery. It reads ARK erasure shards directly,
//! reconstructs the founding payload from any k of n shards, and verifies its
//! BLAKE2b-256 digest against the Genesis Seal — without Python, without C,
//! and without any package manager.
//!
//! Build:  rustc -O -D warnings -o ark_bootstrap_rs ark_bootstrap.rs
//!     or: cargo build --release --manifest-path bootstrap/Cargo.toml
//! Usage:  ./ark_bootstrap_rs <expected_blake2b_hex> <original_size> <shard>...

use std::env;
use std::fs;
use std::process;

const IV: [u64; 8] = [
    0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1,
    0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179,
];

const SIGMA: [[usize; 16]; 10] = [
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

#[inline]
fn g(a: &mut u64, b: &mut u64, c: &mut u64, d: &mut u64, x: u64, y: u64) {
    *a = a.wrapping_add(*b).wrapping_add(x);
    *d = (*d ^ *a).rotate_right(32);
    *c = c.wrapping_add(*d);
    *b = (*b ^ *c).rotate_right(24);
    *a = a.wrapping_add(*b).wrapping_add(y);
    *d = (*d ^ *a).rotate_right(16);
    *c = c.wrapping_add(*d);
    *b = (*b ^ *c).rotate_right(63);
}

macro_rules! round {
    ($v:ident, $a:expr, $b:expr, $c:expr, $d:expr, $x:expr, $y:expr) => {{
        let (mut a, mut b, mut c, mut d) = ($v[$a], $v[$b], $v[$c], $v[$d]);
        g(&mut a, &mut b, &mut c, &mut d, $x, $y);
        $v[$a] = a;
        $v[$b] = b;
        $v[$c] = c;
        $v[$d] = d;
    }};
}

fn compress(h: &mut [u64; 8], block: &[u8; 128], t: u64, last: bool) {
    let mut m = [0u64; 16];
    for (i, word) in m.iter_mut().enumerate() {
        let mut v = 0u64;
        for j in 0..8 {
            v |= (block[i * 8 + j] as u64) << (8 * j);
        }
        *word = v;
    }
    let mut v = [0u64; 16];
    v[..8].copy_from_slice(h);
    v[8..].copy_from_slice(&IV);
    v[12] ^= t;
    if last {
        v[14] = !v[14];
    }
    for r in 0..12 {
        let s = &SIGMA[r % 10];
        round!(v, 0, 4, 8, 12, m[s[0]], m[s[1]]);
        round!(v, 1, 5, 9, 13, m[s[2]], m[s[3]]);
        round!(v, 2, 6, 10, 14, m[s[4]], m[s[5]]);
        round!(v, 3, 7, 11, 15, m[s[6]], m[s[7]]);
        round!(v, 0, 5, 10, 15, m[s[8]], m[s[9]]);
        round!(v, 1, 6, 11, 12, m[s[10]], m[s[11]]);
        round!(v, 2, 7, 8, 13, m[s[12]], m[s[13]]);
        round!(v, 3, 4, 9, 14, m[s[14]], m[s[15]]);
    }
    for i in 0..8 {
        h[i] ^= v[i] ^ v[i + 8];
    }
}

/// BLAKE2b-256, unkeyed, matching RFC 7693 and Python hashlib.blake2b(digest_size=32).
fn blake2b256(input: &[u8]) -> [u8; 32] {
    let mut h = IV;
    h[0] ^= 0x0101_0020; // fanout=1, depth=1, keylen=0, digest_len=32
    let mut t = 0u64;
    let mut chunks = input.chunks_exact(128);
    for chunk in &mut chunks {
        let mut block = [0u8; 128];
        block.copy_from_slice(chunk);
        t += 128;
        compress(&mut h, &block, t, false);
    }
    let mut block = [0u8; 128];
    let rem = chunks.remainder();
    block[..rem.len()].copy_from_slice(rem);
    t += rem.len() as u64;
    compress(&mut h, &block, t, true);
    let mut out = [0u8; 32];
    for i in 0..4 {
        out[i * 8..i * 8 + 8].copy_from_slice(&h[i].to_le_bytes());
    }
    out
}

struct Gf {
    exp: [u8; 512],
    log: [u8; 256],
}

impl Gf {
    fn new() -> Self {
        let mut exp = [0u8; 512];
        let mut log = [0u8; 256];
        let mut x = 1u32;
        for i in 0..255 {
            exp[i] = x as u8;
            log[x as usize] = i as u8;
            x <<= 1;
            if x & 0x100 != 0 {
                x ^= 0x11d;
            }
        }
        for i in 255..512 {
            exp[i] = exp[i - 255];
        }
        Self { exp, log }
    }

    #[inline]
    fn mul(&self, a: u8, b: u8) -> u8 {
        if a == 0 || b == 0 {
            0
        } else {
            self.exp[self.log[a as usize] as usize + self.log[b as usize] as usize]
        }
    }

    #[inline]
    fn inv(&self, a: u8) -> u8 {
        assert_ne!(a, 0, "inverse of zero");
        self.exp[255 - self.log[a as usize] as usize]
    }
}

fn generator_row(gf: &Gf, index: usize, k: usize) -> Vec<u8> {
    let mut row = vec![0u8; k];
    if index < k {
        row[index] = 1;
    } else {
        let t = index - k;
        for j in 0..k {
            row[j] = gf.inv(((k + t) ^ j) as u8);
        }
    }
    row
}

/// Gauss-Jordan inversion over GF(2^8); returns None if the submatrix is singular.
fn invert(gf: &Gf, mat: &[Vec<u8>]) -> Option<Vec<Vec<u8>>> {
    let n = mat.len();
    let mut a = vec![vec![0u8; 2 * n]; n];
    for i in 0..n {
        a[i][..n].copy_from_slice(&mat[i]);
        a[i][n + i] = 1;
    }
    for col in 0..n {
        let pivot = (col..n).find(|&r| a[r][col] != 0)?;
        a.swap(col, pivot);
        let f = gf.inv(a[col][col]);
        for c in 0..2 * n {
            a[col][c] = gf.mul(a[col][c], f);
        }
        for r in 0..n {
            if r == col || a[r][col] == 0 {
                continue;
            }
            let factor = a[r][col];
            for c in 0..2 * n {
                a[r][c] ^= gf.mul(factor, a[col][c]);
            }
        }
    }
    Some(a.iter().map(|row| row[n..].to_vec()).collect())
}

#[derive(Clone)]
struct Shard {
    index: usize,
    total: usize,
    k: usize,
    original_size: usize,
    digest: [u8; 32],
    payload: Vec<u8>,
}

fn read_shard(path: &str) -> Result<Shard, String> {
    let raw = fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if raw.len() < 44 {
        return Err(format!("{path}: truncated header"));
    }
    let be32 = |o: usize| u32::from_be_bytes([raw[o], raw[o + 1], raw[o + 2], raw[o + 3]]) as usize;
    let be16 = |o: usize| u16::from_be_bytes([raw[o], raw[o + 1]]) as usize;
    let mut digest = [0u8; 32];
    digest.copy_from_slice(&raw[12..44]);
    let shard = Shard {
        index: be32(0),
        total: be16(4),
        k: be16(6),
        original_size: be32(8),
        digest,
        payload: raw[44..].to_vec(),
    };
    if shard.index >= shard.total || shard.k == 0 || shard.k > shard.total {
        return Err(format!("{path}: invalid shard metadata"));
    }
    Ok(shard)
}

fn parse_hex_digest(s: &str) -> Result<[u8; 32], String> {
    if s.len() != 64 {
        return Err("expected 64 hex characters".into());
    }
    let mut out = [0u8; 32];
    for i in 0..32 {
        let byte = u8::from_str_radix(&s[i * 2..i * 2 + 2], 16)
            .map_err(|_| "invalid hex digit".to_string())?;
        out[i] = byte;
    }
    Ok(out)
}

fn recover(shards: &[Shard], expected: &[u8; 32], original_size: usize) -> Result<(), String> {
    let k = shards[0].k;
    let total = shards[0].total;
    let chunk = shards[0].payload.len();
    if shards.len() < k {
        return Err(format!("need at least {k} shards, got {}", shards.len()));
    }
    for s in shards {
        if s.k != k
            || s.total != total
            || s.original_size != original_size
            || s.payload.len() != chunk
            || s.digest != *expected
        {
            return Err("inconsistent shard metadata or payload digest".into());
        }
    }
    let mut ordered = shards.to_vec();
    ordered.sort_by_key(|s| s.index);
    let selected = &ordered[..k];

    let gf = Gf::new();
    let mat: Vec<Vec<u8>> = selected.iter().map(|s| generator_row(&gf, s.index, k)).collect();
    let inv = invert(&gf, &mat).ok_or_else(|| "singular shard submatrix".to_string())?;

    let mut blocks = vec![vec![0u8; chunk]; k];
    for j in 0..k {
        for r in 0..k {
            let coef = inv[j][r];
            if coef != 0 {
                for (p, dst) in blocks[j].iter_mut().enumerate() {
                    *dst ^= gf.mul(coef, selected[r].payload[p]);
                }
            }
        }
    }
    let mut out = Vec::with_capacity(original_size);
    for block in &blocks {
        if out.len() >= original_size {
            break;
        }
        let take = chunk.min(original_size - out.len());
        out.extend_from_slice(&block[..take]);
    }
    let digest = blake2b256(&out);
    let ok = &digest == expected;
    println!("ARK bootstrap (Rust): recovered {} bytes from {}/{} shards", original_size, k, total);
    print!("BLAKE2b-256: ");
    for b in digest {
        print!("{b:02x}");
    }
    println!();
    println!("{}", if ok { "SEAL VERIFIED" } else { "SEAL MISMATCH" });
    if ok {
        Ok(())
    } else {
        Err("digest mismatch".into())
    }
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 4 {
        eprintln!("ARK Bootstrap Verifier (pure Rust, zero crates)");
        eprintln!("Usage: {} <expected_blake2b_hex> <original_size> <shard>...", args[0]);
        process::exit(2);
    }
    let expected = match parse_hex_digest(&args[1]) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("Invalid expected digest: {e}");
            process::exit(2);
        }
    };
    let original_size: usize = match args[2].parse() {
        Ok(n) => n,
        Err(_) => {
            eprintln!("Invalid original_size");
            process::exit(2);
        }
    };
    let mut shards = Vec::new();
    for path in &args[3..] {
        match read_shard(path) {
            Ok(s) => shards.push(s),
            Err(e) => {
                eprintln!("{e}");
                process::exit(1);
            }
        }
    }
    if let Err(e) = recover(&shards, &expected, original_size) {
        eprintln!("Recovery failed: {e}");
        process::exit(1);
    }
}
