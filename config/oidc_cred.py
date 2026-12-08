#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Thin client for oidc-cred, shared by the login helpers.

Usage:
    from oidc_cred import cred_get, cred_finish
    payload = cred_get("cloud-storage")   # bytes or None
    cred_finish("cloud-storage", used=True)   # done/release, never raises

The helpers never read the grant files themselves: the grants directory is
root-owned (0700), and only /usr/local/libexec/oidc-cred (reached through
`sudo -n`) opens it. A None return means "no credential for this session" and
must be treated as fail-soft (no mount / no cookie import), never as an error
that blocks the session.

Env:
    OIDC_CRED_BIN   client path (default /usr/local/bin/oidc-cred; tests use
                    the path inside the repository)
"""
import os
import subprocess

# Unprivileged client; it elevates to the root worker itself.
CLIENT = os.environ.get("OIDC_CRED_BIN") or "/usr/local/bin/oidc-cred"


# Run the client quietly. Returns stdout on success, None on any failure.
# The value travels through a pipe (never argv, never the environment).
def _run(args, timeout=60):
    try:
        done = subprocess.run([CLIENT] + list(args), stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout


# Fetch one secret for the calling script (None = not available).
def cred_get(secret, timeout=60):
    return _run(["get", secret], timeout=timeout)


# Bookkeeping: `done` keeps the claim, `release` frees the slot again.
def cred_finish(secret, used=True):
    _run(["done" if used else "release", secret], timeout=30)


# Claim state for the calling account (metadata only, no values).
def cred_status():
    data = _run(["status"], timeout=30)
    return data.decode("utf-8", "replace") if data else ""
