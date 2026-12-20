.PHONY: build flash download restore check clean

build:
	./scripts/build.sh

flash:
	python3 scripts/flash_uno_r4_wifi.py

download:
	python3 scripts/download_mode.py

restore:
	python3 scripts/restore_arduino_firmware.py

check:
	python3 scripts/flash_uno_r4_wifi.py --check

clean:
	rm -rf .pio build_output firmware/WLED_*_UNO_R4_WiFi.bin firmware/SHA256SUMS
