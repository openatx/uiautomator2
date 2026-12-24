## Local development

```
git clone https://github.com/openatx/uiautomator2
cd uiautomator2

pip install uv          # or: curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync                 # creates .venv/ and installs the dev dependencies

# download apk to assets/ (or build it locally, see below)
make sync

# run python shell after device or emulator connected
uv run uiautomator2 console
```

`uv.lock` is git-ignored; `uv sync` resolves the versions in `pyproject.toml`
every time, so pin ranges there instead of committing a lockfile.

## Device side server (server/)

The device side server used to live in the separate
[openatx/android-uiautomator2-server-jar](https://github.com/openatx/android-uiautomator2-server-jar)
repository. Its sources are merged into [`server/`](server/) so a server fix and
the Python change that needs it can ship in one pull request; the git history
stays in the archived repository.

```
server/                      gradle project (app, uiautomator2, uicore, permission)
server/VERSION               device side versionName, the only version source
server/app/...               jsonrpc server, Console entry point, AdbKeyboard
server/tools/methods.json    jsonrpc method list, see skills/sync-methods/
```

Build the apk and drop it into `uiautomator2/assets/u2.apk` (needs JDK 17 and
the Android SDK):

```
make server-apk             # server/gradlew assembleDebug + copy to assets/
make sync                   # download the published apk instead, skips an existing file
```

Rules that keep releases sane:

- `server/VERSION` is the single source of truth. `versionCode` is derived as
  `major*1000000 + minor*1000 + patch + 1`, which keeps the codes that
  `androidGitVersion` used to produce monotonic (`0.5.0` was `5001`). Never let
  the apk version follow this repository's Python tags.
- `uiautomator2/version.py` `__u2_version__` must match `server/VERSION`;
  `tests/test_version.py` fails otherwise. It is what tells the client whether
  the installed IME apk is current.
- `.github/workflows/server.yml` runs `lint`, `test` and `assembleDebug` but only
  when `server/**` changes, so ordinary pull requests stay fast. It also fails
  when `server/` changed without increasing `server/VERSION` (and syncing
  `uiautomator2/version.py`), so the release workflow does not find out at tag
  time. A downgrade or unchanged version fails too, since `release.yml` would
  otherwise overwrite the existing `u2-<VERSION>` release.
- `.github/workflows/release.yml` compares `server/` between the previous tag and
  HEAD. When it changed, it builds the apk, fails if `server/VERSION` was not
  bumped, and uploads it to the `u2-<VERSION>` release; otherwise it downloads the
  published apk. `make build` then packages `uiautomator2/assets/u2.apk`, which
  `sync.sh` leaves untouched.
- `uiautomator2/assets/u2.apk` is gitignored, so hatchling's VCS based file
  selection drops it from the sdist and the wheel. `[tool.hatch.build] artifacts`
  in `pyproject.toml` has to list it; `tests/test_packaging.py` fails when that
  entry disappears and `release.yml` verifies the built sdist and wheel before
  publishing. Without it `pip install uiautomator2` ships a package whose
  `connect()` raises `FileNotFoundError: Resource assets/u2.apk not found`.
- After changing a jsonrpc method in
  `server/app/src/main/java/com/github/uiautomator2/stub/AutomatorService.java`, sync
  `server/tools/methods.json` with the `skills/sync-methods` skill.

```
cd server
./gradlew lint test assembleDebug     # same commands as the server workflow
```

## Workflow actions

Every action a workflow uses must be in `.github/workflows/actions.lock`. After
changing a `uses:` line, rerun the [actions-lock extension](https://docs.github.com/en/actions/how-tos/secure-your-work/lock-workflow-dependencies)
at the repository root and commit the lockfile with the change:

```
gh extension install github/gh-actions-lock   # once
gh actions-lock
```

## Tests

```
make cov        # unit tests + the mock-device device API tests, with coverage
make mocktest   # device API tests only, no real device needed
make test       # integration tests, needs a connected device
```

`tests/mockdevice.py` is an in-process fake device: it serves the uiautomator2
JSON-RPC protocol over a local HTTP socket and implements the adb calls the
client makes, so selectors, gestures, watchers and the app lifecycle are
exercised on every CI run.


## ViewConfiguration
Default configuration can retrieved from [/android/view/ViewConfiguration.java](https://android.googlesource.com/platform/frameworks/base/+/master/core/java/android/view/ViewConfiguration.java)

> Unit: ms

- TAP_TIMEOUT: 100
- LONG_PRESS_TIMEOUT: 500
- DOUBLE_TAP_TIMEOUT: 300
