/* For the tests only, loaded into the host with LD_PRELOAD: it keeps a copy of
 * every file of a folder as it was when it was last synced. After the host has
 * been killed, the test puts these copies in the place of the files, which is
 * what a power failure may leave. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

/* Where the copy of a path goes, if it is in the folder that is watched. */
static int shadow(const char *path, char *out, size_t cap) {
    const char *dir = getenv("POWERCUT_DIR"), *to = getenv("POWERCUT_SHADOW");
    if (!dir || !to || strncmp(path, dir, strlen(dir)) || path[strlen(dir)] != '/') return 0;
    return snprintf(out, cap, "%s/%s", to, path + strlen(dir) + 1) < (int)cap;
}

static void copy(const char *from, const char *to) {
    char temporary[PATH_MAX + 8], chunk[65536];
    snprintf(temporary, sizeof temporary, "%s~", to);
    int a = open(from, O_RDONLY), b = open(temporary, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    ssize_t n = -1;
    if (a >= 0 && b >= 0)
        while ((n = read(a, chunk, sizeof chunk)) > 0)
            if (write(b, chunk, (size_t)n) != n) n = -1;
    if (a >= 0) close(a);
    if (b >= 0) close(b);
    if (n == 0) rename(temporary, to);
}

static void synced(int fd) {
    char link_name[64], path[PATH_MAX], to[PATH_MAX];
    struct stat st;
    snprintf(link_name, sizeof link_name, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link_name, path, sizeof path - 1);
    if (n <= 0 || fstat(fd, &st) || !S_ISREG(st.st_mode)) return;
    path[n] = 0;
    if (!shadow(path, to, sizeof to)) return;
    pthread_mutex_lock(&lock);
    copy(path, to);
    pthread_mutex_unlock(&lock);
}

int fsync(int fd) {
    int (*real)(int) = (int (*)(int))dlsym(RTLD_NEXT, "fsync");
    int r = real(fd);
    if (r == 0) synced(fd);
    return r;
}

int fdatasync(int fd) {
    int (*real)(int) = (int (*)(int))dlsym(RTLD_NEXT, "fdatasync");
    int r = real(fd);
    if (r == 0) synced(fd);
    return r;
}

int link(const char *old, const char *new) {
    int (*real)(const char *, const char *) = (int (*)(const char *, const char *))dlsym(RTLD_NEXT, "link");
    char a[PATH_MAX], b[PATH_MAX];
    int r = real(old, new);
    if (r == 0 && shadow(old, a, sizeof a) && shadow(new, b, sizeof b)) copy(a, b);
    return r;
}

int unlink(const char *path) {
    int (*real)(const char *) = (int (*)(const char *))dlsym(RTLD_NEXT, "unlink");
    char a[PATH_MAX];
    int r = real(path);
    if (r == 0 && shadow(path, a, sizeof a)) real(a);
    return r;
}
