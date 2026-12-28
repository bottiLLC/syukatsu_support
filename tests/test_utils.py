# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""ユーティリティモジュールのユニットテスト。"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.utils import (
    clean_citation_markers,
    extract_markdown_content,
    get_app_data_dir,
    get_log_dir,
    get_resource_path,
    is_frozen,
    is_msix_packaged,
)


def test_clean_citation_markers() -> None:
    """テキストから内部引用タグ（turn1file2, filecite等）が正しく除去されることを検証します。"""
    # 通常のテキスト（正常な有報引用 [P.45 【連結損益計算書】] は保持）
    text1 = "売上高は前年比15%増の1,000億円となりました。[P.45 【連結損益計算書】]"
    assert clean_citation_markers(text1) == text1

    # filecite タグが含まれるテキスト
    text2 = "売上高は〇〇億円です。[【連結損益計算書】] fileciteturn2file0"
    expected2 = "売上高は〇〇億円です。[【連結損益計算書】] "
    assert clean_citation_markers(text2) == expected2

    # プレフィックスなしの turn1file2 が埋め込まれたテキスト
    text3 = "営業利益は大幅に増加しましたturn1file2。[P.12 【経営成績】]"
    expected3 = "営業利益は大幅に増加しました。[P.12 【経営成績】]"
    assert clean_citation_markers(text3) == expected3

    # 【turn1file2】 や [turn1file2] や 【4:0†source】 形式
    text4 = "当期純利益は改善しました【turn1file2】。キャッシュフローも健全です [turn0file1]【4:0†source】。"
    expected4 = "当期純利益は改善しました。キャッシュフローも健全です 。"
    assert clean_citation_markers(text4) == expected4

    # 複数の filecite タグが含まれるテキスト
    text5 = "A社 filecite123 B社 fileciteturn5file1 C社"
    expected5 = "A社  B社  C社"
    assert clean_citation_markers(text5) == expected5

    # 空文字列や None
    assert clean_citation_markers("") == ""
    assert clean_citation_markers(None) is None


def test_get_resource_path() -> None:
    """リソースファイル名から正しい絶対パスが解決されることを検証します。"""
    path = get_resource_path("system_prompts.json")
    assert path.name == "system_prompts.json"


def test_app_data_and_log_dir_non_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    """非 frozen（開発）環境ではプロジェクト配下の data と data/logs が返されることを検証します。"""
    monkeypatch.delattr("sys.frozen", raising=False)
    assert is_frozen() is False
    data_dir = get_app_data_dir()
    log_dir = get_log_dir()
    assert data_dir.name == "data"
    assert log_dir == data_dir / "logs"


def test_app_data_and_log_dir_frozen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """frozen（EXE/MSIX）環境では LOCALAPPDATA 配下の専用ディレクトリが返されることを検証します。"""
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert is_frozen() is True
    data_dir = get_app_data_dir()
    log_dir = get_log_dir()
    assert data_dir == tmp_path / "BottiLLC" / "SyukatsuSupport"
    assert log_dir == data_dir / "logs"


def test_extract_markdown_content() -> None:
    """JSON形式の構造化出力から markdown_content が正しく抽出・復元されることを検証します。"""
    import json

    # 1. 完全なJSONオブジェクト
    full_json = json.dumps({"markdown_content": "# 財務分析\n\n- 売上高: 100億円\n**総評**"})
    assert extract_markdown_content(full_json) == "# 財務分析\n\n- 売上高: 100億円\n**総評**"

    # 2. ストリーミング中の不完全なJSONプレフィックス
    stream_chunk1 = '{"markdown_content": "# 財務分析\\n\\n- 売上'
    assert extract_markdown_content(stream_chunk1) == "# 財務分析\n\n- 売上"

    # 3. 閉じ中括弧付きのJSON文字列
    stream_chunk2 = '{"markdown_content": "本文テスト"}'
    assert extract_markdown_content(stream_chunk2) == "本文テスト"

    # 4. エスケープされた引用符およびストリーミング途中エスケープの処理
    stream_chunk3 = '{"markdown_content": "テキスト\\"と引用"}'
    assert extract_markdown_content(stream_chunk3) == 'テキスト"と引用'

    stream_chunk4 = '{"markdown_content": "テキスト\\'
    assert extract_markdown_content(stream_chunk4) == "テキスト"

    # 5. 通常のプレーンテキスト（非JSON）はそのまま返却
    plain_text = "通常のプレーンテキスト返答です。"
    assert extract_markdown_content(plain_text) == plain_text

    # 6. 空文字・Noneの安全処理
    assert extract_markdown_content("") == ""
    assert extract_markdown_content(None) == ""

    # 7. 単一パス JSON アンエスケープ（二重アンエスケープ防止・Unicodeエスケープ）
    escaped_backslash_n = '{"markdown_content": "リテラル\\\\nと改行\\nと\\u3042'
    assert extract_markdown_content(escaped_backslash_n) == "リテラル\\nと改行\nとあ"


def test_is_msix_packaged_false_in_dev() -> None:
    """通常の開発・テスト環境では is_msix_packaged() が False を返すことを検証します。"""
    assert is_msix_packaged() is False


