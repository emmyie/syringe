/* SHA-256 (FIPS 180-4), of a file as it is copied: programs are identified by
 * it, the one that is analysed and the one that runs. */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

static uint32_t turn(uint32_t x, int n) { return x >> n | x << (32 - n); }

static void block(uint32_t h[8], const uint8_t *p) {
    uint32_t w[64], v[8];
    for (int t = 0; t < 16; t++)
        w[t] = (uint32_t)p[4 * t] << 24 | (uint32_t)p[4 * t + 1] << 16 | (uint32_t)p[4 * t + 2] << 8 | p[4 * t + 3];
    for (int t = 16; t < 64; t++) {
        uint32_t a = turn(w[t - 15], 7) ^ turn(w[t - 15], 18) ^ w[t - 15] >> 3;
        uint32_t b = turn(w[t - 2], 17) ^ turn(w[t - 2], 19) ^ w[t - 2] >> 10;
        w[t] = w[t - 16] + a + w[t - 7] + b;
    }
    memcpy(v, h, 32);
    for (int t = 0; t < 64; t++) {
        uint32_t a = v[0], e = v[4];
        uint32_t x = v[7] + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + ((e & v[5]) ^ (~e & v[6])) + K[t] + w[t];
        uint32_t y = (turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + ((a & v[1]) ^ (a & v[2]) ^ (v[1] & v[2]));
        memmove(v + 1, v, 28);
        v[0] = x + y;
        v[4] += x;
    }
    for (int k = 0; k < 8; k++) h[k] += v[k];
}

static int write_all(int fd, const uint8_t *p, size_t n) {
    while (n) {
        ssize_t w = write(fd, p, n);
        if (w < 0 && errno == EINTR) continue;
        if (w <= 0) return -1;
        p += w;
        n -= (size_t)w;
    }
    return 0;
}

int hx_copy_hashed(int from, int to, uint64_t most, uint8_t digest[32]) {
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    static __thread uint8_t chunk[1 << 16];
    uint8_t tail[128] = {0};
    size_t held = 0;
    uint64_t total = 0;
    for (;;) {
        ssize_t n = read(from, chunk + held, sizeof chunk - held);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return -1;
        if (n == 0) break;
        total += (uint64_t)n;
        if (total > most || write_all(to, chunk + held, (size_t)n)) return -1;
        held += (size_t)n;
        size_t at = 0;
        for (; at + 64 <= held; at += 64) block(h, chunk + at);
        memmove(chunk, chunk + at, held - at);
        held -= at;
    }
    memcpy(tail, chunk, held);
    tail[held] = 0x80;
    size_t blocks = held + 9 <= 64 ? 1 : 2;
    for (int k = 0; k < 8; k++) tail[blocks * 64 - 1 - k] = (uint8_t)(total * 8 >> (8 * k));
    for (size_t b = 0; b < blocks; b++) block(h, tail + 64 * b);
    for (int k = 0; k < 32; k++) digest[k] = (uint8_t)(h[k / 4] >> (24 - 8 * (k % 4)));
    return 0;
}

/* The SHA-256 of the program that is running. 0, or -1 if it cannot be read. */
int32_t hx_self_hash(uint8_t *out, size_t cap) {
    if (cap < 32) return -1;
    int from = open("/proc/self/exe", O_RDONLY | O_CLOEXEC);
    int to = open("/dev/null", O_WRONLY | O_CLOEXEC);
    int bad = from < 0 || to < 0 || hx_copy_hashed(from, to, (uint64_t)1 << 32, out);
    if (from >= 0) close(from);
    if (to >= 0) close(to);
    return bad ? -1 : 0;
}
