/* System calls for the S3 process experiment.
 *
 * Only numbers and (pointer, length) slices cross this boundary: no struct is
 * shared with Blood, so there is no layout to check. No pointer into Blood
 * memory is kept after a call returns.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/random.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

_Static_assert(sizeof(uint32_t) == 4 && sizeof(int32_t) == 4, "word size");

static int path_copy(char *out, size_t cap, const uint8_t *p, size_t n) {
    if (n == 0 || n >= cap) return -1;
    memcpy(out, p, n);
    out[n] = 0;
    return 0;
}

uint64_t sys_now_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u;
}

uint64_t sys_cpu_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &t);
    return (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u;
}

/* Processor time another process has used; 0 if it cannot be read. */
uint64_t sys_cpu_of(int64_t pid) {
    clockid_t c;
    struct timespec t;
    if (clock_getcpuclockid((pid_t)pid, &c) || clock_gettime(c, &t)) return 0;
    return (uint64_t)t.tv_sec * 1000000u + (uint64_t)t.tv_nsec / 1000u;
}

/* ---- sockets ---- */

int32_t sys_listen(const uint8_t *p, size_t n) {
    struct sockaddr_un a;
    memset(&a, 0, sizeof a);
    a.sun_family = AF_UNIX;
    if (path_copy(a.sun_path, sizeof a.sun_path, p, n)) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0) return -1;
    unlink(a.sun_path);
    if (bind(fd, (struct sockaddr *)&a, sizeof a) || listen(fd, 64)) {
        close(fd);
        return -1;
    }
    return fd;
}

int32_t sys_accept(int32_t l) { return accept4(l, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK); }

/* fds[0] stays in the host (non-blocking), fds[1] goes to the worker. */
int32_t sys_socketpair(int32_t *fds, size_t n) {
    if (n != 2) return -1;
    int v[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, v)) return -1;
    fcntl(v[0], F_SETFL, O_NONBLOCK);
    fds[0] = v[0];
    fds[1] = v[1];
    return 0;
}

/* >0 bytes read, 0 end of file, -1 nothing yet, -2 error */
int64_t sys_read(int32_t fd, uint8_t *buf, size_t n) {
    for (;;) {
        ssize_t r = read(fd, buf, n);
        if (r >= 0) return r;
        if (errno == EINTR) continue;
        return (errno == EAGAIN || errno == EWOULDBLOCK) ? -1 : -2;
    }
}

/* bytes written, -1 would block, -2 error */
int64_t sys_send(int32_t fd, const uint8_t *buf, size_t n) {
    for (;;) {
        ssize_t r = send(fd, buf, n, MSG_NOSIGNAL);
        if (r >= 0) return r;
        if (errno == EINTR) continue;
        return (errno == EAGAIN || errno == EWOULDBLOCK) ? -1 : -2;
    }
}

void sys_close(int32_t fd) { if (fd >= 0) close(fd); }

/* want: 1 readable, 2 writable. got: 1 readable or closed, 2 writable. */
int32_t sys_poll(const int32_t *fds, size_t n, const uint32_t *want, size_t wn,
                 uint32_t *got, size_t gn, int32_t timeout_ms) {
    static struct pollfd p[512];
    if (n > 512 || wn != n || gn != n) return -1;
    for (size_t i = 0; i < n; i++) {
        p[i].fd = fds[i];
        p[i].events = (short)(((want[i] & 1) ? POLLIN : 0) | ((want[i] & 2) ? POLLOUT : 0));
        p[i].revents = 0;
    }
    int r = poll(p, n, timeout_ms);
    for (size_t i = 0; i < n; i++) {
        short v = p[i].revents;
        got[i] = ((v & (POLLIN | POLLHUP | POLLERR)) ? 1u : 0u) | ((v & POLLOUT) ? 2u : 0u);
    }
    return r;
}

/* ---- processes ---- */

/* Start this program again as a worker (on the spawner's thread). The child gets: 3 socket, 4 snapshot
 * (read only), 5 black box. posix_spawn uses vfork, so the cost does not grow
 * with the size of the host. */
