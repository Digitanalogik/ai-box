"""VM root, experiment only: add --ulimit nproc=N:N to the held sandbox container (VM copy only).
Restore orchestrator/docker_driver.py from `git archive` afterwards."""
import pathlib, sys
p = pathlib.Path("/root/p21/orchestrator/docker_driver.py")
s = p.read_text()
old = '            "--user", f"{spec.uid}:{spec.gid}",\n            "--pids-limit", "128",\n'
assert s.count(old) == 1, "held container flags changed"
p.write_text(s.replace(old, old + f'            "--ulimit", "nproc={int(sys.argv[1])}:{int(sys.argv[1])}",\n'))
print("held container now gets --ulimit nproc=%d" % int(sys.argv[1]))
