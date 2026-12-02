#include "stddef.h"
#include "audio.h"
#include "font64.h"
#define SAME_SIZE(a,b) _Static_assert(sizeof(a)==sizeof(b),#a " size mismatch")
#define SAME_OFFSET(a,x,b,y) _Static_assert(offsetof(a,x)==offsetof(b,y),#a "." #x " offset mismatch")
SAME_SIZE(Font64Sample,Sample);
SAME_OFFSET(Font64Sample,sampleAddr,Sample,sampleAddr);
SAME_OFFSET(Font64Sample,loop,Sample,loop);
SAME_OFFSET(Font64Sample,book,Sample,book);
SAME_SIZE(Font64Tuned,TunedSample);
SAME_OFFSET(Font64Tuned,tuning,TunedSample,tuning);
SAME_SIZE(Font64Instrument,Instrument);
SAME_OFFSET(Font64Instrument,envelope,Instrument,envelope);
SAME_OFFSET(Font64Instrument,normal,Instrument,normalPitchTunedSample);
SAME_OFFSET(Font64Instrument,high,Instrument,highPitchTunedSample);
SAME_SIZE(Font64Drum,Drum);
SAME_OFFSET(Font64Drum,tuned,Drum,tunedSample);
SAME_OFFSET(Font64Drum,envelope,Drum,envelope);
SAME_SIZE(Font64Sfx,SoundEffect);
SAME_SIZE(Font64Loop,AdpcmLoop);
SAME_OFFSET(Font64Book,coefficients,AdpcmBook,book);
