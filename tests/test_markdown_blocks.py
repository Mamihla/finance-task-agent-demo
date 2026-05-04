from __future__ import annotations

import unittest

from markdown_blocks import build_markdown_blocks, render_markdown_blocks


class MarkdownBlocksTests(unittest.TestCase):
    def test_table_marker_paragraph_is_merged_into_previous_table_block(self) -> None:
        blocks = build_markdown_blocks(
            "## 核心数据\n\n| 指标 | 数值 |\n| --- | --- |\n| 营收 | 10 |\n\n[资料1][资料2]"
        )

        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["block_type"], "heading")
        self.assertEqual(blocks[1]["block_type"], "table")
        self.assertEqual(blocks[1]["markers"], ["[资料1]", "[资料2]"])

    def test_render_markdown_blocks_keeps_table_markers_as_following_block(self) -> None:
        rendered = render_markdown_blocks(
            [
                {
                    "block_type": "table",
                    "markdown": "| 指标 | 数值 |\n| --- | --- |\n| 营收 | 10 |",
                    "markers": ["[资料1]"],
                }
            ]
        )

        self.assertEqual(
            rendered,
            "| 指标 | 数值 |\n| --- | --- |\n| 营收 | 10 |\n\n[资料1]",
        )


if __name__ == "__main__":
    unittest.main()
