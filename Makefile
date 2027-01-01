ORG ?= 2000
BUILD ?= build
C = src/kimdos/c
IMAGES = src/kimdos/images
IMAGE_ORGS = 0400 2000 C000
# remote mode needs more RAM than $0400-$13FF has
REMOTE ?= $(if $(filter 0400,$(ORG)),0,1)
PYTHON ?= python3
FASTLINK := $(shell $(PYTHON) -m kimtape.fastlink)
AS = ca65
AFLAGS = -I asm/include -I $(FASTLINK) -g
LIB = $(BUILD)/kimdos.lib
LIBSRC = $(wildcard asm/lib/*.s)
LIBOBJ = $(LIBSRC:asm/lib/%.s=$(BUILD)/lib/%.o) $(BUILD)/lib/fastlink.o
APPOBJ = $(BUILD)/app/shell-r$(REMOTE).o $(BUILD)/app/fastlink.o \
	$(if $(filter 1,$(REMOTE)),$(BUILD)/app/remote.o)

MOS_IMAGE ?= $(shell sed -n "s/^FROM //p" $(C)/Dockerfile)
MOS_RUN ?= docker run --rm -u $(shell id -u):$(shell id -g) -v $(CURDIR):$(CURDIR) -w $(CURDIR)
MOS_CC ?= $(MOS_RUN) $(MOS_IMAGE) mos-common-clang
MOS_AR ?= $(MOS_RUN) --entrypoint llvm-ar $(MOS_IMAGE)
MOS_CFLAGS = -Os -flto -Wall -Wextra -Werror -I $(C)/include
CBUILD = $(BUILD)/c
CLIBOBJ = $(addprefix $(CBUILD)/,iec.o con.o dos.o dir.o)

# The KIM-1's addresses, from retrochipmap; KIM1_ARGS=--check compares them.
KIM1_EXPORT = $(PYTHON) -m retrochipmap.export kim1 --labels ram,monitor --prefix KIM_
KIM1_C = START GETCH OUTCH USER_PAD USER_PADD

.PHONY: all clean clib images kim1
all: $(BUILD)/kimdos-$(ORG).bin $(BUILD)/kimdos-$(ORG).ptp

$(BUILD)/lib/%.o: asm/lib/%.s $(wildcard asm/include/*.inc)
	@mkdir -p $(@D)
	$(AS) $(AFLAGS) -o $@ $<

$(BUILD)/lib/fastlink.o: $(FASTLINK)/fastlink.s $(FASTLINK)/fastlink.inc
	@mkdir -p $(@D)
	$(AS) $(AFLAGS) -o $@ $<

# the image's copy keeps its timed loops in FLCODE, after the jump table
$(BUILD)/app/fastlink.o: $(FASTLINK)/fastlink.s $(FASTLINK)/fastlink.inc
	@mkdir -p $(@D)
	$(AS) $(AFLAGS) -D FL_OWNSEG=1 -o $@ $<

$(BUILD)/app/shell-r$(REMOTE).o: asm/app/shell.s $(wildcard asm/include/*.inc)
	@mkdir -p $(@D)
	$(AS) $(AFLAGS) -D REMOTE=$(REMOTE) -o $@ $<

$(LIB): $(LIBOBJ)
	rm -f $@
	ar65 a $@ $^

$(BUILD)/app/%.o: asm/app/%.s $(wildcard asm/include/*.inc)
	@mkdir -p $(@D)
	$(AS) $(AFLAGS) -o $@ $<

$(BUILD)/kimdos-$(ORG).bin: $(APPOBJ) $(LIB) asm/cfg/ram.cfg
	ld65 -C asm/cfg/ram.cfg -D __ORG__=0x$(ORG) -Ln $(@:.bin=.lbl) \
		-m $(@:.bin=.map) -o $@ $(APPOBJ) $(LIB)

$(BUILD)/kimdos-$(ORG).ptp: $(BUILD)/kimdos-$(ORG).bin
	kimtape convert $< --at $(ORG) -o $@

clib: $(CBUILD)/libkimdos.a $(CBUILD)/kdtest.bin

$(CBUILD)/%.o: $(C)/src/%.s $(C)/include/kim1.inc
	@mkdir -p $(@D)
	$(MOS_CC) -I $(C)/include -c -o $@ $<

$(CBUILD)/%.o: $(C)/src/%.c $(C)/src/kdint.h $(C)/include/kimdos.h
	@mkdir -p $(@D)
	$(MOS_CC) $(MOS_CFLAGS) -c -o $@ $<

$(CBUILD)/crt.o: $(C)/kim1/crt.s $(C)/include/kim1.inc
	@mkdir -p $(@D)
	$(MOS_CC) -I $(C)/include -c -o $@ $<

$(CBUILD)/libkimdos.a: $(CLIBOBJ)
	rm -f $@
	$(MOS_AR) rcs $@ $^

$(CBUILD)/kdtest.bin: $(C)/test/kdtest.c $(CBUILD)/crt.o $(CBUILD)/libkimdos.a $(C)/kim1/link.ld
	$(MOS_CC) $(MOS_CFLAGS) -T $(C)/kim1/link.ld -o $(@:.bin=) $< $(CBUILD)/crt.o $(CBUILD)/libkimdos.a
	mv $(@:.bin=) $@

kim1:
	$(KIM1_EXPORT) SAL SAH EAL EAH ID POINTL POINTH $(KIM1_C) $(KIM1_ARGS) \
		--output asm/include/kim1.inc
	$(KIM1_EXPORT) $(KIM1_C) --format gas $(KIM1_ARGS) --output $(C)/include/kim1.inc

# The shell images packaged in the wheel.
images:
	for org in $(IMAGE_ORGS); do $(MAKE) ORG=$$org || exit 1; done
	mkdir -p $(IMAGES)
	cp $(foreach o,$(IMAGE_ORGS),$(addprefix $(BUILD)/kimdos-$(o).,bin ptp lbl)) $(IMAGES)/

clean:
	rm -rf $(BUILD) $(IMAGES)
