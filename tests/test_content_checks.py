#!/usr/bin/env python3

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from content_checks import SITE_TIMEZONE, validate_source  # noqa: E402

NOW = datetime(2026, 12, 28, 12, 0, 0, tzinfo=SITE_TIMEZONE)
VALID_POST = """---
title: 赤壁赋
date: 2023-10-01 08:00:00 +0800
categories: [古文]
tags: [赋,苏轼]
comments: true
img_path: /img/古文
---

![赤壁图](赤壁图.png)

壬戌之秋，七月既望。
"""


class ContentChecksTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.posts = self.root / "_posts" / "古文"
        self.posts.mkdir(parents=True)
        self.write_post(VALID_POST)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_post(self, content: str, name: str = "2023-10-01-赤壁赋.md") -> Path:
        path = self.posts / name
        path.write_text(content, encoding="utf-8")
        return path

    def validate(self, cdn_root: Path | None = None):
        return validate_source(self.root, cdn_root=cdn_root, now=NOW)

    def test_valid_content_and_local_cdn_image(self) -> None:
        image = self.root / "myCDN" / "img" / "古文" / "赤壁图.png"
        image.parent.mkdir(parents=True)
        image.write_bytes(b"original-image")
        stats, errors = self.validate(self.root / "myCDN")
        self.assertEqual([], errors)
        self.assertEqual(1, stats["posts"])
        self.assertEqual(1, stats["cdn_files"])

    def test_future_date_and_filename_mismatch_are_rejected(self) -> None:
        self.write_post(VALID_POST.replace("2023-10-01 08:00:00", "2027-01-01 08:00:00"))
        _, errors = self.validate()
        self.assertTrue(any("未来文章" in error for error in errors))
        self.assertTrue(any("日期不一致" in error for error in errors))

    def test_duplicate_permalink_is_rejected(self) -> None:
        duplicate = VALID_POST.replace("2023-10-01 08:00:00", "2023-10-02 08:00:00")
        self.write_post(duplicate, "2023-10-02-赤壁赋.md")
        _, errors = self.validate()
        self.assertTrue(any("永久链接" in error for error in errors))

    def test_missing_alt_and_wrong_image_directory_are_rejected(self) -> None:
        self.write_post(VALID_POST.replace("![赤壁图]", "![]").replace("/img/古文", "/img/其他"))
        _, errors = self.validate()
        self.assertTrue(any("替代文字" in error for error in errors))
        self.assertTrue(any("img_path 应为" in error for error in errors))

    def test_taxonomy_spelling_variants_are_rejected(self) -> None:
        variant = VALID_POST.replace("2023-10-01 08:00:00", "2023-10-02 08:00:00")
        variant = variant.replace("title: 赤壁赋", "title: 后赤壁赋").replace("苏轼", "苏 轼")
        self.write_post(variant, "2023-10-02-后赤壁赋.md")
        _, errors = self.validate()
        self.assertTrue(any("疑似重复" in error for error in errors))

    def test_malformed_categories_and_empty_description_are_rejected(self) -> None:
        malformed = VALID_POST.replace("categories: [古文]", "categories: 古文")
        malformed = malformed.replace("img_path:", 'description: ""\nimg_path:')
        self.write_post(malformed)
        _, errors = self.validate()
        self.assertTrue(any("categories 格式错误" in error for error in errors))
        self.assertTrue(any("description 如填写则不能为空" in error for error in errors))

    def test_missing_local_cdn_image_is_rejected(self) -> None:
        _, errors = self.validate(self.root / "myCDN")
        self.assertTrue(any("本地原图不存在" in error for error in errors))

    def test_duplicate_front_matter_key_is_rejected(self) -> None:
        self.write_post(VALID_POST.replace("title: 赤壁赋", "title: 赤壁赋\ntitle: 重复标题"))
        _, errors = self.validate()
        self.assertTrue(any("字段重复" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
