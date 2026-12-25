# Pull request

## Summary

<!-- What does this change do and why? Link the related issue if one exists. -->

## Scope

- [ ] The change stays within the public integration and documentation scope of this repository.
- [ ] `NOTICE` reflects the current per-file license scope (update it when files are added or removed).
- [ ] `README.md` and `README.ru.md` stay synchronized for user-facing facts.

## Tests

- [ ] Behavior changes include tests in `tests/components/qingping/`.
- [ ] Official Home Assistant behavior tests were run on Linux with the pinned stack from `requirements-test.txt`, or are not affected by this change.
- [ ] Static checks pass: `python -m ruff check .`, `python -m ruff format --check .`, `python scripts/check_public_data.py`.

## Privacy

- [ ] No access tokens, `.env` contents, private or LAN IP addresses, personal paths, or entity IDs from a real instance are included.

## Upstream impact

- [ ] Behavior stays aligned with the documented Core baseline (`2026.12.2`), or the deviation is documented in the README.
- [ ] If the change belongs in Home Assistant Core, note it in `docs/upstream-pr.md`.
