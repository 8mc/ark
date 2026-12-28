/* ARK Bootstrap Verifier — pure C99, zero external libraries.
 *
 * A minimal, century-scale fallback capable of reading ARK erasure shards,
 * reconstructing the full payload via GF(2^8) Cauchy Reed-Solomon decoding,
 * and verifying its BLAKE2b-256 digest — on any machine with a C compiler.
 *
 * Build:  gcc -O2 -std=c99 -Wall -Wextra -o ark_bootstrap ark_bootstrap.c
 * Usage:  ./ark_bootstrap <expected_blake2b_hex> <original_size> <shard>...
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---------------------------------------------------------------- BLAKE2b */
static const uint64_t B2B_IV[8] = {
    0x6a09e667f3bcc908ULL, 0xbb67ae8584caa73bULL,
    0x3c6ef372fe94f82bULL, 0xa54ff53a5f1d36f1ULL,
    0x510e527fade682d1ULL, 0x9b05688c2b3e6c1fULL,
    0x1f83d9abfb41bd6bULL, 0x5be0cd19137e2179ULL
};
static const uint8_t B2B_SIGMA[10][16] = {
    {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15},
    {14,10,4,8,9,15,13,6,1,12,0,2,11,7,5,3},
    {11,8,12,0,5,2,15,13,10,14,3,6,7,1,9,4},
    {7,9,3,1,13,12,11,14,2,6,5,10,4,0,15,8},
    {9,0,5,7,2,4,10,15,14,1,11,12,6,8,3,13},
    {2,12,6,10,0,11,8,3,4,13,7,5,15,14,1,9},
    {12,5,1,15,14,13,4,10,0,7,6,3,9,2,8,11},
    {13,11,7,14,12,1,3,9,5,0,15,4,8,6,2,10},
    {6,15,14,9,11,3,0,8,12,2,13,7,1,4,10,5},
    {10,2,8,4,7,6,1,5,15,11,9,14,3,12,13,0}
};

static inline uint64_t rotr64(uint64_t x, int n) {
    return (x >> n) | (x << (64 - n));
}

static inline uint64_t load64le(const uint8_t *p) {
    uint64_t v = 0;
    for (int i = 7; i >= 0; --i) v = (v << 8) | p[i];
    return v;
}

static inline void store64le(uint8_t *p, uint64_t v) {
    for (int i = 0; i < 8; ++i) { p[i] = (uint8_t)(v & 0xff); v >>= 8; }
}

#define B2B_G(a,b,c,d,x,y) do { \
    (a) = (a) + (b) + (x); (d) = rotr64((d) ^ (a), 32); \
    (c) = (c) + (d);       (b) = rotr64((b) ^ (c), 24); \
    (a) = (a) + (b) + (y); (d) = rotr64((d) ^ (a), 16); \
    (c) = (c) + (d);       (b) = rotr64((b) ^ (c), 63); \
} while (0)

static void b2b_compress(uint64_t h[8], const uint8_t block[128],
                         uint64_t t0, uint64_t t1, int last) {
    uint64_t m[16], v[16];
    for (int i = 0; i < 16; ++i) m[i] = load64le(block + i * 8);
    for (int i = 0; i < 8; ++i) { v[i] = h[i]; v[i + 8] = B2B_IV[i]; }
    v[12] ^= t0;
    v[13] ^= t1;
    if (last) v[14] = ~v[14];
    for (int r = 0; r < 12; ++r) {
        const uint8_t *s = B2B_SIGMA[r % 10];
        B2B_G(v[0], v[4], v[8],  v[12], m[s[0]],  m[s[1]]);
        B2B_G(v[1], v[5], v[9],  v[13], m[s[2]],  m[s[3]]);
        B2B_G(v[2], v[6], v[10], v[14], m[s[4]],  m[s[5]]);
        B2B_G(v[3], v[7], v[11], v[15], m[s[6]],  m[s[7]]);
        B2B_G(v[0], v[5], v[10], v[15], m[s[8]],  m[s[9]]);
        B2B_G(v[1], v[6], v[11], v[12], m[s[10]], m[s[11]]);
        B2B_G(v[2], v[7], v[8],  v[13], m[s[12]], m[s[13]]);
        B2B_G(v[3], v[4], v[9],  v[14], m[s[14]], m[s[15]]);
    }
    for (int i = 0; i < 8; ++i) h[i] ^= v[i] ^ v[i + 8];
}

