# uiautomator2

uiautomator2 is a Python library providing a simple, easy-to-use, and stable Android automation framework. It consists of a Python client that communicates with an HTTP service running on Android devices based on UiAutomator.

**ALWAYS follow these instructions first and completely. Only fallback to additional search and context gathering if the information in these instructions is incomplete or found to be in error.**

Always reference these instructions first and fallback to search or bash commands only when you encounter unexpected information that does not match the info here.

## Working Effectively

### Initial Setup
- `pip install uv` -- Install the uv dependency manager (or run `curl -LsSf https://astral.sh/uv/install.sh | sh`)
- `uv sync` -- Install all dependencies into the project virtual environment. NEVER CANCEL: The first run downloads dependencies and takes a few minutes. Set timeout to 8+ minutes.
- uv creates a virtual environment in `.venv/` and keeps its lockfile as `uv.lock` (git-ignored)

### Build and Test Process
- `uv run pytest tests/ -v` -- Run unit tests (25 tests). Takes ~3 seconds. All tests should pass.
- `make cov` -- Run coverage tests. Takes ~3 seconds. Should show ~27% coverage.
- `make format` -- Format code with isort. Takes ~1 second. ALWAYS run before committing.
- `uv build` -- Build distribution packages. Takes ~5 seconds. Creates wheel and sdist in `dist/`.
- `uv run uiautomator2 version` -- Check CLI functionality. Should output version number.

### Asset Synchronization (Optional)
- `make sync` -- Download required u2.apk asset. FAILS due to network restrictions in sandboxed environment. This is EXPECTED and not required for development.
- Asset sync downloads u2.apk from external hosts which are blocked in this environment.
- `make sync` keeps an existing `uiautomator2/assets/u2.apk` untouched, so a locally built apk is never replaced by a download.

### Device Side Server (`server/`)
- `server/` -- gradle project of the device side apk (jsonrpc server, Console entry point, AdbKeyboard IME), merged from the archived `openatx/android-uiautomator2-server-jar`.
- `server/VERSION` -- device side version; `uiautomator2/version.py` `__u2_version__` must match it (`tests/test_version.py`).
- `make server-apk` -- `server/gradlew assembleDebug` and copy the apk to `uiautomator2/assets/u2.apk`. Needs JDK 17 and the Android SDK; takes minutes and is not needed for Python changes.
- `cd server && ./gradlew lint test assembleDebug` -- what `.github/workflows/server.yml` runs, and only when `server/**` changed.

### Commands That Will Fail (Expected)
- `make test` -- Mobile tests require Android device via ADB. Will fail with "Can't find any android device/emulator" - this is EXPECTED.
- `make build` -- Full build: syncs the APK/JAR assets then runs `uv build`. Requires network for the asset sync; use `uv build` to build without re-syncing.
- `make sync` -- Asset download fails due to network restrictions. Not required for core development.

## Validation Scenarios

After making changes, ALWAYS run this validation sequence:

1. **Unit Tests**: `uv run pytest tests/ -v` -- Must pass all 25 tests
2. **Coverage**: `make cov` -- Should complete without errors
3. **Formatting**: `make format` -- Always format before committing  
4. **Build**: `uv build` -- Must complete successfully
5. **CLI Test**: `uv run uiautomator2 --help` -- Should show help output

### Manual Testing Scenarios
- Test version command: `uv run uiautomator2 version`
- Test CLI help: `uv run uiautomator2 --help`
- Verify core imports: `uv run python -c "import uiautomator2; print('Import successful')"`

## Key Components and Structure

### Core Modules (uiautomator2/)
- `__init__.py` -- Main API and connection functions (426 lines, 27% coverage)
- `xpath.py` -- XPath selector implementation (411 lines, 62% coverage)  
- `_selector.py` -- UI element selectors (320 lines, 19% coverage)
- `core.py` -- Core device interaction (214 lines, 21% coverage)
- `watcher.py` -- Event watchers (212 lines, 20% coverage)

### Test Directories
- `tests/` -- Unit tests (25 tests, no device required)
- `e2e_tests/` -- Integration/e2e tests (30 tests, require Android device)
- `demo_tests/` -- Example/demo tests

### Build Configuration
- `pyproject.toml` -- PEP 621 metadata and dependencies, built with hatchling + uv-dynamic-versioning
- `Makefile` -- Build automation (format, test, build, sync commands)
- `.coveragerc` -- Coverage configuration

### Additional Components
- `server/` -- device side Android project, built with gradle (see Device Side Server above)
- `uibox/` -- Go component for Android binary tools (separate build system)

### Documentation
- `README.md` -- Main documentation with usage examples
- `DEVELOP.md` -- Development setup instructions
- `XPATH.md` -- XPath selector documentation
- `CHANGELOG` -- Version history

## Common Development Tasks

### Adding New Features
1. Run existing tests to ensure baseline: `uv run pytest tests/ -v`
2. Implement changes in appropriate module under `uiautomator2/`
3. Add unit tests in `tests/` directory
4. Run tests: `uv run pytest tests/ -v`
5. Format code: `make format`
6. Check coverage: `make cov`
7. Build to verify: `uv build`

### Debugging Issues
- Enable debug logging: Use `-d` flag with CLI commands
- Check import issues: `uv run python -c "import uiautomator2"`
- Device connection issues require actual Android device (expected to fail in this environment)

### Code Style
- Uses isort for import sorting with HANGING_INDENT mode and 120 character line length
- Coverage requirement: Tests should maintain or improve the ~27% coverage baseline
- All code must pass existing unit tests

## Environment Limitations

**CANNOT DO (Expected Failures):**
- Mobile testing without Android device
- Asset synchronization (network blocked)
- Full make build (dependency conflicts)

**CAN DO:**
- Unit testing (tests/ directory)
- Code formatting and linting
- Building with `uv build`
- CLI testing and development
- Core library development

## Time Expectations

- **NEVER CANCEL**: The first `uv sync` takes a few minutes. Set timeout to 8+ minutes.
- Unit tests: ~2.5 seconds
- Coverage tests: ~3.5 seconds  
- Code formatting: ~0.5 seconds
- uv build: ~3 seconds
- Full validation sequence: ~12 seconds

## Key Commands Reference

```bash
# Essential development workflow
uv sync                       # Setup (first run a few minutes, NEVER CANCEL)
uv run pytest tests/ -v       # Unit tests (2.5s)
make format                   # Format (0.5s) 
make cov                      # Coverage (3.5s)
uv build                      # Build (3s)

# CLI testing
uv run uiautomator2 version   # Version check
uv run uiautomator2 --help    # Help system

# Known failures (expected in sandboxed environment)
make test                     # Requires Android device
make sync                     # Network blocked
make build                    # Asset sync needs network
```

Always validate changes with the full sequence: tests → format → coverage → build → CLI test.

## Validation Guarantee

**Every command in these instructions has been validated to work correctly.** If any command fails unexpectedly:

1. First check that you're in the correct directory: `/path/to/uiautomator2`
2. Ensure the uv virtual environment is properly set up: `uv sync`
3. Check for environment issues: `uv run python -c "import uiautomator2; print('OK')"`
4. If problems persist, the issue may be with your environment or changes you've made

Expected validation results:
- Unit tests: 25 tests should pass
- Coverage: Should show ~27% total coverage  
- Format: Should complete without errors (may show "Skipped N files")
- Build: Should create `dist/` directory with wheel and sdist
- CLI: Should display help text starting with "usage: uiautomator2"