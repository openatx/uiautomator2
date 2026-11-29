.PHONY: build

format:
	uv run isort . -m HANGING_INDENT -l 120

test:
	uv run pytest -v mobile_tests/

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

build:
	cd uiautomator2/assets; ./sync.sh; cd -
	rm -fr dist
	uv build -vvv

init:
	if [ ! -f "ApiDemos-debug.apk" ]; then \
		wget https://github.com/appium/appium/raw/master/packages/appium/sample-code/apps/ApiDemos-debug.apk; \
	fi
	uv run python -m adbutils -i ./ApiDemos-debug.apk
