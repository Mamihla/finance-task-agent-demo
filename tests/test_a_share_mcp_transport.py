from __future__ import annotations

import unittest

import anyio
from exceptiongroup import ExceptionGroup

from finance.a_share_mcp_transport import is_transport_cleanup_race


class AShareMCPTransportTests(unittest.TestCase):
    def test_is_transport_cleanup_race_matches_broken_resource_exception_group(self) -> None:
        exc = ExceptionGroup("unhandled errors in a TaskGroup", [anyio.BrokenResourceError()])

        self.assertTrue(is_transport_cleanup_race(exc))

    def test_is_transport_cleanup_race_rejects_timeout_group(self) -> None:
        exc = ExceptionGroup("unhandled errors in a TaskGroup", [TimeoutError("tool timeout")])

        self.assertFalse(is_transport_cleanup_race(exc))


if __name__ == "__main__":
    unittest.main()
