/* Compile with the actual generated decomp headers, not duplicate structs. */
#include "stddef.h"
#include "stdint.h"
#include "ultra64/ultratypes.h"
#include "ultra64/gbi.h"
#include "ultra64/gs2dex.h"
#include "ultra64/abi.h"
#include "ultra64/sptask.h"
#include "ultra64/controller.h"
#include "ultra64/message.h"
#include "quest_hint_commands.h"

#define CHECK_SIZE(type, size) _Static_assert(sizeof(type)==(size), #type " wire size changed")
#define CHECK_OFFSET(type, field, offset) _Static_assert(offsetof(type,field)==(offset), #type "." #field " offset changed")
CHECK_SIZE(s8,1);
CHECK_SIZE(u16,2);
CHECK_SIZE(s32,4);
CHECK_SIZE(u32,4);
CHECK_SIZE(u64,8);
CHECK_SIZE(Gfx,8);
CHECK_SIZE(Gwords,8);
CHECK_OFFSET(Gwords,w1,4);
CHECK_SIZE(Gnoop,8);
CHECK_OFFSET(Gnoop,value,4);
_Static_assert(sizeof(((Gnoop*)0)->value.callback)==4,"NOOP callback address must be a guest word");
_Static_assert(sizeof(((Gnoop*)0)->value.str)==4,"NOOP string address must be a guest word");
_Static_assert(sizeof(((Gnoop*)0)->value.addr)==4,"NOOP payload address must be a guest word");
CHECK_SIZE(Gsetcolor,8);
CHECK_SIZE(Gdma,8);
CHECK_SIZE(Gdma2,8);
CHECK_SIZE(Gvtx,8);
CHECK_SIZE(Vtx,16);
CHECK_OFFSET(Vtx_t,cn,12);
CHECK_SIZE(Mtx,64);
CHECK_SIZE(Vp,16);
CHECK_SIZE(TexRect,16);
/* Both S2DEX views occupy five Gfx words in the display list. */
CHECK_SIZE(uObjBg,40);
CHECK_SIZE(uObjBg_t,40);
CHECK_SIZE(uObjScaleBg_t,40);
#define CHECK_BG_PREFIX(type) \
    CHECK_OFFSET(type,imagePtr,16); \
    CHECK_OFFSET(type,imageLoad,20); \
    CHECK_OFFSET(type,imageFmt,22); \
    CHECK_OFFSET(type,imageSiz,23); \
    CHECK_OFFSET(type,imagePal,24); \
    CHECK_OFFSET(type,imageFlip,26); \
    _Static_assert(sizeof(((type*)0)->imagePtr)==4,"S2DEX texture address must be a guest word")
CHECK_BG_PREFIX(uObjBg_t);
CHECK_BG_PREFIX(uObjScaleBg_t);
CHECK_OFFSET(uObjBg_t,tmemW,28);
CHECK_OFFSET(uObjBg_t,tmemSize,38);
CHECK_OFFSET(uObjScaleBg_t,scaleW,28);
CHECK_OFFSET(uObjScaleBg_t,scaleH,30);
CHECK_OFFSET(uObjScaleBg_t,imageYorig,32);
_Static_assert(_Alignof(uObjBg)==8,"S2DEX descriptor must retain Gfx alignment");
CHECK_SIZE(QuestHintCmd,4);
CHECK_OFFSET(QuestHintCmd,byte0,0);
CHECK_OFFSET(QuestHintCmd,byte1,1);
CHECK_OFFSET(QuestHintCmd,byte2,2);
CHECK_OFFSET(QuestHintCmd,byte3,3);
CHECK_SIZE(Acmd,8);
CHECK_SIZE(OSMesg,8);
CHECK_SIZE(OSMesgQueue,40);
CHECK_OFFSET(OSMesgQueue,msg,32);
_Static_assert(sizeof(*((OSMesgQueue*)0)->msg)==sizeof(void*),
               "OSMesgQueue slots must fit pointers, not u32");
CHECK_SIZE(OSContPad,6);
CHECK_OFFSET(OSContPad,errno,4);
_Static_assert(sizeof(void*)==8,"native AArch64/LP64 build required");
_Static_assert(sizeof(long)==8,"native LP64 build required");
_Static_assert(sizeof(uintptr_t)==sizeof(void*),"uintptr_t must be native width");
_Static_assert(sizeof(size_t)==sizeof(void*),"size_t must be native width");
_Static_assert(UINTPTR_MAX==__UINTPTR_MAX__,"uintptr_t limits must be native width");

/* OSTask is used as a host object by the HLE scheduler: do not mistake
 * its expanded native pointer fields for N64 DMA bytes. Emit sizes and
 * offsets as symbol sizes, which can be inspected without executing ROM. */
#define REPORT(name, value) const unsigned char abi_##name[(value)+1]={0}
REPORT(gfx_size,sizeof(Gfx));
REPORT(vtx_size,sizeof(Vtx));
REPORT(mtx_size,sizeof(Mtx));
REPORT(acmd_size,sizeof(Acmd));
REPORT(ostask_size,sizeof(OSTask));
REPORT(ostask_data_ptr,offsetof(OSTask_t,data_ptr));
REPORT(ostask_data_size,offsetof(OSTask_t,data_size));
REPORT(ostask_pointer,sizeof(((OSTask_t*)0)->data_ptr));
REPORT(oscontpad_size,sizeof(OSContPad));