static int64_t sys_spawn(int32_t sock, int32_t arena, int32_t box, uint32_t incarnation,
                  uint32_t mem_mib, uint32_t plant) {
    char inc[16], mem[16], par[16], pl[16];
    snprintf(inc, sizeof inc, "%u", incarnation);
    snprintf(mem, sizeof mem, "%u", mem_mib);
    snprintf(par, sizeof par, "%d", (int)getpid());
    snprintf(pl, sizeof pl, "%u", plant);
    char *argv[] = {(char *)"s3-worker", (char *)"worker", inc, mem, par, pl, NULL};
    /* Keep the three source descriptors clear of the three targets. */
    int a = fcntl(sock, F_DUPFD_CLOEXEC, 20);
    int b = fcntl(arena, F_DUPFD_CLOEXEC, 20);
    int c = fcntl(box, F_DUPFD_CLOEXEC, 20);
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_adddup2(&fa, a, 3);
    posix_spawn_file_actions_adddup2(&fa, b, 4);
    posix_spawn_file_actions_adddup2(&fa, c, 5);
    posix_spawn_file_actions_addclosefrom_np(&fa, 6);
    pid_t pid = -1;
    int e = (a < 0 || b < 0 || c < 0) ? 1 : posix_spawn(&pid, "/proc/self/exe", &fa, NULL, argv, environ);
    posix_spawn_file_actions_destroy(&fa);
    if (a >= 0) close(a);
    if (b >= 0) close(b);
    if (c >= 0) close(c);
    return e ? -1 : (int64_t)pid;
}

/* ---- the spawner ----
 *
 * Starting a process can take a while on a busy machine, so one thread does
 * nothing else. It answers on a pipe with records of four words:
 * (incarnation, 0, process number or 0 if it failed, 0). The thread lives as
 * long as the host, which matters: a worker is killed when the thread that
 * started it ends.
 */
#define SPAWN_QUEUE 1024
struct spawn_req {
    int32_t sock, arena, box;
    uint32_t incarnation, mem_mib, plant;
};
static struct spawn_req spawn_queue[SPAWN_QUEUE];
static size_t spawn_head, spawn_tail;
static pthread_mutex_t spawn_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t spawn_wake = PTHREAD_COND_INITIALIZER;
static int spawn_pipe[2] = {-1, -1};

static void *spawner(void *arg) {
    (void)arg;
    for (;;) {
        pthread_mutex_lock(&spawn_lock);
        while (spawn_head == spawn_tail) pthread_cond_wait(&spawn_wake, &spawn_lock);
        struct spawn_req r = spawn_queue[spawn_head % SPAWN_QUEUE];
        spawn_head++;
        pthread_mutex_unlock(&spawn_lock);
        int64_t pid = sys_spawn(r.sock, r.arena, r.box, r.incarnation, r.mem_mib, r.plant);
        close(r.sock); /* the worker's end */
        uint32_t out[4] = {r.incarnation, 0, pid > 0 ? (uint32_t)pid : 0u, 0};
        /* 16 bytes go into a pipe in one piece */
        while (write(spawn_pipe[1], out, sizeof out) < 0 && errno == EINTR) { }
    }
    return NULL;
}

/* Returns the descriptor to poll for process numbers. */
int32_t sys_spawner_start(void) {
    if (pipe2(spawn_pipe, O_CLOEXEC)) return -1;
    if (fcntl(spawn_pipe[0], F_SETFL, O_NONBLOCK)) return -1;
    pthread_t t;
    if (pthread_create(&t, NULL, spawner, NULL)) return -1;
    pthread_detach(t);
    return spawn_pipe[0];
}

/* Takes over `sock` and closes it once the worker has it. */
int32_t sys_spawn_request(int32_t sock, int32_t arena, int32_t box, uint32_t incarnation,
                          uint32_t mem_mib, uint32_t plant) {
    pthread_mutex_lock(&spawn_lock);
    if (spawn_tail - spawn_head >= SPAWN_QUEUE) {
        pthread_mutex_unlock(&spawn_lock);
        return -1;
    }
    spawn_queue[spawn_tail % SPAWN_QUEUE] = (struct spawn_req){sock, arena, box, incarnation, mem_mib, plant};
    spawn_tail++;
    pthread_cond_signal(&spawn_wake);
    pthread_mutex_unlock(&spawn_lock);
    return 0;
}

uint64_t sys_random_u64(void) {
    uint64_t v = 0;
    while (getrandom(&v, sizeof v, 0) != (ssize_t)sizeof v) {
        if (errno != EINTR) return (uint64_t)getpid() ^ sys_now_us();
    }
    return v;
}

/* Called by the worker on itself before it reads any job. Both the soft and the
 * hard limit are lowered, so it cannot raise them again. The host's limits are
 * never touched. */
