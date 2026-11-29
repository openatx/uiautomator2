## Local development

```
git clone https://github.com/openatx/uiautomator2
cd uiautomator2

pip install uv          # or: curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync                 # creates .venv/ and installs the dev dependencies

# download apk to assets/
make sync

# run python shell after device or emulator connected
uv run uiautomator2 console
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
Default configuration can retrived from [/android/view/ViewConfiguration.java](https://android.googlesource.com/platform/frameworks/base/+/master/core/java/android/view/ViewConfiguration.java)

> Unit: ms

- TAP_TIMEOUT: 100
- LONG_PRESS_TIMEOUT: 500
- DOUBLE_TAP_TIMEOUT: 300
