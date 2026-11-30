obj-m := snd-soc-hifiberry-amp100cap.o
snd-soc-hifiberry-amp100cap-y := hifiberry_amp100cap.o

KDIR ?= /lib/modules/$(shell uname -r)/build

all: hifiberry-amp100-capture.dtbo
	$(MAKE) -C $(KDIR) M=$(CURDIR) modules

hifiberry-amp100-capture.dtbo: hifiberry-amp100-capture-overlay.dts
	dtc -@ -q -I dts -O dtb -o $@ $<

clean:
	$(MAKE) -C $(KDIR) M=$(CURDIR) clean
	rm -f hifiberry-amp100-capture.dtbo
