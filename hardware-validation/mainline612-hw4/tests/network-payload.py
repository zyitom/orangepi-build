#!/usr/bin/env python3
"""One bounded TCP exchange with distinct, checked data in each direction."""
import hashlib
import json
import socket
import sys
import time

size = 64 * 1024 * 1024
host_pattern = bytes(range(256)) * 4096
board_pattern = bytes(x ^ 0xa7 for x in range(256)) * 4096

def send(stream, pattern):
    digest = hashlib.sha256()
    for _ in range(size // len(pattern)):
        stream.sendall(pattern)
        digest.update(pattern)
    return digest.hexdigest()

def receive(stream, pattern):
    remaining = size
    digest = hashlib.sha256()
    while remaining:
        chunk = stream.recv(min(remaining, 1024 * 1024))
        if not chunk:
            raise RuntimeError('Premature TCP EOF')
        digest.update(chunk)
        remaining -= len(chunk)
    reference = hashlib.sha256(pattern * (size // len(pattern))).hexdigest()
    assert digest.hexdigest() == reference, 'Payload corruption'
    return reference

start = time.monotonic()
if sys.argv[1] == 'host':
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(('10.0.0.1', 5299))
        server.settimeout(40)
        server.listen(1)
        stream, peer = server.accept()
        assert peer[0] == '10.0.0.2', peer
        with stream:
            stream.settimeout(30)
            forward = send(stream, host_pattern)
            reverse = receive(stream, board_pattern)
else:
    with socket.create_connection(('10.0.0.1', 5299), timeout=15) as stream:
        stream.settimeout(30)
        forward = receive(stream, host_pattern)
        reverse = send(stream, board_pattern)
print(json.dumps({'result': 'PASS', 'role': sys.argv[1],
                  'host_to_board_bytes': size, 'board_to_host_bytes': size,
                  'host_to_board_sha256': forward, 'board_to_host_sha256': reverse,
                  'elapsed_seconds': time.monotonic() - start}))