int32_t sys_worker_setup(uint32_t mem_mib, uint32_t parent) {
    struct rlimit r;
    r.rlim_cur = r.rlim_max = (rlim_t)mem_mib * 1048576u;
    if (setrlimit(RLIMIT_DATA, &r)) return -1;
    r.rlim_cur = r.rlim_max = 8u * 1048576u;
    if (setrlimit(RLIMIT_STACK, &r)) return -2;
    r.rlim_cur = r.rlim_max = 0;
    setrlimit(RLIMIT_CORE, &r);
    if (prctl(PR_SET_PDEATHSIG, SIGKILL)) return -3;
    if ((uint32_t)getppid() != parent) _exit(0);
    errno = 0;
    if (nice(5) == -1 && errno) return -4;
    int fd = open("/proc/self/oom_score_adj", O_WRONLY | O_CLOEXEC);
    if (fd >= 0) {
        if (write(fd, "1000", 4) != 4) { /* best effort */ }
        close(fd);
    }
    return 0;
}

/* -1 still running, 0..255 exit code, 1000+n killed by signal n */
int64_t sys_wait(int64_t pid, int32_t block) {
    int st = 0;
    for (;;) {
        pid_t r = waitpid((pid_t)pid, &st, block ? 0 : WNOHANG);
        if (r < 0 && errno == EINTR) continue;
        if (r != (pid_t)pid) return -1;
        break;
    }
    if (WIFEXITED(st)) return WEXITSTATUS(st);
    if (WIFSIGNALED(st)) return 1000 + WTERMSIG(st);
    return -1;
}

void sys_kill_self(void) { raise(SIGKILL); }

void sys_kill(int64_t pid) { if (pid > 1) kill((pid_t)pid, SIGKILL); }

void sys_pause_us(uint32_t us) {
    struct timespec t = {us / 1000000u, (long)(us % 1000000u) * 1000L};
    nanosleep(&t, NULL);
}

/* ---- the committer ----
 *
 * One thread that does nothing but append to the log and sync it. A disk can
 * stall for a second; the host must not stall with it, so only confirmations wait
 * here. The thread owns its own copy of the bytes.
 */

static pthread_mutex_t commit_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t commit_wake = PTHREAD_COND_INITIALIZER;
static uint8_t *commit_buf;
static size_t commit_len, commit_cap;
static uint64_t commit_upto, commit_durable, commit_worst_us;
static int commit_log = -1, commit_marker = -1, commit_nosync, commit_crash;
static uint32_t commit_delay_ms; /* test knob: a slow disk */
static int commit_pipe[2] = {-1, -1};