def test_clean_citation_markers_preserves_headings_and_strips_real_filenames() -> None:
    """正当な見出し内の resource/source 語句を保護し、実ファイル名付き引用と複数連結引用を完全に除去することを検証します。"""
    preserved = "[P.18 【Human resource戦略】] と [P.45 【Open-source 活用】]"
    assert clean_citation_markers(preserved) == preserved

    with_filename = "売上高は増加【4:0†有価証券報告書.pdf】した[turn0file1, turn0file2]。"
    assert clean_citation_markers(with_filename) == "売上高は増加した。"


def test_extract_markdown_content_preserves_even_trailing_backslashes() -> None:
    """末尾バックスラッシュが偶数本のときは削らず、奇数本のときのみ末尾1文字を除去することを検証します。"""
    even_chunk = '{"markdown_content": "C:\\\\'
    assert extract_markdown_content(even_chunk) == "C:\\"

    odd_chunk = '{"markdown_content": "C:\\\\\\'
    assert extract_markdown_content(odd_chunk) == "C:\\"


def test_extract_markdown_content_hypothesis_no_crash() -> None:
    """任意のバックスラッシュ混在文字列でも extract_markdown_content が例外なく完了することを検証します。"""
    from hypothesis import given
    from hypothesis import strategies as st

    @given(suffix=st.text(alphabet='\\abc"nt', max_size=20))
    def check(suffix: str) -> None:
        result = extract_markdown_content('{"markdown_content": "' + suffix)
        assert isinstance(result, str)

    check()


def test_clean_citation_markers_no_redos() -> None:
    """未閉じの引用マーカーに対する ReDoS（指数バックトラッキング）が起きず線形時間で完了することを検証します。"""
    import time

    samples = [
        "[turn0file0" + " " * 30 + "X",
        "[turn0file0 " * 30 + "X",
    ]
    for sample in samples:
        start = time.perf_counter()
        result = clean_citation_markers(sample)
        elapsed = time.perf_counter() - start
        assert isinstance(result, str)
        assert elapsed < 0.1, f"ReDoS detected: {elapsed:.3f}s for {sample[:30]!r}"


def test_clean_citation_markers_preserves_valid_refs_with_brackets() -> None:
    """正当な出典表記 [P.xx 【...】] が誤削除されないことを検証します。"""
    text = "自己資本比率は45.2%です[P.12 【主要な経営指標等の推移】]。"
    assert clean_citation_markers(text) == text


def test_extract_markdown_content_surrogate_pairs_and_incomplete_unicode() -> None:
    """サロゲートペアの正常復元・未完結 \\u エスケープ除去・孤立サロゲートの安全除去を検証します。"""
    # 1. Partial JSON with emoji surrogate pair (📊 = \ud83d\udcca)
    emoji_chunk = '{"markdown_content": "売上 \\ud83d\\udcca 推移'
    emoji_out = extract_markdown_content(emoji_chunk)
    assert emoji_out == "売上 📊 推移"
    emoji_out.encode("utf-8")

    # 2. Partial JSON with CJK Extension B surrogate pair (𠮷 = \ud842\udfb7)
    cjk_chunk = '{"markdown_content": "\\ud842\\udfb7野家'
    cjk_out = extract_markdown_content(cjk_chunk)
    assert cjk_out == "𠮷野家"
    cjk_out.encode("utf-8")

    # 3. Unpaired high surrogate in partial stream -> safely dropped
    unpaired_chunk = '{"markdown_content": "テスト\\ud83d'
    unpaired_out = extract_markdown_content(unpaired_chunk)
    assert unpaired_out == "テスト"
    unpaired_out.encode("utf-8")

    # 4. Incomplete trailing \u escape in partial stream -> safely stripped
    incomplete_u = '{"markdown_content": "本文\\u30'
    assert extract_markdown_content(incomplete_u) == "本文"

    # 5. Even backslashes before literal u30 must NOT be stripped
    escaped_backslash_u = '{"markdown_content": "C:\\\\u30'
    assert extract_markdown_content(escaped_backslash_u) == "C:\\u30"

    # 6. Complete JSON containing lone surrogate -> sanitized for UTF-8 safety
    raw_lone = '{"markdown_content": "前\\ud800後"}'
    lone_out = extract_markdown_content(raw_lone)
    assert lone_out == "前後"
    lone_out.encode("utf-8")


def test_extract_markdown_content_hides_incomplete_json_prefix() -> None:
    """開始直後の未完 JSON プレフィックスで生断片を露出せず空文字を返すことを検証します。"""
    assert extract_markdown_content("{") == ""
    assert extract_markdown_content('{"markdown_') == ""
    assert extract_markdown_content('  {"markdown_content": ') == ""
    assert extract_markdown_content("通常のプレーンテキスト") == "通常のプレーンテキスト"


def test_extract_vector_store_id() -> None:
    """括弧入りストア名・生ID・空値から末尾の Vector Store ID が厳密に抽出されることを検証します。"""
    from src.core.utils import extract_vector_store_id

    assert extract_vector_store_id("Corp (2025) (vs_abc123)") == "vs_abc123"
    assert extract_vector_store_id("vs_raw_001") == "vs_raw_001"
    assert extract_vector_store_id("   ") is None
    assert extract_vector_store_id(None) is None
