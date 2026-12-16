/* Unarmed M2.2 canary for disposable Incus KVM guest (`runsc` + `seccheck`).
 * One attempted O_WRONLY open on /ro/canary (no create/truncate/write),
 * bracketed by two O_RDONLY markers. Silent (no stdout/stderr); never run on host. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>

static int marker(void) {
    int fd = openat(AT_FDCWD, "/ro/canary", O_RDONLY);
    return fd >= 0 && close(fd) == 0;
}

int main(int argc, char **argv) {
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
