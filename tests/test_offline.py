"""Nothing may use the network to detect, not even the libraries it uses."""
import subprocess
import sys

CODE = """
import socket
calls = []
def refuse(*args, **kwargs):
    calls.append(args)
    raise OSError("no network in this test")
socket.socket.connect = socket.getaddrinfo = socket.create_connection = refuse
from offline_anonymizer import Dictionary, Prefilter
text = "Laura Martínez, laura@example.com, 612 345 678, 12345678Z, 2001:db8::1"
hidden = Prefilter(Dictionary()).hide(text)
assert hidden.restore(hidden.data) == text and len(hidden.mapping) == 5, hidden.count()
assert not calls, calls
"""


def test_detection_does_not_use_the_network():
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", CODE], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
