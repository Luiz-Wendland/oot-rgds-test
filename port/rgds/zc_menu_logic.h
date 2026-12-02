#ifndef RGDS_ZC_MENU_LOGIC_H
#define RGDS_ZC_MENU_LOGIC_H
#include "rg64_oot_zc_wire.h"
#include "../miyoo/miyoo.h"
/* F alone, release, hold and autorepeat never quit or toggle. Either chord
 * order works. START remains consumed until its physical release. */
typedef struct { unsigned f,start,latched,eat_start; } ZcChord;
static inline int zc_chord_event(ZcChord *c,int f_key,int value){
    if(value!=0&&value!=1)return 0;
    if(f_key)c->f=(unsigned)value;
    else {c->start=(unsigned)value;if(!value)c->eat_start=0;}
    if(!c->f||!c->start)c->latched=0;
    if(c->f&&c->start&&!c->latched){
        c->latched=c->eat_start=1;return 1;
    }
    return 0;
}
static inline uint32_t zc_menu_toggle(uint32_t state){
    return (state&RG64_ZC_UI_MODE_MASK)|((state&RG64_ZC_UI_OPEN)?0u:RG64_ZC_UI_OPEN);
}
/* Only two separate A presses on the selected Quit row can request exit. */
static inline uint32_t zc_menu_key(uint32_t state,int key,int *quit){
    *quit=0;
    if(!(state&RG64_ZC_UI_OPEN))return state;
    unsigned mode=state&RG64_ZC_UI_MODE_MASK;
    if(key==MENU_K_CLOSE){
        if(state&RG64_ZC_UI_CONFIRM)return state&~RG64_ZC_UI_CONFIRM;
        return mode;
    }
    if(key==MENU_K_UP||key==MENU_K_DOWN)return (state^RG64_ZC_UI_EXIT_ROW)&~RG64_ZC_UI_CONFIRM;
    if(state&RG64_ZC_UI_EXIT_ROW){
        if(key==MENU_K_A){
            if(state&RG64_ZC_UI_CONFIRM){*quit=1;return mode;}
            return state|RG64_ZC_UI_CONFIRM;
        }
        return state&~RG64_ZC_UI_CONFIRM;
    }
    if(key==MENU_K_LEFT||key==MENU_K_RIGHT||key==MENU_K_A){
        mode=(mode+(key==MENU_K_LEFT?2u:1u))%3u;
        return (state&~RG64_ZC_UI_MODE_MASK)|mode;
    }
    return state;
}
#endif
