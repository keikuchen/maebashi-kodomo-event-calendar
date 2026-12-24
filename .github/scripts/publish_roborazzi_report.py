#!/usr/bin/env python3
"""
Roborazzi の compareRoborazziDebug 結果 (`results-summary.json`) を読み込み、
差分画像 (`changed`)・新規画像 (`added`) を専用の orphan ブランチ (`roborazzi-diffs`) へ公開し、
PR コメント用 Markdown を生成するスクリプト。
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.parse

COMMENT_MARKER = "<!-- roborazzi-ui-diff-comment -->"

SCREEN_LABELS: dict[str, str] = {
    "calendar_with_children": "カレンダー画面（子ども登録あり）",
    "calendar_no_children": "カレンダー画面（子ども未登録）",
    "calendar_stale_yellow_banner": "カレンダー画面（黄バナー：キャッシュ表示）",
    "calendar_error_red_banner": "カレンダー画面（赤バナー：取得失敗・0件）",
    "event_detail_sheet": "イベント詳細モーダル",
    "event_detail_sheet_sub_sources": "イベント詳細モーダル（関連リンクあり）",
    "event_detail_sheet_max_summary": "イベント詳細モーダル（最大文字数パターン）",
    "settings_overview": "設定画面（一覧）",
    "settings_edit_child_form": "設定画面（子ども編集フォーム）",
}


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=True,
    )


def publish_images_to_branch(
    repo_root: Path,
    branch_name: str,
    pr_number: str,
    short_sha: str,
    files_to_publish: list[tuple[Path, str]],
) -> None:
    """PR 用の差分・新規 PNG を専用 orphan ブランチの `pr-<N>/<sha>/` 配下へ push する"""
    if not files_to_publish:
        return

    with tempfile.TemporaryDirectory(prefix="roborazzi-worktree-") as tmp_str:
        worktree_dir = Path(tmp_str)
        # 既存リモートブランチがあれば取得、なければ orphan ブランチを新規作成
        ls_res = subprocess.run(
            ["git", "ls-remote", "--exit-code", "--heads", "origin", branch_name],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        remote_exists = ls_res.returncode == 0
        if remote_exists:
            run_git(
                ["fetch", "origin", f"{branch_name}:refs/remotes/origin/{branch_name}", "--depth=1"],
                cwd=repo_root,
            )
            run_git(
                ["worktree", "add", "-B", branch_name, str(worktree_dir), f"origin/{branch_name}"],
                cwd=repo_root,
            )
        else:
            run_git(
                ["worktree", "add", "--orphan", "-b", branch_name, str(worktree_dir)],
                cwd=repo_root,
            )

        try:
            pr_dir = worktree_dir / f"pr-{pr_number}"
            if pr_dir.exists():
                shutil.rmtree(pr_dir)
            target_dir = pr_dir / short_sha
            target_dir.mkdir(parents=True, exist_ok=True)

            for src_path, dest_name in files_to_publish:
                shutil.copyfile(src_path, target_dir / dest_name)

            run_git(["add", "-A"], cwd=worktree_dir)
            status = run_git(["status", "--porcelain"], cwd=worktree_dir).stdout.strip()
            if status:
                run_git(["config", "user.name", "github-actions[bot]"], cwd=worktree_dir)
                run_git(
                    ["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
                    cwd=worktree_dir,
                )
                run_git(
                    ["commit", "-m", f"chore(roborazzi): update UI diff images for PR #{pr_number} ({short_sha})"],
                    cwd=worktree_dir,
                )
                run_git(["push", "origin", branch_name], cwd=worktree_dir)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(worktree_dir)],
                cwd=str(repo_root),
                capture_output=True,
            )


def build_raw_url(repo_slug: str, branch_name: str, pr_number: str, short_sha: str, filename: str) -> str:
    encoded = urllib.parse.quote(filename)
    return f"https://raw.githubusercontent.com/{repo_slug}/{branch_name}/pr-{pr_number}/{short_sha}/{encoded}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--summary-json", type=Path, required=True)
    parser.add_argument("--comment-out", type=Path, required=True)
    parser.add_argument("--repo", required=True, help="owner/repo")
    parser.add_argument("--pr-number", required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--diff-branch", default="roborazzi-diffs")
    parser.add_argument("--skip-push", action="store_true")
    args = parser.parse_args()

    repo_root = Path.cwd()
    short_sha = args.head_sha[:7]

    data = json.loads(args.summary_json.read_text(encoding="utf-8"))
    summary = data.get("summary", {})
    results = data.get("results", [])

    changed_items: list[tuple[str, Path, str]] = []
    added_items: list[tuple[str, Path, str]] = []

    for item in results:
        result_type = item.get("type")
        golden_path = Path(item.get("golden_file_path") or "")
        stem = golden_path.stem or "screenshot"

        if result_type == "changed":
            img_path = Path(item.get("compare_file_path") or "")
            if img_path.exists():
                changed_items.append((stem, img_path, img_path.name))
        elif result_type == "added":
            actual_path = Path(item.get("actual_file_path") or "")
            fallback_path = Path(item.get("compare_file_path") or "")
            img_path = actual_path if actual_path.exists() else fallback_path
            if img_path.exists():
                added_items.append((stem, img_path, img_path.name))

    changed_items.sort(key=lambda x: x[0])
    added_items.sort(key=lambda x: x[0])

    files_to_publish = [(p, name) for _, p, name in changed_items + added_items]
    if files_to_publish and not args.skip_push:
        publish_images_to_branch(
            repo_root=repo_root,
            branch_name=args.diff_branch,
            pr_number=str(args.pr_number),
            short_sha=short_sha,
            files_to_publish=files_to_publish,
        )

    total = summary.get("total", len(results))
    changed_count = len(changed_items)
    added_count = len(added_items)
    unchanged_count = summary.get("unchanged", max(0, total - changed_count - added_count))

    lines: list[str] = [COMMENT_MARKER, ""]
    if changed_count > 0:
        lines.append(f"## 🎨 Roborazzi UI 差分レポート（変更: {changed_count}画面 / 新規: {added_count}画面）")
    elif added_count > 0:
        lines.append(f"## 📸 Roborazzi UI スナップショットレポート（新規: {added_count}画面）")
    else:
        lines.append(f"## ✅ Roborazzi UI 差分なし（全 {total} 画面一致）")

    lines.append("")
    lines.append(f"- **対象コミット**: `{short_sha}`")
    lines.append(f"- **検証結果**: 合計 {total} 画面（変更: {changed_count} / 新規: {added_count} / 変更なし: {unchanged_count}）")
    lines.append("")

    if changed_items:
        lines.append("### 変更があった画面（左: Before / 中央: Diff / 右: After）")
        lines.append("")
        lines.append("| 画面 | 差分比較（Before / Diff / After） |")
        lines.append("| :--- | :---: |")
        for stem, _, filename in changed_items:
            label = SCREEN_LABELS.get(stem, stem)
            url = build_raw_url(args.repo, args.diff_branch, str(args.pr_number), short_sha, filename)
            lines.append(f'| **{label}**<br>`{stem}` | <img src="{url}" alt="{stem}" width="680" /> |')
        lines.append("")

    if added_items:
        lines.append("### 新規追加されたスクリーンショット")
        lines.append("")
        lines.append("| 画面 | キャプチャ（Pixel 6 相当: 412x915dp） |")
        lines.append("| :--- | :---: |")
        for stem, _, filename in added_items:
            label = SCREEN_LABELS.get(stem, stem)
            url = build_raw_url(args.repo, args.diff_branch, str(args.pr_number), short_sha, filename)
            lines.append(f'| **{label}**<br>`{stem}` | <img src="{url}" alt="{stem}" width="260" /> |')
        lines.append("")

    if not changed_items and not added_items:
        lines.append("既存ベースラインから見た目の変化は検出されませんでした。")
        lines.append("")

    args.comment_out.parent.mkdir(parents=True, exist_ok=True)
    args.comment_out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Generated PR comment at {args.comment_out} (changed={changed_count}, added={added_count}, unchanged={unchanged_count})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
