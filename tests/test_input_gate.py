from app.agents import problem_classifier
from app.core.input_gate import check_submission, looks_like_gibberish


def test_looks_like_gibberish_detects_obvious_noise():
    for text in (
        "asdfghjkl qwerty",
        "zxcvbnm hjkl",
        "！？……@@@@",
        "aaaaaaaa",
        "111111",
        "用户补充（1）：asdfghjkl",
        "   ",
    ):
        assert looks_like_gibberish(text) is True, text


def test_looks_like_gibberish_allows_normal_text():
    for text in (
        "商品屏幕碎了，开不了机，希望换货",
        "坏了",
        "退款",
        "在吗",
        "改地址",
        "iPhone 15 屏幕碎了",
        "买了两件，退一件",
    ):
        assert looks_like_gibberish(text) is False, text


def test_check_submission_rejects_empty_and_whitespace():
    for description in ("", " ", "  \t ", "啊"):
        result = check_submission(description)
        assert result.allowed is False
        assert result.code == "empty"
        assert result.message


def test_check_submission_rejects_gibberish_with_actionable_message():
    result = check_submission("asdfghjkl qwerty")
    assert result.allowed is False
    assert result.code == "gibberish"
    assert "重新填写" in result.message


def test_check_submission_accepts_normal_request():
    result = check_submission("商品屏幕碎了，希望换货", "换货")
    assert result.allowed is True
    assert result.code is None


def test_check_submission_allows_complaint_including_repeated_profanity():
    for text in ("你们客服态度太差了", "垃圾垃圾垃圾", "傻逼傻逼", "什么破服务"):
        result = check_submission(text)
        assert result.allowed is True
        assert result.code is None


def test_problem_classifier_reuses_shared_gibberish_detector():
    assert not hasattr(problem_classifier, "_looks_like_gibberish")
    assert problem_classifier.looks_like_gibberish("asdfghjkl qwerty") is True