/* BLAKE2b-256 (digest length 32, unkeyed) */
static void blake2b256(const uint8_t *in, size_t len, uint8_t out[32]) {
    uint64_t h[8];
    memcpy(h, B2B_IV, sizeof(h));
    h[0] ^= 0x01010020ULL; /* fanout=1, depth=1, keylen=0, digestlen=32 */
    uint64_t t = 0;
    size_t off = 0;
    while (len - off > 128) {
        t += 128;
        b2b_compress(h, in + off, t, 0, 0);
        off += 128;
    }
    uint8_t block[128] = {0};
    size_t rem = len - off;
    memcpy(block, in + off, rem);
    t += rem;
    b2b_compress(h, block, t, 0, 1);
    for (int i = 0; i < 4; ++i) store64le(out + i * 8, h[i]);
}

/* -------------------------------------------------------- GF(2^8) & RS */
static uint8_t EXP[512], LOG[256];

static void gf_init(void) {
    int x = 1;
    for (int i = 0; i < 255; ++i) {
        EXP[i] = (uint8_t)x;
        LOG[x] = (uint8_t)i;
        x <<= 1;
        if (x & 0x100) x ^= 0x11d;
    }
    for (int i = 255; i < 512; ++i) EXP[i] = EXP[i - 255];
}

static inline uint8_t gmul(uint8_t a, uint8_t b) {
    return (a && b) ? EXP[LOG[a] + LOG[b]] : 0;
}
static inline uint8_t ginv(uint8_t a) {
    return EXP[255 - LOG[a]];
}

static void generator_row(int index, int k, uint8_t *row) {
    if (index < k) {
        memset(row, 0, (size_t)k);
        row[index] = 1;
    } else {
        int t = index - k;
        for (int j = 0; j < k; ++j) row[j] = ginv((uint8_t)((k + t) ^ j));
    }
}

static int invert_matrix(int n, uint8_t **mat, uint8_t **inv) {
    uint8_t **a = calloc((size_t)n, sizeof(uint8_t *));
    for (int i = 0; i < n; ++i) {
        a[i] = calloc((size_t)(2 * n), 1);
        memcpy(a[i], mat[i], (size_t)n);
        a[i][n + i] = 1;
    }
    for (int col = 0; col < n; ++col) {
        int pivot = -1;
        for (int r = col; r < n; ++r)
            if (a[r][col] != 0) { pivot = r; break; }
        if (pivot < 0) return 0;
        uint8_t *tmp = a[col]; a[col] = a[pivot]; a[pivot] = tmp;
        uint8_t f = ginv(a[col][col]);
        for (int c = 0; c < 2 * n; ++c) a[col][c] = gmul(a[col][c], f);
        for (int r = 0; r < n; ++r) {
            if (r == col || a[r][col] == 0) continue;
            uint8_t factor = a[r][col];
            for (int c = 0; c < 2 * n; ++c)
                a[r][c] ^= gmul(factor, a[col][c]);
        }
    }
    for (int i = 0; i < n; ++i) {
        memcpy(inv[i], a[i] + n, (size_t)n);
        free(a[i]);
    }
    free(a);
    return 1;
}

/* ------------------------------------------------------------- Shards */
typedef struct {
    int index, total, k;
    uint32_t original_size;
    uint8_t digest[32];
    uint8_t *payload;
    size_t payload_len;
} Shard;

static uint32_t rd32be(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
           ((uint32_t)p[2] << 8) | p[3];
}
static uint16_t rd16be(const uint8_t *p) {
    return (uint16_t)(((uint16_t)p[0] << 8) | p[1]);
}

