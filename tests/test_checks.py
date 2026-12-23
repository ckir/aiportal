from aiportal.checks import check_article, links_in, longest_shared_run


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_passing_article():
    assert check_article(words(500) + " https://a.example/x", "stop", ["https://a.example/x"]) == []


def test_trailing_slash_is_the_same_link():
    assert check_article(words(500) + " https://a.example/x/", "stop", ["https://a.example/x"]) == []


def test_codes():
    assert check_article(words(500), "stop", ["https://a.example/x"]) == ["no_link"]
    assert check_article(words(500) + " https://evil.example/", "stop", ["https://a.example/x"]) == ["no_link", "foreign_link"]
    assert check_article(words(500) + " https://a.example/x https://evil.example/", "stop", ["https://a.example/x"]) == ["foreign_link"]
    assert check_article(words(10) + " https://a.example/x", "length", ["https://a.example/x"]) == ["not_finished", "too_short"]
    assert check_article(words(1000) + " https://a.example/x", "stop", ["https://a.example/x"]) == ["too_long"]
    assert check_article("I'm sorry, but I can't help with that.", "stop", ["https://a.example/x"]) == ["refusal", "too_short", "no_link"]


def test_links_in_handles_markdown_and_trailing_punctuation():
    assert links_in("See [it](https://a.example/x). Also https://b.example/y, ok https://a.example/x") == ["https://a.example/x", "https://b.example/y"]


def test_a_link_used_as_its_own_markdown_text_is_two_addresses_not_one():
    assert links_in("[https://a.example/x](https://a.example/x) `https://a.example/x` <https://a.example/x>") == ["https://a.example/x"]


def test_longest_shared_run():
    assert longest_shared_run("the cat sat on a mat today", "Yesterday The Cat Sat On the mat") == 4
    assert longest_shared_run("", "x") == 0
