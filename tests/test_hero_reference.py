import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from hero_reference import load_index, lookup, normalize
from public_assets import hero_badge


DEFAULT_ALIASES = object()


def row(name="测试英雄", hero_id=1, aliases=DEFAULT_ALIASES, file=None):
    return {
        "name": name,
        "hero_id": hero_id,
        "aliases": [] if aliases is DEFAULT_ALIASES else aliases,
        "file": f"assets/heroes/{hero_id}.jpg" if file is None else file,
    }


class HeroReferenceTests(unittest.TestCase):
    def write_index(self, directory, rows):
        index_path = Path(directory) / "assets" / "recognition" / "hero-index.json"
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(
            json.dumps({"heroes": rows}, ensure_ascii=False), encoding="utf8"
        )
        return Path(directory)

    def test_exact_name_takes_priority_over_another_heros_alias(self):
        skill_dir = Path(tempfile.gettempdir()) / "hero-reference-lookup"
        document = {
            "heroes": [
                row("精确名称", 1),
                row("别的英雄", 2, aliases=["精确名称"]),
            ]
        }

        result = lookup(document, "精确名称", skill_dir)

        self.assertEqual(result["status"], "exact")
        self.assertEqual([item["hero_id"] for item in result["candidates"]], [1])

    def test_nfkc_and_parentheses_match_yuanflow_alias(self):
        document = {
            "heroes": [row("坦克形态", 581, aliases=["元流之子（坦克）"])]
        }

        self.assertEqual(normalize("Ａ元流之子（坦克）"), "A元流之子·坦克")
        result = lookup(document, "元流之子(坦克)", Path(tempfile.gettempdir()))

        self.assertEqual(result["status"], "alias")
        self.assertEqual(result["candidates"][0]["hero_id"], 581)

    def test_unknown_name_is_not_guessed(self):
        document = {"heroes": [row("妲己", 109, aliases=["九尾"])]}

        result = lookup(document, "妲己相似英雄", Path(tempfile.gettempdir()))

        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["candidates"], [])

    def test_duplicate_alias_returns_ambiguous(self):
        document = {
            "heroes": [
                row("英雄甲", 1, aliases=["共享别名"]),
                row("英雄乙", 2, aliases=["共享别名"]),
            ]
        }

        result = lookup(document, "共享别名", Path(tempfile.gettempdir()))

        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(
            {item["hero_id"] for item in result["candidates"]}, {1, 2}
        )

    def test_empty_or_non_string_query_is_rejected(self):
        document = {"heroes": [row()]}
        for query in ("", "   ", None, 7):
            with self.subTest(query=query), self.assertRaises(ValueError):
                lookup(document, query, Path(tempfile.gettempdir()))

    def test_invalid_name_is_rejected(self):
        invalid_names = (None, "", "   ", 123)
        for name in invalid_names:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                skill_dir = self.write_index(temporary, [row(name=name)])
                with self.assertRaisesRegex(ValueError, "名称/ID无效"):
                    load_index(skill_dir)

    def test_invalid_id_is_rejected(self):
        invalid_ids = (0, -1, True, "503")
        for hero_id in invalid_ids:
            with self.subTest(hero_id=hero_id), tempfile.TemporaryDirectory() as temporary:
                skill_dir = self.write_index(temporary, [row(hero_id=hero_id)])
                with self.assertRaisesRegex(ValueError, "名称/ID无效"):
                    load_index(skill_dir)

    def test_invalid_alias_shape_or_item_is_rejected(self):
        invalid_aliases = ("别名", None, [""], ["   "], [123])
        for aliases in invalid_aliases:
            with self.subTest(aliases=aliases), tempfile.TemporaryDirectory() as temporary:
                skill_dir = self.write_index(temporary, [row(aliases=aliases)])
                with self.assertRaisesRegex(ValueError, "别名须为非空字符串列表"):
                    load_index(skill_dir)

    def test_path_outside_skill_directory_is_rejected(self):
        for rel_path in ("../../outside.jpg", str(Path(tempfile.gettempdir()) / "outside.jpg")):
            with self.subTest(rel_path=rel_path), tempfile.TemporaryDirectory() as temporary:
                skill_dir = self.write_index(
                    temporary, [row(file=rel_path)]
                )
                with self.assertRaisesRegex(ValueError, "越过Skill目录"):
                    load_index(skill_dir)

    def test_real_133_hero_index_loads_and_looks_up_offline(self):
        document = load_index(ROOT)

        self.assertEqual(len(document["heroes"]), 133)
        result = lookup(document, "元流之子（射手）", ROOT)
        self.assertEqual(result["status"], "exact")
        self.assertEqual(result["candidates"][0]["hero_id"], 584)

    def test_missing_avatar_is_not_a_photo_and_existing_avatar_is_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            raw = b'\x89PNG\r\n\x1a\n'
            entry = dict(row(), sha256=hashlib.sha256(raw).hexdigest())
            root = self.write_index(folder, [entry])
            document = load_index(root)
            def candidate():
                return lookup(document, entry['name'], root)['candidates'][0]
            self.assertFalse(candidate()['cached'])
            path = root / entry['file']
            self.assertEqual(candidate()['file'], str(path))
            self.assertFalse(path.exists())
            path.parent.mkdir()
            path.write_bytes(raw)
            self.assertTrue(candidate()['cached'])
            path.write_bytes(raw + b'changed')
            with self.assertRaisesRegex(ValueError, '核验清单不一致'):
                candidate()
            del document['heroes'][0]['sha256']
            path.write_text(hero_badge(entry['name']), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'PNG/JPEG/WebP'):
                candidate()


if __name__ == "__main__":
    unittest.main()
