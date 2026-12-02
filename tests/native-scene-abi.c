#include "stddef.h"
#include "scene.h"
#include "dma.h"
#include "native_dma.h"
#define OFF(t,f,n) _Static_assert(offsetof(t,f)==n,#t "." #f)
_Static_assert(sizeof(SceneCmd)==16,"native scene command stride");
_Static_assert(sizeof(DmaEntry)==sizeof(NativeDmaEntry),"DMA native stride");
OFF(DmaEntry,romStart,16);OFF(DmaEntry,romEnd,24);
OFF(SCmdBase,data2,8);OFF(SCmdActorEntryList,data,8);
OFF(SCmdRoomList,data,8);OFF(SCmdColHeader,data,8);OFF(SCmdMiscSettings,area,8);
OFF(SCmdWindSettings,x,8);OFF(SCmdTimeSettings,hour,8);
OFF(SCmdSkyboxSettings,skyboxId,8);OFF(SCmdSkyboxDisables,skyboxDisabled,8);
OFF(SCmdSoundSettings,natureAmbienceId,10);OFF(SCmdSoundSettings,seqId,11);OFF(SCmdEchoSettings,echo,11);
static ActorEntry actor[1];
static SceneCmd cmds[]={
    SCENE_CMD_ACTOR_LIST(1,actor),
    SCENE_CMD_SOUND_SETTINGS(2,3,4),
    SCENE_CMD_END()
};
int main(void){
    if(cmds[0].actorEntryList.data!=actor||cmds[0].actorEntryList.length!=1)return 1;
    if(cmds[1].soundSettings.specId!=2||cmds[1].soundSettings.natureAmbienceId!=3||cmds[1].soundSettings.seqId!=4)return 2;
    if(cmds[2].base.code!=SCENE_CMD_ID_END)return 3;
    return 0;
}
