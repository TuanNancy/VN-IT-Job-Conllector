from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.crawling.fetcher import FetchResponse
from job_collector.crawling.robots import RobotsPolicy


class RobotsFetcher:
    def __init__(self, response: FetchResponse | Exception) -> None:
        self.response = response
        self.calls = 0

    def fetch(self, url: str, timeout: int) -> FetchResponse:
        self.calls += 1
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def robots_response(body: str, *, status: int | None = 200, content_type: str | None = "text/plain") -> FetchResponse:
    return FetchResponse(
        url="https://example.com/robots.txt",
        html=body,
        status=status,
        content_type=content_type,
    )


class RobotsPolicyTests(unittest.TestCase):
    def test_valid_text_policy_is_cached_and_honors_disallow_rules(self) -> None:
        fetcher = RobotsFetcher(robots_response("User-agent: *\nDisallow: /private\nAllow: /"))
        policy = RobotsPolicy("https://example.com", "TestBot", fetcher.fetch)

        self.assertTrue(policy.allows("https://example.com/jobs", 10))
        self.assertFalse(policy.allows("https://example.com/private/job", 10))
        self.assertEqual(fetcher.calls, 1)

    def test_invalid_robots_responses_are_denied(self) -> None:
        invalid_responses = {
            "missing status": robots_response("User-agent: *\nAllow: /", status=None),
            "redirect": robots_response("User-agent: *\nAllow: /", status=302),
            "html type": robots_response("User-agent: *\nAllow: /", content_type="text/html"),
            "html body": robots_response("<!doctype html><html><body>challenge</body></html>"),
            "malformed": robots_response("Allow: /"),
            "empty user agent": robots_response("User-agent:\nAllow: /"),
        }

        for name, response in invalid_responses.items():
            with self.subTest(name=name):
                fetcher = RobotsFetcher(response)
                policy = RobotsPolicy("https://example.com", "TestBot", fetcher.fetch)

                self.assertFalse(policy.allows("https://example.com/jobs", 10))
                self.assertFalse(policy.allows("https://example.com/jobs", 10))
                self.assertEqual(fetcher.calls, 1)

    def test_fetch_error_is_denied_and_cached(self) -> None:
        fetcher = RobotsFetcher(RuntimeError("connection failed"))
        policy = RobotsPolicy("https://example.com", "TestBot", fetcher.fetch)

        self.assertFalse(policy.allows("https://example.com/jobs", 10))
        self.assertFalse(policy.allows("https://example.com/jobs", 10))
        self.assertEqual(fetcher.calls, 1)

    def test_utf8_bom_before_a_valid_user_agent_is_accepted(self) -> None:
        fetcher = RobotsFetcher(robots_response("\ufeffUser-agent: *\nAllow: /"))
        policy = RobotsPolicy("https://example.com", "TestBot", fetcher.fetch)

        self.assertTrue(policy.allows("https://example.com/jobs", 10))
        self.assertEqual(fetcher.calls, 1)


if __name__ == "__main__":
    unittest.main()
