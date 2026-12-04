.PHONY: build server-apk server-jar

format:
	uv run isort . -m HANGING_INDENT -l 120

test:
	uv run pytest -v e2e_tests/

# Device API tests against the in-process fake device (tests/mockdevice.py).
# `make cov` also picks them up because they live under tests/.
mocktest:
	uv run pytest -v tests/test_mock_device.py

covtest:
	uv run coverage run -m pytest -v demo_tests tests
	uv run coverage html --include 'uiautomator2/**'


cov:
	uv run pytest -v tests/ \
			--cov-config=.coveragerc \
			--cov uiautomator2 \
			--cov-report xml \
			--cov-report term \
			--junitxml=junit.xml -o junit_family=legacy


sync:
	cd uiautomator2/assets; ./sync.sh; cd -

# Build the device side server from server/ and drop it into assets/. Needs
# JDK 17 and the Android SDK; `make sync` downloads the published apk instead.
server-apk:
	cd server && ./gradlew assembleDebug
	cp server/app/build/outputs/apk/debug/app-debug.apk uiautomator2/assets/u2.apk

# Historical name of the target, the artifact is an apk since server 0.5.0.
server-jar: server-apk

build:
	cd uiautomator2/assets; ./sync.sh; cd -
	rm -fr dist
	uv build -vvv

init:
	if [ ! -f "ApiDemos-debug.apk" ]; then \
		wget https://github.com/appium/appium/raw/master/packages/appium/sample-code/apps/ApiDemos-debug.apk; \
	fi
	uv run python -m adbutils -i ./ApiDemos-debug.apk
