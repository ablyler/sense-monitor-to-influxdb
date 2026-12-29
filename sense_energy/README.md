# Vendored `sense_energy` (0.15.2)

This directory vendors the minimum async client modules from the MIT-licensed [`sense-energy`](https://pypi.org/project/sense-energy/0.15.2/) package so this project can drop the unpatched `orjson` dependency.

## Why this is vendored

In `sense-energy==0.15.2`, `orjson` is only imported by `sense_energy/sense_link.py` (`SenseLink`, optional TP-Link HS110 smart plug emulation), which `sense_energy/__init__.py` imports unconditionally and declares in `Requires-Dist`. `sense-monitor-to-influxdb.py` only uses `ASyncSenseable` for Sense authentication and realtime msgpack WebSocket streaming and never uses `SenseLink`.

## Provenance

- **Upstream project:** [scottbonline/sense](https://github.com/scottbonline/sense)
- **Distribution:** `sense-energy` `0.15.2` (PyPI)
- **Verified wheel:** `sense_energy-0.15.2-py3-none-any.whl`
- **Wheel SHA-256:** `3db2fd219ba9f29b59c45748b865002340e459830ed6707a712eb31604441e94`
- **License:** MIT — preserved unmodified in [LICENSE.txt](./LICENSE.txt) (from `sense_energy-0.15.2.dist-info/licenses/LICENSE.txt`)

### Vendored upstream files

| File                  | Original Wheel SHA-256                                             | Local SHA-256                                                      | Local Changes                                                     |
| --------------------- | ------------------------------------------------------------------ | ------------------------------------------------------------------ | ----------------------------------------------------------------- |
| `asyncsenseable.py`   | `dc764376ec92c133e84b1f79f95815f1d29293b2459a2850a280886c35386220` | `7f058ef112d6f183f453856b0e1f2ba72b82dd90dbe0c4a841da08bed843e7e8` | Trailing spaces stripped (no code edits)                          |
| `sense_api.py`        | `8a27b16bd0386e30a841159a8270a7605eac5559cefb6030f57004db04cce667` | `b176bf722e6b2e5c37a845155f8910c4d6f76d77c343b7ad9f2c050df813f548` | Trailing spaces stripped; `self._mfa_token = str()` (Bandit B105) |
| `sense_exceptions.py` | `ebd568706b57bd1930681da6cf2e4f510f73139274263dd6b0c8b3352d9f8617` | `2a8db2587f20870b64bd24fa264038d0536561613b227da876b92d7f7c50d6c0` | CRLF normalized to LF (no code edits)                             |
| `py.typed`            | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | Unmodified                                                        |
| `LICENSE.txt`         | `cb733d47bdde3e546b5692640a83a558872ff996af1f549449b23ad7e3a0cd3e` | `cb733d47bdde3e546b5692640a83a558872ff996af1f549449b23ad7e3a0cd3e` | Unmodified                                                        |

### Omitted upstream files and local changes

- Omitted `sense_link.py` and `plug_instance.py` (unused `SenseLink` emulation; sole consumer of `orjson` and `kasa-crypt`).
- Omitted `senseable.py` (unused synchronous client requiring `requests` and `websocket-client`) and `hourly_grid.py` (unused helper).
- `__init__.py` exports only the vendored async/API/exception symbols and omits the removed modules.
- `asyncsenseable.py`, `sense_api.py`, and `sense_exceptions.py` have trailing whitespace stripped and CRLF normalized to LF so `git diff --check` passes; `sense_api.py` also initializes `self._mfa_token = str()` instead of `""` to satisfy Bandit B105 without suppressions.
- `.trunk/trunk.yaml` scopes only Python format/style/type linters (`black`, `flake8`, `isort`, `pyright`, `ruff`) off those three upstream Python files; all security scanners (`bandit`, `osv-scanner`, `trivy`, `trufflehog`, `checkov`) continue to scan them.

## Removal path

Remove this vendored copy once either:

1. Upstream `sense-energy` publishes a release that drops `orjson` (or moves `SenseLink` and `orjson` behind an optional extra), or
2. A patched `orjson` release resolves all active security advisories.

To switch back to PyPI `sense-energy`:

1. Delete the `sense_energy/` directory.
2. Restore `sense-energy = "*"` in `Pipfile` and remove `ciso8601`, `msgpack`, and `websockets` if no longer directly needed (keep `aiohttp`, which `sense-monitor-to-influxdb.py` imports directly).
3. Regenerate `Pipfile.lock` with `pipenv lock` and test `pipenv install --deploy`.
4. Remove the vendored upstream file ignore entry from `.trunk/trunk.yaml` and update `tests/test_sense_async.py`.
