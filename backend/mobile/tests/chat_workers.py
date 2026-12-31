"""Temporary profiles for tests that admit phone conversations."""
from contextlib import contextmanager
import tempfile
import threading


def join_chat_workers(timeout=10):
    """A reply is readable just before its worker closes state.db; Windows cannot delete an open file."""
    for thread in threading.enumerate():
        if thread.name == 'axx-mobile-chat':
            thread.join(timeout)


@contextmanager
def chat_profile():
    with tempfile.TemporaryDirectory() as directory:
        try:
            yield directory
        finally:
            join_chat_workers()