static int write_all_fd(int fd, const uint8_t *buf, size_t n) {
    while (n) {
        ssize_t r = write(fd, buf, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        buf += r;
        n -= (size_t)r;
    }
    return 0;
}

/* For the tests only: note how much of the log has really been synced, so that
 * they can cut off the rest, as a power failure would. */
static void mark_synced(uint64_t size) {
    if (pwrite(commit_marker, &size, sizeof size, 0) != (ssize_t)sizeof size) { }
}

static int sync_log(void) {
    struct stat st;
    if (fstat(commit_log, &st)) return -1;
    if (commit_delay_ms) sys_pause_us(commit_delay_ms * 1000u);
    if (fdatasync(commit_log)) return -1;
    mark_synced((uint64_t)st.st_size);
    return 0;
}

static void *committer(void *arg) {
    (void)arg;
    uint8_t *mine = NULL;
    size_t mine_cap = 0;
    for (;;) {
        pthread_mutex_lock(&commit_lock);
        while (commit_len == 0) pthread_cond_wait(&commit_wake, &commit_lock);
        uint8_t *t = commit_buf;
        size_t tc = commit_cap, n = commit_len;
        commit_buf = mine;
        commit_cap = mine_cap;
        commit_len = 0;
        mine = t;
        mine_cap = tc;
        uint64_t upto = commit_upto;
        int crash = commit_crash;
        pthread_mutex_unlock(&commit_lock);

        /* test points: die before anything is written, with half a record
         * written, or written and not synced */
        if (crash == 4) {
            struct timespec t = {0, 20000000L};
            nanosleep(&t, NULL);
            raise(SIGKILL);
        }
        if (crash == 3) {
            if (n > 13 && write_all_fd(commit_log, mine, n - 13)) { }
            raise(SIGKILL);
        }
        int failed = write_all_fd(commit_log, mine, n);
        if (crash == 1) raise(SIGKILL);
        uint64_t before = sys_now_us();
        if (!failed && !commit_nosync) failed = sync_log();
        uint64_t took = sys_now_us() - before;

        pthread_mutex_lock(&commit_lock);
        if (took > commit_worst_us) commit_worst_us = took;
        commit_durable = failed ? UINT64_MAX : upto;
        pthread_mutex_unlock(&commit_lock);
        uint8_t one = 1;
        if (write(commit_pipe[1], &one, 1) != 1) { /* the pipe already holds a wake-up */ }
    }
    return NULL;
}

/* Returns the descriptor to poll: readable when something became durable.
 * `already` records are in the log. A host that was killed may have left them in
 * memory only, so with `presync` they are synced before they count. */
int32_t sys_commit_start(int32_t log_fd, int32_t marker_fd, uint64_t already, int32_t nosync,
                         int32_t presync, uint32_t delay_ms) {
    if (pipe2(commit_pipe, O_CLOEXEC | O_NONBLOCK)) return -1;
    commit_log = log_fd;
    commit_marker = marker_fd;
    if (presync && sync_log()) return -1;
    commit_delay_ms = delay_ms;
    commit_nosync = nosync;
    commit_durable = commit_upto = already;
    pthread_t t;
    if (pthread_create(&t, NULL, committer, NULL)) return -1;
    pthread_detach(t);
    return commit_pipe[0];
}

/* Append these records, the last of which is number `upto`. */
int32_t sys_commit_queue(const uint8_t *buf, size_t n, uint64_t upto, int32_t crash) {
    pthread_mutex_lock(&commit_lock);
    if (commit_len + n > commit_cap) {
        size_t cap = commit_cap ? commit_cap : 4096;
        while (cap < commit_len + n) cap *= 2;
        uint8_t *p = realloc(commit_buf, cap);
        if (!p) {
            pthread_mutex_unlock(&commit_lock);
            return -1;
        }
        commit_buf = p;
        commit_cap = cap;
    }
    memcpy(commit_buf + commit_len, buf, n);
    commit_len += n;
    commit_upto = upto;
    if (crash) commit_crash = crash;
    pthread_cond_signal(&commit_wake);
    pthread_mutex_unlock(&commit_lock);
    return 0;
}

/* The number of the last record known to be on disk; all ones after an error. */
uint64_t sys_commit_durable(void) {
    uint8_t sink[64];
    while (read(commit_pipe[0], sink, sizeof sink) > 0) { }
    pthread_mutex_lock(&commit_lock);
    uint64_t r = commit_durable;
    pthread_mutex_unlock(&commit_lock);
    return r;
}

uint64_t sys_commit_worst_us(int32_t reset) {
    pthread_mutex_lock(&commit_lock);
    uint64_t r = commit_worst_us;
    if (reset) commit_worst_us = 0;
    pthread_mutex_unlock(&commit_lock);
    return r;
}

/* ---- snapshot arena ---- */

static uint8_t *arena_base;
static uint64_t arena_size;    /* bytes backed by the file */
static uint64_t arena_reserve; /* bytes of address space */
static int arena_fd = -1;

/* Host side. Returns a read-only descriptor for the workers. The write seal
 * means that no process can make a new writable mapping or call write(): only
 * the mapping made here, before sealing, can change the contents. */
int32_t sys_arena_create(uint64_t reserve) {
    int fd = memfd_create("s3-snapshot", MFD_CLOEXEC | MFD_ALLOW_SEALING);
    if (fd < 0) return -1;
    arena_size = 1u << 20;
    if (ftruncate(fd, (off_t)arena_size)) return -1;
    void *p = mmap(NULL, reserve, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) return -1;
    arena_base = p;
    arena_reserve = reserve;
    arena_fd = fd;
    if (fcntl(fd, F_ADD_SEALS, F_SEAL_FUTURE_WRITE | F_SEAL_SHRINK | F_SEAL_SEAL)) return -1;
    char path[64];
    snprintf(path, sizeof path, "/proc/self/fd/%d", fd);
    return open(path, O_RDONLY | O_CLOEXEC);
}

/* Host side: copy words to a byte offset, growing the file when needed. */
int32_t sys_arena_write(uint64_t off, const uint32_t *w, size_t n) {
    uint64_t len = (uint64_t)n * 4;
    if (off > arena_reserve || len > arena_reserve - off) return -1;
    if (off + len > arena_size) {
        uint64_t want = arena_size;
        while (want < off + len) want += 1u << 22;
        if (want > arena_reserve) want = arena_reserve;
        if (ftruncate(arena_fd, (off_t)want)) return -1;
        arena_size = want;
    }
    memcpy(arena_base + off, w, len);
    return 0;
}

uint64_t sys_arena_bytes(void) { return arena_size; }

/* Worker side. */
int32_t sys_arena_map(int32_t fd, uint64_t reserve) {
    void *p = mmap(NULL, reserve, PROT_READ, MAP_SHARED, fd, 0);
    if (p == MAP_FAILED) return -1;
    arena_base = p;
    arena_reserve = reserve;
    arena_fd = fd;
    arena_size = 0;
    return 0;
}

/* Bounds are checked against the file length, so a bad offset is an error and
 * not a SIGBUS. */
int32_t sys_arena_copy(uint64_t off, uint32_t *w, size_t n) {
    uint64_t len = (uint64_t)n * 4;
    if (off > arena_reserve || len > arena_reserve - off) return -1;
    if (off + len > arena_size) {
        struct stat st;
        if (fstat(arena_fd, &st)) return -1;
        arena_size = (uint64_t)st.st_size;
        if (off + len > arena_size) return -1;
    }
    memcpy(w, arena_base + off, len);
    return 0;
}

/* A corrupted worker trying to change the shared snapshot. Returns a bit for
 * every way that worked; the expected result is 0. */
uint32_t sys_arena_attack(void) {
    uint32_t got = 0;
    if (mprotect(arena_base, 4096, PROT_READ | PROT_WRITE) == 0) got |= 1;
    void *p = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, arena_fd, 0);
    if (p != MAP_FAILED) got |= 2;
    uint32_t junk = 0xdeadbeefu;
    if (pwrite(arena_fd, &junk, 4, 0) == 4) got |= 4;
    char path[64];
    snprintf(path, sizeof path, "/proc/self/fd/%d", arena_fd);
    int rw = open(path, O_RDWR);
    if (rw >= 0) {
        if (pwrite(rw, &junk, 4, 0) == 4) got |= 8;
        void *q = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, rw, 0);
        if (q != MAP_FAILED) got |= 16;
        if (ftruncate(rw, 0) == 0) got |= 32;
        if (fcntl(rw, F_ADD_SEALS, F_SEAL_GROW) == 0) got |= 64;
        close(rw);
    }
    return got;
}

