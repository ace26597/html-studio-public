"""A throwaway studio for the real-browser run: the interface as it is live, the gate's keys from a file.

    python serve.py <data folder> <folder of the built interface> <port> <the gate's public key, a JWK file>
"""
import dataclasses
import json
import runpy
import sys
from pathlib import Path

import studio2_server.access as access
import studio2_server.config as config

data, dist, port, jwk = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3], json.loads(Path(sys.argv[4]).read_text())
access._fetch_keys = lambda url: {"keys": [jwk]}        # the one thing replaced: where the gate's keys come from
_from_env = config.Settings.from_env
config.Settings.from_env = classmethod(lambda cls, **kw: dataclasses.replace(_from_env(**kw), web_dist=dist))
sys.argv = ["studio2_server", "--port", port, "--data", data]
runpy.run_module("studio2_server", run_name="__main__")
