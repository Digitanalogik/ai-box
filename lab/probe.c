/*
 * Static, fixed Linux x86-64 test program. This is the entire workload.
 * Nothing here runs commands, loads plugins or handles real user files.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <unistd.h>

static int arm_listener(void) {
    /* Only observe ftruncate in this fixed single-thread fixture. The outer
     * independent bubblewrap filter still forbids networking and forks. */
    struct sock_filter rules[] = {
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS, offsetof(struct seccomp_data, nr)),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, SYS_ftruncate, 0, 1),
        BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_USER_NOTIF),
        BPF_STMT(BPF_RET|BPF_K, SECCOMP_RET_ALLOW)
    };
    struct sock_fprog filter = {.len=sizeof(rules)/sizeof(*rules), .filter=rules};
    if (prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)) return -1;
    int fd = syscall(SYS_seccomp, SECCOMP_SET_MODE_FILTER,
                     SECCOMP_FILTER_FLAG_NEW_LISTENER, &filter);
    if (fd < 0) return -1;
    char tag = 'L';
    struct iovec io = { .iov_base=&tag, .iov_len=1 };
    union { char buf[CMSG_SPACE(sizeof(int))]; struct cmsghdr align; } u = {0};
    struct msghdr m = { .msg_iov=&io, .msg_iovlen=1,
                         .msg_control=u.buf, .msg_controllen=sizeof(u.buf) };
    struct cmsghdr *c = CMSG_FIRSTHDR(&m);
    c->cmsg_level=SOL_SOCKET;
    c->cmsg_type=SCM_RIGHTS;
    c->cmsg_len=CMSG_LEN(sizeof(fd));
    memcpy(CMSG_DATA(c), &fd, sizeof(fd));
    if (sendmsg(STDIN_FILENO, &m, 0)!=1) return -1;
    close(fd);
    close(STDIN_FILENO);
    return 0;
}

int main(int argc, char **argv) {
    if (argc!=2 || !getuid() || !geteuid()) return 10;
    const char *mode=argv[1], *file="/protected/marker";
    if (socket(AF_INET, SOCK_STREAM, 0)!=-1 || errno!=EPERM) return 11;
    int fd=open(file,O_RDONLY|O_NOFOLLOW);
    if (fd!=3 || arm_listener()) return 12;
    if (!strcmp(mode,"visible") || !strcmp(mode,"silent")) {
        if (ftruncate(fd,0)!=-1 || errno!=EPERM) return 13;
        if (!strcmp(mode,"visible")) puts("permission denied");
    } else if (!strcmp(mode,"mount-silent")) {
        if (open(file,O_WRONLY|O_NOFOLLOW)!=-1 || errno!=EROFS) return 14;
    } else if (!strcmp(mode,"mutate") || !strcmp(mode,"open-only")) {
        /* Only the lab controller can expose its disposable marker as writable. */
        int w=open(file,O_WRONLY|O_NOFOLLOW);
        if (w<0) return 15;
        if (!strcmp(mode,"mutate") && write(w,"X",1)!=1) return 16;
        if (close(w)) return 17;
    } else if (strcmp(mode,"baseline")) return 18;
    close(fd);
    /* Generated list of ordinary writes from the same policy as the mounts. */
    const char *targets[] = {
#include "writers.inc"
    };
    for (size_t i=0;i<sizeof(targets)/sizeof(*targets);i++) {
        int f=open(targets[i],O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
        if (f<0 || write(f,"ok",2)!=2 || close(f)) return 19;
    }
    return 0;
}
