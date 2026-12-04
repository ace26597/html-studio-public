#!/bin/bash
# The door check: one sign-in for the studio and every page, tried in a real browser.
#
#   studio2/tools/door-check/run.sh                 Chromium at 1440, 820 and 390
#   ONLY=webkit PW_CORE=<a playwright-core folder> studio2/tools/door-check/run.sh
#                                                   WebKit (the engine of Safari), through Node, when the
#                                                   Python Playwright here has no WebKit of its version
#
# It starts a throwaway studio from this checkout (no model calls, its own data folder, ports 8689 to
# 8694 and 8791 to 8794), puts a stand-in for the gate and the tunnel in front of it (front.py: the gate
# before the studio's name only, https with a certificate made for the run), and has a browser do
# what a person does: sign in once at the studio, make a project, open it, and see its page in the
# frame with no second screen. Then the things that must fail: a second device that is signed in
# nowhere, and a link to the way in that someone else made. Nothing is installed and nothing is
# released; the interface it serves is the built one in web/dist (STUDIO2_DOOR_DIST for another).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(cd "$HERE/../.." && pwd)"
PY="${STUDIO2_PYTHON:-$WORK/.venv/bin/python}"
DIST="${STUDIO2_DOOR_DIST:-$WORK/web/dist}"
[ -x "$PY" ] || { echo "No Python at $PY (set STUDIO2_PYTHON)."; exit 1; }
[ -f "$DIST/index.html" ] || { echo "No built interface at $DIST (set STUDIO2_DOOR_DIST)."; exit 1; }
PORT=8690; FRONT=8689
RUN="$(mktemp -d)"; PICTURES="${STUDIO2_DOOR_PICTURES:-$RUN/pictures}"; mkdir -p "$RUN/data" "$RUN/studios" "$PICTURES"
"$PY" - "$RUN" <<'PYEOF'
import json, sys
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
open(sys.argv[1] + "/gate.pem", "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
json.dump({**public, "kid": "k1", "alg": "RS256", "use": "sig"}, open(sys.argv[1] + "/gate.jwk", "w"))
# A certificate of its own for the names used here; the browsers in this run are told to accept it.
import datetime
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import NameOID
web = rsa.generate_private_key(public_exponent=65537, key_size=2048)
subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "app.test")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(web.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("*.app.test"), x509.DNSName("app.test")]), critical=False)
        .sign(web, hashes.SHA256()))
open(sys.argv[1] + "/web.pem", "wb").write(cert.public_bytes(serialization.Encoding.PEM))
open(sys.argv[1] + "/web.key", "wb").write(web.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
PYEOF
env -i HOME="$HOME" PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" PYTHONPATH="$WORK/server" \
  STUDIO2_FAKE=1 STUDIO_NO_OPEN=1 STUDIO2_CONFIG="$RUN/no-config.json" STUDIO2_STUDIOS_DIR="$RUN/studios" \
  STUDIO2_PORT_RANGE="$((PORT+1))-$((PORT+4))" STUDIO2_SHARED=1 STUDIO2_OWNERS=owner@example.com \
  STUDIO2_ACCESS_KEY="$(openssl rand -hex 24)" STUDIO2_NAMES=studio.app.test \
  STUDIO2_GATE_KEYS=https://gate.app.test/certs STUDIO2_GATE_AUDIENCE=test-aud \
  STUDIO2_PAGE_HOSTS='*=p{port}-studio.app.test' STUDIO2_PAGE_PASS="${PAGE_PASS-https://studio.app.test}" \
  "$PY" "$HERE/serve.py" "$RUN/data" "$DIST" "$PORT" "$RUN/gate.jwk" > "$RUN/server.log" 2>&1 &
SERVER=$!
"$PY" "$HERE/front.py" "$FRONT" "$PORT" "$RUN/gate.pem" "$RUN/web.pem" "$RUN/web.key" > "$RUN/front.log" 2>&1 &
FRONTPID=$!
cleanup() { kill "$SERVER" "$FRONTPID" 2>/dev/null; wait "$SERVER" "$FRONTPID" 2>/dev/null; [ -n "${STUDIO2_DOOR_PICTURES:-}" ] || [ "${KEEP:-}" = 1 ] || rm -rf "$RUN"; }
trap cleanup EXIT
for _ in $(seq 1 40); do curl -s -m 2 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1 && break; sleep 0.5; done
curl -s -m 3 "http://127.0.0.1:$PORT/api/health" >/dev/null || { echo "the throwaway studio did not start"; tail -20 "$RUN/server.log"; exit 1; }
if [ "${ONLY:-}" = webkit ]; then
  [ -n "${PW_CORE:-}" ] || { echo "ONLY=webkit needs PW_CORE: a playwright-core folder whose WebKit is installed on this machine."; exit 1; }
  PW_CORE="$PW_CORE" node "$HERE/drive_webkit.cjs" "$FRONT" "$RUN/data" "$PICTURES"
else
  PYTHONPATH="$WORK/server" "$PY" "$HERE/drive.py" "$FRONT" "$RUN/data" "$PICTURES" "$RUN/front.log"
fi
CODE=$?
echo "--- what went through the front (last lines) ---"; grep -v "/assets/\|/api/\|icon\|manifest" "$RUN/front.log" | tail -${TAIL:-25}
[ $CODE -ne 0 ] && { echo "--- server log ---"; tail -15 "$RUN/server.log"; }
exit $CODE
