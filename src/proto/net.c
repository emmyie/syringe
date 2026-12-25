/* The system calls behind proto: Unix sockets in a private folder, poll, a lock
 * file and starting a host. Only numbers and (pointer, length) slices cross the
 * border, and no pointer into the caller's memory is kept. Linux only.
 *
 * A socket path may be at most 107 bytes. The folder is therefore opened first and
 * the socket named through /proc/self/fd, so a long runtime folder is no problem.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static int text(char *out, size_t cap, const uint8_t *p, size_t n) {
    if (n == 0 || n >= cap || memchr(p, 0, n)) return -1;
    memcpy(out, p, n);
    out[n] = 0;
    return 0;
}

static int64_t give(uint8_t *out, size_t cap, const char *s) {
    size_t n = strlen(s);
    if (n == 0 || n > cap) return -1;
    memcpy(out, s, n);
    return (int64_t)n;
}

/* The folder for sockets: $XDG_RUNTIME_DIR/syringe, else /tmp/syringe-UID. It is
 * made if missing and must be a real folder of this user that nobody else can
 * enter. Returns its length, or -1. */
int64_t pio_runtime_dir(uint8_t *out, size_t cap) {
    char dir[PATH_MAX];
    const char *base = getenv("XDG_RUNTIME_DIR");
    int n;
    if (base && base[0] == '/')
        n = snprintf(dir, sizeof dir, "%s/syringe", base);
    else
        n = snprintf(dir, sizeof dir, "/tmp/syringe-%u", (unsigned)geteuid());
    if (n <= 0 || (size_t)n >= sizeof dir) return -1;
    if (mkdir(dir, 0700) && errno != EEXIST) return -1;
    struct stat st;
    if (lstat(dir, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid()) return -1;
    if ((st.st_mode & 077) && chmod(dir, 0700)) return -1;
    return give(out, cap, dir);
}

int64_t pio_realpath(const uint8_t *p, size_t n, uint8_t *out, size_t cap) {
    char in[PATH_MAX], real[PATH_MAX];
    if (text(in, sizeof in, p, n)) return -1;
    if (!realpath(in, real)) return -1;
    return give(out, cap, real);
}

static int address(struct sockaddr_un *a, const uint8_t *d, size_t dn,
                   const uint8_t *name, size_t nn, int *dirfd) {
    char dir[PATH_MAX], leaf[64];
    if (text(dir, sizeof dir, d, dn) || text(leaf, sizeof leaf, name, nn)) return -1;
    if (strchr(leaf, '/')) return -1;
    *dirfd = open(dir, O_PATH | O_DIRECTORY | O_CLOEXEC);
    if (*dirfd < 0) return -1;
    memset(a, 0, sizeof *a);
    a->sun_family = AF_UNIX;
    snprintf(a->sun_path, sizeof a->sun_path, "/proc/self/fd/%d/%s", *dirfd, leaf);
    return 0;
}

static int same_user(int fd) {
    struct ucred c;
    socklen_t len = sizeof c;
    return getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &c, &len) == 0 && c.uid == geteuid();
}

/* A connected non-blocking socket, or -1. Also -1 if the other end is not ours. */
int32_t pio_connect(const uint8_t *d, size_t dn, const uint8_t *name, size_t nn) {
    struct sockaddr_un a;
    int dirfd = -1;
    if (address(&a, d, dn, name, nn, &dirfd)) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd >= 0 && (connect(fd, (struct sockaddr *)&a, sizeof a) || !same_user(fd))) {
        close(fd);
        fd = -1;
    }
    close(dirfd);
    return fd;
}

/* Replaces whatever is at the name, so call it only while holding the lock that
 * goes with the name. */
int32_t pio_listen(const uint8_t *d, size_t dn, const uint8_t *name, size_t nn) {
    struct sockaddr_un a;
    int dirfd = -1;
    if (address(&a, d, dn, name, nn, &dirfd)) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd >= 0) {
        unlink(a.sun_path);
        mode_t old = umask(077);
        int failed = bind(fd, (struct sockaddr *)&a, sizeof a) || listen(fd, 64);
        umask(old);
        if (failed) {
            close(fd);
            fd = -1;
        }
    }
    close(dirfd);
    return fd;
}

void pio_unlink(const uint8_t *d, size_t dn, const uint8_t *name, size_t nn) {
    struct sockaddr_un a;
    int dirfd = -1;
    if (address(&a, d, dn, name, nn, &dirfd)) return;
    unlink(a.sun_path);
    close(dirfd);
}

/* A descriptor that holds the lock until it is closed or the process ends; -1 if
 * another holds it; -2 on an error. */
