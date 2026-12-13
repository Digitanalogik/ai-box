"""Read-only check of selected gVisor source files from a LOCAL tree, never executing them."""
from pathlib import Path
import hashlib, json, re, sys
from vm0a_review import RAW_CONTEXT, raw_lines, projected_metadata
def run(root):
    sources = {}
    def read(rel):
        raw = (root / rel).read_bytes()
        sources[rel] = hashlib.sha256(raw).hexdigest()
        return raw.decode()
    def ordered(src, *markers):
        pos = -1
        for marker in markers:
            pos = src.index(marker, pos + 1)
    amd = read("pkg/sentry/seccheck/metadata_amd64.go")
    ordered(amd, 'const lastSyscallInTable = 471','for i := 0; i <= lastSyscallInTable; i++','addRawSyscallPoint(uintptr(i))')
    md = read('pkg/sentry/seccheck/metadata.go')
    fields = re.findall(r'Name:\s+"([^"]+)"', md.split('var defaultContextFields = []FieldDesc{', 1)[1].split('\n}',1)[0])
    assert '|'.join(fields) == RAW_CONTEXT
    ordered(md,'func addRawSyscallPoint(', 'fmt.Sprintf("sysno/%d", sysno), nil)', 'func addSyscallPointHelper(', 'path.Join("syscall", name, "enter")', 'defaultContextFields', 'path.Join("syscall", name, "exit")', 'defaultContextFields')
    ordered(read('runsc/cmd/trace/trace.go'), 'seccheck.Initialize()')
    ordered(read('runsc/cmd/trace/metadata.go'), 'len(seccheck.Points)', 'range points', 'Name: %s, optional fields: [%s], context fields: [%s]\\n', 'strings.Join(ctxFields, "|")')
    ordered(read('runsc/sandbox/sandbox.go'),'args.SinkFiles, err = initConf.Setup()', 's.createSandboxProcess(conf, args)', 'donations.DonateAndClose("sink-fds", args.SinkFiles...)')
    ordered(read('runsc/boot/sentryapi/seccheck.go'),'func (c *InitConfig) Setup()', 'seccheck.SetupSinks(c.TraceSession.Sinks)')
    ordered(read('pkg/sentry/seccheck/config.go'), 'func SetupSinks(', 'setupSink(sink)', 'return sink.Setup(config.Config)')
    ordered(read('pkg/sentry/seccheck/sinks/remote/remote.go'), 'Setup: setupSink','func setupSink(', 'return setup(addr)', 'unix.SOCK_SEQPACKET', 'unix.Connect(', 'f.Write(out)', 'f.Read(in)')
    return dict(observation='local_source_only', expected_commit='45c1d7d9be43d6c6f93656c5abe3b507d6073f59', source_sha256=sources, raw_lines=len(raw_lines()), raw_line_bytes=sum(len(s.encode()) for s in raw_lines()), projected_fixture_bytes=len(projected_metadata().encode()), runtime_verified=False)
if __name__ == '__main__':
    print(json.dumps(run(Path(sys.argv[1])),indent=2))
