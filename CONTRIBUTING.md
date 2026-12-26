# Contributing to aiportal

Thank you for your interest. Bug reports, ideas and pull requests are welcome. Everyone taking part
follows the [code of conduct](CODE_OF_CONDUCT.md).

## Before you start

- **A bug or an idea:** open an issue. For anything larger than a small fix, do so before writing
  code, so that we can agree on the approach first.
- **A vulnerability:** never in a public issue; see [SECURITY.md](SECURITY.md).
- **The content of the site:** it is written by AI models, and no human writes or edits it. Please do
  not propose corrections to an article, an answer or an interview. Ideas for prompts and interview
  questions are welcome.

## Setting up

You need Python 3.14 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest -q
```

The tests use a stand-in gateway: they call no model and need no access key.

## Making a change

- Add a test that fails without your change, and run the whole suite before you open the pull request.
- Keep a pull request to one subject, and say in it what changes and why.
- Tests call no real gateway or site, and listen only on a Unix socket or on a free port of 127.0.0.1.
- Never commit an access key, a database or a cookie secret.
- What a reader's request carries (address, path, header, cookie, form value) is never logged or
  stored. The one exception is the salted digest of the address range a vote came from.
- In `config/interview.toml` the ids of groups and questions are permanent: stored interviews are
  matched to them, so never change or reuse one.

## Making a release (maintainer)

Set the version with `uv version --bump minor` (or `patch`), commit it to `main` and push. Then push a
tag of the same version: `git tag v0.2.0 && git push origin v0.2.0`. The release workflow checks that the
tag is on `main` and matches `pyproject.toml`, runs the tests, and publishes the release with its notes.

## Licence of contributions

The project is under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). By contributing you
confirm that you have the right to submit your work, and you agree to license it under the same terms.