int32_t pio_lock(const uint8_t *d, size_t dn, const uint8_t *name, size_t nn) {
    char dir[PATH_MAX], leaf[64], path[PATH_MAX + 80];
    if (text(dir, sizeof dir, d, dn) || text(leaf, sizeof leaf, name, nn)) return -2;
    snprintf(path, sizeof path, "%s/%s", dir, leaf);
    int fd = open(path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return -2;
    if (flock(fd, LOCK_EX | LOCK_NB)) {
        int busy = errno == EWOULDBLOCK;
        close(fd);
        return busy ? -1 : -2;
    }
    return fd;
}

/* A connection of this user, or -1 if there is none waiting. */
int32_t pio_accept(int32_t listener) {
    for (;;) {
        int fd = accept4(listener, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
        if (fd < 0) return errno == EINTR ? -1 : (errno == EAGAIN ? -1 : -2);
        if (same_user(fd)) return fd;
        close(fd);
    }
}

/* >0 bytes read, 0 the other end is gone, -1 nothing yet, -2 error */
int64_t pio_read(int32_t fd, uint8_t *buf, size_t n) {
    for (;;) {
        ssize_t r = read(fd, buf, n);
        if (r >= 0) return r;
        if (errno == EINTR) continue;
        return (errno == EAGAIN || errno == EWOULDBLOCK) ? -1 : -2;
    }
}

/* bytes written, -1 would block, -2 error */
int64_t pio_write(int32_t fd, const uint8_t *buf, size_t n) {
    for (;;) {
        ssize_t r = send(fd, buf, n, MSG_NOSIGNAL);
        if (r >= 0) return r;
        if (errno == EINTR) continue;
        return (errno == EAGAIN || errno == EWOULDBLOCK) ? -1 : -2;
    }
}

void pio_close(int32_t fd) {
    if (fd >= 0) close(fd);
}

/* want: 1 readable, 2 writable. got: 1 readable or closed, 2 writable. */
int32_t pio_poll(const int32_t *fds, size_t n, const uint32_t *want, size_t wn,
                 uint32_t *got, size_t gn, int32_t timeout_ms) {
    struct pollfd small[64], *p = small;
    if (wn != n || gn != n || n > 4096) return -1;
    if (n > 64 && !(p = malloc(n * sizeof *p))) return -1;
    for (size_t i = 0; i < n; i++) {
        p[i].fd = fds[i];
        p[i].events = (short)(((want[i] & 1) ? POLLIN : 0) | ((want[i] & 2) ? POLLOUT : 0));
        p[i].revents = 0;
    }
    int r = poll(p, (nfds_t)n, timeout_ms);
    for (size_t i = 0; i < n; i++) {
        short v = r > 0 ? p[i].revents : 0;
        got[i] = ((v & (POLLIN | POLLHUP | POLLERR | POLLNVAL)) ? 1u : 0u) | ((v & POLLOUT) ? 2u : 0u);
    }
    if (p != small) free(p);
    return r;
}

uint64_t pio_now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u;
}

/* Start a program in a session of its own, so that it outlives the caller. args
 * holds the arguments, each ended by a zero byte; the first is the program. Its
 * input and output go nowhere and its errors to the file named log in the folder
 * d. Returns the process number, or -1. */
int64_t pio_spawn(const uint8_t *args, size_t n, const uint8_t *d, size_t dn,
                  const uint8_t *log, size_t ln) {
    char *copy, *argv[64];
    char dir[PATH_MAX], leaf[64], path[PATH_MAX + 80];
    size_t count = 0, at = 0;
    if (n == 0 || n > 65536 || args[n - 1] != 0) return -1;
    if (text(dir, sizeof dir, d, dn) || text(leaf, sizeof leaf, log, ln)) return -1;
    snprintf(path, sizeof path, "%s/%s", dir, leaf);
    if (!(copy = malloc(n))) return -1;
    memcpy(copy, args, n);
    while (at < n && count < 63) {
        argv[count++] = copy + at;
        at += strlen(copy + at) + 1;
    }
    argv[count] = NULL;
    posix_spawn_file_actions_t fa;
    posix_spawnattr_t attr;
    posix_spawn_file_actions_init(&fa);
    posix_spawnattr_init(&attr);
    posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETSID);
    posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0);
    posix_spawn_file_actions_addopen(&fa, 1, "/dev/null", O_WRONLY, 0);
    posix_spawn_file_actions_addopen(&fa, 2, path, O_WRONLY | O_CREAT | O_APPEND, 0600);
    posix_spawn_file_actions_addclosefrom_np(&fa, 3);
    pid_t pid = -1;
    int e = at < n ? 1 : posix_spawnp(&pid, argv[0], &fa, &attr, argv, environ);
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&fa);
    free(copy);
    return e ? -1 : (int64_t)pid;
}

/* Collect a started process if it has ended. 1 if it has, 0 if not. */
int32_t pio_reap(int64_t pid) {
    int st = 0;
    if (pid <= 1) return 1;
    return waitpid((pid_t)pid, &st, WNOHANG) != 0;
}

/* A write to a closed pipe or past the file size limit is an error, not the end. */
void pio_ignore_signals(void) {
    signal(SIGPIPE, SIG_IGN);
    signal(SIGXFSZ, SIG_IGN);
}
