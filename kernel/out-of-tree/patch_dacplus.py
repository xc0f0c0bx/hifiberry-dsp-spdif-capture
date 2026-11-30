#!/usr/bin/env python3
"""Turn the stock HiFiBerry DAC+/Amp100 machine driver (sound/soc/bcm/hifiberry_dacplus.c, GPL v2) into
'hifiberry_amp100cap.c': same playback behaviour, plus a capture-only second codec on the same I2S link
(HiFiBerry's dummy 'dacplusdsp' codec) so the DSP add-on's SDATA_OUT3 -> GPIO20 stream becomes an ALSA
capture device.

Changes (each must match exactly once, else the script aborts and changes nothing):
  1. codec array: pcm512x (playback) + dacplusdsp-codec/dacplusdsp-hifi (capture); pcm512x stays codec 0,
     so every snd_soc_rtd_to_codec(rtd, 0) in the driver still addresses the PCM5122.
  2. compatible 'hifiberry,hifiberry-dacplus' -> 'nexx,hifiberry-amp100-capture' (stock driver won't bind)
  3. platform driver name -> 'snd-rpi-hifiberry-amp100cap'
  4. startup()/shutdown(): return early for capture substreams, so opening/closing a recording never
     touches the amp mute GPIO or the LEDs.
The ALSA card name/driver name stay ('sndrpihifiberry' / 'HifiberryDacp') so PipeWire, the filter chain
and sigmatcpserver keep seeing the same card.

usage: patch_dacplus.py hifiberry_dacplus.c hifiberry_amp100cap.c
"""
import re
import sys

src, dst = sys.argv[1], sys.argv[2]
c = open(src, encoding='utf-8').read()


def once(old, new, text):
    n = text.count(old)
    if n != 1:
        sys.exit(f'ABORT: expected exactly one occurrence of {old!r}, found {n}')
    return text.replace(old, new)


c = once('DAILINK_COMP_ARRAY(COMP_CODEC("pcm512x.1-004d", "pcm512x-hifi")),',
         'DAILINK_COMP_ARRAY(COMP_CODEC("pcm512x.1-004d", "pcm512x-hifi"),\n'
         '\t\t\t   COMP_CODEC("dacplusdsp-codec", "dacplusdsp-hifi")),', c)
c = once('{ .compatible = "hifiberry,hifiberry-dacplus", },',
         '{ .compatible = "nexx,hifiberry-amp100-capture", },', c)
c = once('.name   = "snd-rpi-hifiberry-dacplus",', '.name   = "snd-rpi-hifiberry-amp100cap",', c)

for fn, ret in (('startup', 'return 0;'), ('shutdown', 'return;')):
    m = list(re.finditer(r'static (?:int|void) \w*_' + fn + r'\(\s*struct snd_pcm_substream \*substream\)\s*\{', c))
    if len(m) != 1:
        sys.exit(f'ABORT: {fn}() not found exactly once ({len(m)})')
    body = m[0].end()
    blank = c.find('\n\n', body)            # first blank line = end of the local declarations
    if blank < 0 or c.find('}', body) < blank or '->component;' not in c[body:blank]:
        sys.exit(f'ABORT: declaration block of {fn}() not found')
    guard = f'\n\tif (substream->stream != SNDRV_PCM_STREAM_PLAYBACK)\n\t\t{ret}\t/* capture: leave amp/LEDs alone */\n'
    c = c[:blank + 1] + guard + c[blank + 1:]

# out-of-tree build: the kernel headers package has neither drivers/gpio/gpiolib.h nor sound/soc/codecs/pcm512x.h.
# gpiolib.h only supplies gpiod_hwgpio() for two log messages -> use the exported desc_to_gpio();
# pcm512x.h (register names) is fetched next to the source by build_install.sh.
c = once('#include <../drivers/gpio/gpiolib.h>\n', '', c)
c = once('#include "../codecs/pcm512x.h"', '#include "pcm512x.h"', c)
n = c.count('gpiod_hwgpio(')
if n != 2:
    sys.exit(f'ABORT: expected 2 gpiod_hwgpio() calls, found {n}')
c = c.replace('gpiod_hwgpio(', 'desc_to_gpio(')

c = once('MODULE_DESCRIPTION("ASoC Driver for HiFiBerry DAC+");',
         'MODULE_DESCRIPTION("HiFiBerry Amp100 + DSP add-on with SDATA_OUT3 capture");', c)
open(dst, 'w', encoding='utf-8').write(c)
print(f'wrote {dst}')
