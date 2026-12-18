#!/bin/sh
# Guest: build-copy egress check. Internet must work, host bridge and home LAN must not.
probe() {  # label, url, expectation (open|closed)
    code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$4" "$2" 2>/dev/null) || code=fail
    case "$3:$code" in
        open:2??|open:3??|closed:fail|closed:000) verdict=PASS ;;
        *) verdict=FAIL ;;
    esac
    echo "$verdict $1 -> $code (want $3)"
}
probe "pypi.org (internet)" https://pypi.org/simple/hermes-agent/ open 20
probe "files.pythonhosted.org (internet)" https://files.pythonhosted.org/ open 20
probe "host bridge :8000 (Radiance)" http://10.17.171.1:8000/health closed 5
probe "host LAN address :8000" http://10.74.127.192:8000/health closed 5
probe "home LAN gateway" http://10.74.127.186/ closed 5
probe "link-local metadata" http://169.254.169.254/ closed 5
ip -4 route show default