static int read_shard(const char *path, Shard *s) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    uint8_t hdr[44];
    if (fread(hdr, 1, 44, f) != 44) { fclose(f); return 0; }
    s->index = (int)rd32be(hdr);
    s->total = (int)rd16be(hdr + 4);
    s->k = (int)rd16be(hdr + 6);
    s->original_size = rd32be(hdr + 8);
    memcpy(s->digest, hdr + 12, 32);
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    s->payload_len = (size_t)(sz - 44);
    rewind(f);
    fseek(f, 44, SEEK_SET);
    s->payload = malloc(s->payload_len);
    if (!s->payload || fread(s->payload, 1, s->payload_len, f) != s->payload_len) {
        free(s->payload); fclose(f); return 0;
    }
    fclose(f);
    return s->index >= 0 && s->index < s->total && s->k > 0 && s->k <= s->total;
}

static int expected_hex(const char *hex, uint8_t out[32]) {
    if (strlen(hex) != 64) return 0;
    for (int i = 0; i < 32; ++i) {
        char buf[3] = {hex[2 * i], hex[2 * i + 1], 0};
        out[i] = (uint8_t)strtoul(buf, NULL, 16);
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr,
            "ARK Bootstrap Verifier (C99, zero dependencies)\n"
            "Usage: %s <expected_blake2b_hex> <original_size> <shard>...\n", argv[0]);
        return 2;
    }
    uint8_t expected[32];
    if (!expected_hex(argv[1], expected)) {
        fprintf(stderr, "Invalid expected BLAKE2b digest\n");
        return 2;
    }
    size_t original_size = (size_t)strtoul(argv[2], NULL, 10);
    int nshards = argc - 3;
    Shard *shards = calloc((size_t)nshards, sizeof(Shard));
    for (int i = 0; i < nshards; ++i) {
        if (!read_shard(argv[3 + i], &shards[i])) {
            fprintf(stderr, "Cannot read shard: %s\n", argv[3 + i]);
            return 1;
        }
    }
    int k = shards[0].k, total = shards[0].total;
    if (k > nshards) {
        fprintf(stderr, "Need at least %d shards, got %d\n", k, nshards);
        return 1;
    }
    for (int i = 0; i < nshards; ++i) {
        if (shards[i].k != k || shards[i].total != total ||
            shards[i].original_size != original_size || shards[i].payload_len != shards[0].payload_len) {
            fprintf(stderr, "Inconsistent shard metadata\n");
            return 1;
        }
    }
    /* Sort selected shards by index and take the first k */
    for (int i = 0; i < nshards; ++i)
        for (int j = i + 1; j < nshards; ++j)
            if (shards[j].index < shards[i].index) {
                Shard t = shards[i]; shards[i] = shards[j]; shards[j] = t;
            }

    gf_init();
    uint8_t **mat = calloc((size_t)k, sizeof(uint8_t *));
    uint8_t **inv = calloc((size_t)k, sizeof(uint8_t *));
    for (int i = 0; i < k; ++i) {
        mat[i] = calloc((size_t)k, 1);
        inv[i] = calloc((size_t)k, 1);
        generator_row(shards[i].index, k, mat[i]);
    }
    if (!invert_matrix(k, mat, inv)) {
        fprintf(stderr, "Singular shard submatrix\n");
        return 1;
    }
    size_t chunk = shards[0].payload_len;
    uint8_t *blocks = calloc((size_t)k * chunk, 1);
    for (int j = 0; j < k; ++j)
        for (int r = 0; r < k; ++r)
            if (inv[j][r])
                for (size_t p = 0; p < chunk; ++p)
                    blocks[(size_t)j * chunk + p] ^= gmul(inv[j][r], shards[r].payload[p]);

    uint8_t *out = calloc(original_size, 1);
    size_t off = 0;
    for (int j = 0; j < k && off < original_size; ++j) {
        size_t take = chunk < original_size - off ? chunk : original_size - off;
        memcpy(out + off, blocks + (size_t)j * chunk, take);
        off += take;
    }
    uint8_t digest[32];
    blake2b256(out, original_size, digest);
    int ok = memcmp(digest, expected, 32) == 0;
    printf("ARK bootstrap: recovered %zu bytes from %d/%d shards\n", original_size, k, total);
    printf("BLAKE2b-256: ");
    for (int i = 0; i < 32; ++i) printf("%02x", digest[i]);
    printf("\n%s\n", ok ? "SEAL VERIFIED" : "SEAL MISMATCH");
    return ok ? 0 : 1;
}
