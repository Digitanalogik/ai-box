/* Adapted from Claude's VM-0. Compile only. For a future disposable guest.
 * One attempted open with no create, truncate or write. The two read-only
 * markers bracket the observation window. No agent, output or network. */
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
