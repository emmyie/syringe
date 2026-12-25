/* Worker processes: started by a thread of their own, since starting can take long
 * on a busy machine, and collected without waiting. Also where the user keeps data.
 * Only numbers and (pointer, length) slices cross the border. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

#define QUEUE 256
#define ARGS 4096

struct request {
    int sock, program;
    uint64_t id;
    size_t n;
    char args[ARGS];
};
static struct request queue[QUEUE];
static size_t head, tail;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t wake = PTHREAD_COND_INITIALIZER;
static int told[2] = {-1, -1};

/* The child gets its socket as descriptor 3 and the program as descriptor 4. */
static int64_t start(struct request *r) {
    char *argv[32];
    size_t count = 0, at = 0;
    while (at < r->n && count < 31) {
        argv[count++] = r->args + at;
        at += strlen(r->args + at) + 1;
    }
    argv[count] = NULL;
    int a = fcntl(r->sock, F_DUPFD_CLOEXEC, 20);
    int b = fcntl(r->program, F_DUPFD_CLOEXEC, 20);
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0);
    posix_spawn_file_actions_adddup2(&fa, a, 3);
    posix_spawn_file_actions_adddup2(&fa, b, 4);
    posix_spawn_file_actions_addclosefrom_np(&fa, 5);
    pid_t pid = -1;
    int e = (a < 0 || b < 0 || count == 0) ? 1 : posix_spawn(&pid, argv[0], &fa, NULL, argv, environ);
    posix_spawn_file_actions_destroy(&fa);
    if (a >= 0) close(a);
    if (b >= 0) close(b);
    return e ? -1 : (int64_t)pid;
}

/* This thread lives as long as the host, which matters: a worker is killed when
 * the thread that started it ends. */
static void *spawner(void *unused) {
    (void)unused;
    static struct request r;
    for (;;) {
        pthread_mutex_lock(&lock);
        while (head == tail) pthread_cond_wait(&wake, &lock);
        r = queue[head % QUEUE];
        head++;
        pthread_mutex_unlock(&lock);
        int64_t pid = start(&r);
        close(r.sock);
        uint64_t out[2] = {r.id, (uint64_t)pid};
        while (write(told[1], out, sizeof out) < 0 && errno == EINTR) { }
    }
    return NULL;
}

/* Returns the descriptor that reports (id, process number) as two 64-bit words. */
int32_t hx_spawner_start(void) {
    pthread_t t;
    if (pipe2(told, O_CLOEXEC)) return -1;
    if (fcntl(told[0], F_SETFL, O_NONBLOCK)) return -1;
    if (pthread_create(&t, NULL, spawner, NULL)) return -1;
    pthread_detach(t);
    return told[0];
}

/* Ask for a worker. args holds the arguments, each ended by a zero byte; the
 * first is the program to run. Returns the host's end of its socket, or -1. */
int32_t hx_spawn(uint64_t id, const uint8_t *args, size_t n, int32_t program) {
    int v[2];
    if (n == 0 || n > ARGS || args[n - 1] != 0) return -1;
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, v)) return -1;
    if (fcntl(v[0], F_SETFL, O_NONBLOCK) || fcntl(v[1], F_SETFL, O_NONBLOCK)) goto failed;
    pthread_mutex_lock(&lock);
    if (tail - head >= QUEUE) {
        pthread_mutex_unlock(&lock);
        goto failed;
    }
    struct request *r = &queue[tail % QUEUE];
    r->sock = v[1];
    r->program = program;
    r->id = id;
    r->n = n;
    memcpy(r->args, args, n);
    tail++;
    pthread_cond_signal(&wake);
    pthread_mutex_unlock(&lock);
    return v[0];
failed:
    close(v[0]);
    close(v[1]);
    return -1;
}

/* -1 still running, 0..255 exit status, 1000+n killed by signal n, -2 not ours. */
int64_t hx_wait(int64_t pid) {
    int st = 0;
    for (;;) {
        pid_t r = waitpid((pid_t)pid, &st, WNOHANG);
        if (r < 0 && errno == EINTR) continue;
        if (r < 0) return -2;
        if (r == 0) return -1;
        break;
    }
    if (WIFEXITED(st)) return WEXITSTATUS(st);
    if (WIFSIGNALED(st)) return 1000 + WTERMSIG(st);
    return -1;
}

void hx_kill(int64_t pid) {
    if (pid > 1) kill((pid_t)pid, SIGKILL);
}

/* Processor time a process has used, in milliseconds; 0 if it cannot be read. */
uint64_t hx_cpu_ms(int64_t pid) {
    clockid_t c;
    struct timespec t;
    if (pid <= 1 || clock_getcpuclockid((pid_t)pid, &c) || clock_gettime(c, &t)) return 0;
    return (uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u;
}

/* Called by a worker on itself before it reads a job. Soft and hard limits are
 * both lowered, so it cannot raise them again. */
int32_t hx_worker_setup(uint32_t memory_mb) {
    struct rlimit r;
    r.rlim_cur = r.rlim_max = (rlim_t)memory_mb * 1048576u;
    if (setrlimit(RLIMIT_DATA, &r)) return -1;
    r.rlim_cur = r.rlim_max = 0;
    setrlimit(RLIMIT_CORE, &r);
    if (prctl(PR_SET_PDEATHSIG, SIGKILL)) return -1;
    if (getppid() == 1) _exit(0);
    errno = 0;
    if (nice(5) == -1 && errno) return -1;
    int fd = open("/proc/self/oom_score_adj", O_WRONLY | O_CLOEXEC);
    if (fd >= 0) {
        if (write(fd, "1000", 4) != 4) { /* best effort */ }
        close(fd);
    }
    return 0;
}

static int make_all(char *path) {
    for (char *p = path + 1; *p; p++)
        if (*p == '/') {
            *p = 0;
            int bad = mkdir(path, 0700) && errno != EEXIST;
            *p = '/';
            if (bad) return -1;
        }
    return mkdir(path, 0700) && errno != EEXIST ? -1 : 0;
}

/* The folder for data (kind 0) or caches (kind 1) of this user, made if needed:
 * $XDG_DATA_HOME or ~/.local/share, $XDG_CACHE_HOME or ~/.cache, then /syringe.
 * Returns its length, or -1. */
int64_t hx_user_dir(uint32_t kind, uint8_t *out, size_t cap) {
    char dir[PATH_MAX];
    const char *base = getenv(kind ? "XDG_CACHE_HOME" : "XDG_DATA_HOME");
    const char *home = getenv("HOME");
    int n;
    if (base && base[0] == '/') n = snprintf(dir, sizeof dir, "%s/syringe", base);
    else if (home && home[0] == '/') n = snprintf(dir, sizeof dir, "%s/%s/syringe", home, kind ? ".cache" : ".local/share");
    else return -1;
    if (n <= 0 || (size_t)n >= sizeof dir || (size_t)n > cap || make_all(dir)) return -1;
    memcpy(out, dir, (size_t)n);
    return n;
}

uint32_t hx_cores(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n < 1 ? 1 : n > 1024 ? 1024 : (uint32_t)n;
}
