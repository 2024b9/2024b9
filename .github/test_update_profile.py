import unittest
from unittest.mock import patch

import update_profile as profile


def pr(number, repo="org/repo", *, merged=False, draft=False, title="Fix a bug"):
    created = f"2026-12-{number:02d}T18:00:00Z"
    return {
        "html_url": f"https://github.com/{repo}/pull/{number}",
        "title": title,
        "created_at": created,
        "state": "closed" if merged else "open",
        "draft": draft,
        "pull_request": {"merged_at": created if merged else None},
    }


FIX = [{"filename": "src/lib.c", "changes": 2}, {"filename": "tests/lib.c", "changes": 12}]


class ProfileTest(unittest.TestCase):
    @patch.object(profile, "changed_files")
    def test_selects_substantial_merges_and_other_projects(self, files):
        def changes(repo, number):
            if number == "1":
                return [{"filename": "example.py", "changes": 100}]
            if number == "7":
                return [{"filename": "small.go", "changes": 1}]
            return FIX

        files.side_effect = changes
        merged = [pr(n, merged=True) for n in range(1, 5)]
        active = pr(5, "org/other", title="Fix symbolic link resolution")
        draft = pr(6, "org/new", draft=True)
        small = pr(7, "org/tiny", merged=True)
        prs = [small, draft, active, *reversed(merged)]
        expected = [merged[3], merged[2], merged[1], active, draft]
        self.assertEqual(profile.selected(prs), expected)
        self.assertEqual(profile.selected(reversed(prs)), expected)
        self.assertEqual(profile.selected(merged + [small]), [*reversed(merged), small])

    @patch.object(profile, "changed_files")
    def test_exclusions(self, files):
        files.return_value = [
            {"filename": "README.md", "changes": 100},
            {"filename": "docs/intro.py", "changes": 100},
            {"filename": "src/TestFoo.java", "changes": 100},
        ]
        prs = [
            pr(1, "2024b9/self"),
            dict(pr(2), state="closed"),
            pr(3, title="Fix typo"),
            pr(4, title="Improve docs"),
        ]
        self.assertEqual(profile.selected(prs), [])
        files.assert_called_once_with("org/repo", "4")

    @patch.object(profile, "github")
    def test_checks_all_pages_for_code(self, api):
        docs = [{"filename": "guide.md", "changes": 10}] * 100
        api.side_effect = [docs, FIX]
        self.assertEqual(profile.code_changes("org/repo", "9"), (True, 1, 2))
        api.assert_called_with("repos/org/repo/pulls/9/files", per_page=100, page=2)

    def test_live_status_and_escaped_title(self):
        item = pr(1, draft=True, title="Fix [foo] | <tag>\nx_y")
        self.assertIn(r"Draft — Fix \[foo\] \| &lt;tag&gt; x\_y", profile.contribution(item))
        item["draft"] = False
        item["title"] = "Updated title"
        self.assertIn("· Open — Updated title", profile.contribution(item))
        item["pull_request"]["merged_at"] = item["created_at"]
        self.assertIn("· Merged —", profile.contribution(item))

    def test_merge_outside_recent_five_refreshes_only_highlights(self):
        prs = [pr(n) for n in range(6, 0, -1)]
        original = (
            "Intro\n<!-- selected-contributions:start -->\n<!-- selected-contributions:end -->"
            "\nAbout me\n<!-- recent-activity:start -->\n<!-- recent-activity:end -->\nFooter"
        )

        def render(text):
            with patch.object(profile.Path, "read_text", return_value=text), \
                    patch.object(profile.Path, "write_text") as write, \
                    patch.object(profile, "recent", side_effect=[prs, []]), \
                    patch.object(profile, "changed_files", return_value=FIX):
                profile.main()
            return write.call_args.args[0]

        before = render(original)
        self.assertNotIn("/pull/1)", before)
        prs[-1] = pr(1, merged=True)
        after = render(before)
        highlights, activity = after.split("<!-- recent-activity:start -->")
        self.assertIn("/pull/1)** · Merged", highlights)
        self.assertEqual(highlights.count("/pull/"), 5)
        self.assertEqual(activity.count("/pull/"), 5)
        self.assertEqual(activity, before.split("<!-- recent-activity:start -->")[1])
        self.assertIn("About me", after)
        self.assertEqual(render(after), after)

    @patch.object(profile.Path, "write_text")
    @patch.object(profile, "github")
    def test_partial_results_do_not_overwrite_readme(self, api, write):
        api.return_value = {"incomplete_results": True}
        with self.assertRaises(RuntimeError):
            profile.main()
        write.assert_not_called()
        api.side_effect = [
            {"incomplete_results": False, "items": [pr(1)]},
            {"incomplete_results": False, "items": []},
            OSError("file request failed"),
        ]
        with self.assertRaises(OSError):
            profile.main()
        write.assert_not_called()