/* A plain store into the read-only mapping: ends the worker with SIGSEGV. */
void sys_arena_scribble(void) { *(volatile uint32_t *)arena_base = 0xdeadbeefu; }

/* ---- files ---- */

/* Open for appending and lock it: a second host must not write the same log.
 * -2 means another process holds the lock. */
int32_t sys_log_open(const uint8_t *p, size_t n, int32_t lock) {
    char path[4096];
    if (path_copy(path, sizeof path, p, n)) return -1;
    int fd = open(path, O_RDWR | O_CREAT | O_APPEND | O_CLOEXEC, 0600);
    if (fd < 0) return -1;
    if (lock && flock(fd, LOCK_EX | LOCK_NB)) {
        close(fd);
        return -2;
    }
    return fd;
}

/* For the note of how much is synced: written in place, not appended to. */
int32_t sys_marker_open(const uint8_t *p, size_t n) {
    char path[4096];
    if (path_copy(path, sizeof path, p, n)) return -1;
    return open(path, O_WRONLY | O_CREAT | O_CLOEXEC, 0600);
}

/* Make the file's name durable too. */
int32_t sys_sync_dir(const uint8_t *p, size_t n) {
    char path[4096];
    if (path_copy(path, sizeof path, p, n)) return -1;
    int fd = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return -1;
    int r = fsync(fd);
    close(fd);
    return r;
}

int32_t sys_write_all(int32_t fd, const uint8_t *buf, size_t n) {
    while (n) {
        ssize_t r = write(fd, buf, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        buf += r;
        n -= (size_t)r;
    }
    return 0;
}

int32_t sys_fdatasync(int32_t fd) { return fdatasync(fd); }
int32_t sys_truncate(int32_t fd, uint64_t len) { return ftruncate(fd, (off_t)len); }

int32_t sys_replace_file(const uint8_t *p, size_t n, const uint8_t *buf, size_t len) {
    char path[4096];
    if (path_copy(path, sizeof path, p, n)) return -1;
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    if (fd < 0) return -1;
    int r = sys_write_all(fd, buf, len);
    close(fd);
    return r;
}
