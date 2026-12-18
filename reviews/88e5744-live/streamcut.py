"""Host: run the real host client, but drop the provider connection on one model call after a few reads.
This emulates a link lost mid-stream: the client sees IncompleteRead and Radiance sees a client disconnect.
Usage (repository root): python3 -B <this> CALL READS -- --vm local:<run VM> --run-id <id> [--suite]"""
import http.client, socket, sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from tools import m2_d1_spike as spike  # noqa: E402

call, reads, rest = int(sys.argv[1]), int(sys.argv[2]), sys.argv[sys.argv.index("--") + 1:]
posts, request, getresponse = [0], http.client.HTTPConnection.request, http.client.HTTPConnection.getresponse


def counted(self, method, url, *a, **k):
    if method == "POST" and url == "/v1/chat/completions":
        posts[0] += 1
        self.cut_after = reads if posts[0] == call else None
    return request(self, method, url, *a, **k)


def cutting(self):
    sock, resp = self.sock, getresponse(self)
    if getattr(self, "cut_after", None) is not None:
        left, read1 = [self.cut_after], resp.read1

        def read_or_cut(size=-1):
            if left[0] <= 0:
                sock.shutdown(socket.SHUT_RDWR)
                print(f"streamcut: dropped call {call} after {reads} reads", file=sys.stderr)
                raise http.client.IncompleteRead(b"")
            left[0] -= 1
            return read1(size)
        resp.read1 = read_or_cut
    return resp


http.client.HTTPConnection.request, http.client.HTTPConnection.getresponse = counted, cutting
spike.main(["pi", *rest])
