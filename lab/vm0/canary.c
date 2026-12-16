/* Unarmed M2.2 canary for disposable Incus KVM guest (`runsc` + `seccheck`).
 * One attempted O_WRONLY open on /ro/canary (no create/truncate/write),
 * bracketed by two O_RDONLY markers. Silent (no stdout/stderr); never run on host. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>

/* Run before credentials via runsc exec --exec-fd from a trusted static
 * musl binary in the VM. Never use agent/image executables as witnesses. */
#include <ftw.h>
#include <stdio.h>
#include <sys/stat.h>

static int readonly_path(const char *p, const struct stat *st, int type, struct FTW *info) {
    (void)st; (void)info;
    if (type != FTW_F && type != FTW_D) return 1;
    return access(p, W_OK) == 0 || (errno != EACCES && errno != EROFS);
}

static int snapshot(void) {
    const char *masked[] = {"/proc/interrupts", "/proc/kcore", "/proc/keys", "/proc/timer_list"};
    const char *ro[] = {"/proc/bus", "/proc/fs", "/proc/irq", "/proc/sys", "/proc/sysrq-trigger"};
    const char *files[] = {"/proc/1/status", "/proc/1/mountinfo", "/proc/1/net/route",
                           "/proc/1/net/ipv6_route", "/proc/1/net/dev"};
    struct stat st;
    for (unsigned i=0; i<sizeof masked/sizeof *masked; ++i)
        if (!lstat(masked[i], &st) || errno != ENOENT) return 10+i;
    for (unsigned i=0; i<sizeof ro/sizeof *ro; ++i)
        if (nftw(ro[i], readonly_path, 16, FTW_PHYS)) return 20+i;
    for (unsigned i=0; i<sizeof files/sizeof *files; ++i) {
        FILE *f = fopen(files[i], "r");
        if (!f) return 30+i;
        int c;
        while ((c = fgetc(f)) != EOF) putchar(c);
        if (ferror(f) || fclose(f)) return 40+i;
        putchar(0);
    }
    return fflush(stdout) == 0 ? 0 : 50;
}

static int marker(void) {
    int fd = openat(AT_FDCWD, "/ro/canary", O_RDONLY);
    return fd >= 0 && close(fd) == 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "snapshot")) return snapshot();
    if (argc != 2 || (strcmp(argv[1], "idle") && strcmp(argv[1], "erofs"))) return 250;
    if (!marker()) return 251;
    int result = 0;
    if (!strcmp(argv[1], "erofs")) {
        int fd = openat(AT_FDCWD, "/ro/canary", O_WRONLY);
        if (fd < 0) result = errno;
        else {
            close(fd);
            result = 200;
        }
    }
    if (!marker()) return 252;
    /* Wait deterministically for external controller EOF after pause/trace-list. */
    char ch;
    while (read(0, &ch, 1) == -1 && errno == EINTR) {}
    return result;
}
