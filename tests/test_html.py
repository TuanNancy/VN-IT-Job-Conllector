from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from job_collector.crawling.html import (
    extract_anchor_metadata,
    extract_anchors,
    extract_data_url_titles,
    extract_first_h1,
    extract_json_ld,
    iter_json_ld_dicts,
)


class HtmlExtractionTests(unittest.TestCase):
    def test_extracts_anchor_href_and_visible_text(self) -> None:
        anchors = extract_anchors('<a href="/job"><strong>Backend</strong> Engineer</a>')

        self.assertEqual(anchors, [("/job", "Backend Engineer")])

    def test_extracts_first_visible_h1(self) -> None:
        title = extract_first_h1("<h1>  Backend <span>Engineer</span> </h1><h1>Ignored</h1>")

        self.assertEqual(title, "Backend Engineer")

    def test_extracts_accessible_anchor_metadata(self) -> None:
        anchors = extract_anchor_metadata(
            '<a href="?page=2" rel="next" aria-label="Next page" title="Page 2"><span>Next</span></a>'
        )

        self.assertEqual(anchors[0].href, "?page=2")
        self.assertEqual(anchors[0].text, "Next")
        self.assertEqual(anchors[0].rel, "next")
        self.assertEqual(anchors[0].aria_label, "Next page")
        self.assertEqual(anchors[0].title, "Page 2")

    def test_extracts_visible_title_from_data_url_element(self) -> None:
        titles = extract_data_url_titles(
            '<h3 data-search--job-selection-target="jobTitle" data-url="/it-jobs/backend-engineer-1234"> Backend Engineer </h3>'
        )

        self.assertEqual(titles, [("/it-jobs/backend-engineer-1234", "Backend Engineer")])

    def test_iter_json_ld_dicts_descends_top_level_jsonld_arrays(self) -> None:
        documents = list(
            iter_json_ld_dicts(
                extract_json_ld(
                    '<script type="application/ld+json">[{"@type":"JobPosting","title":"Backend Engineer"}]</script>'
                )
            )
        )

        self.assertEqual(documents, [{"@type": "JobPosting", "title": "Backend Engineer"}])


if __name__ == "__main__":
    unittest.main()
