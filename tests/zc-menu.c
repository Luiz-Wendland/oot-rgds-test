#include "rgds/zc_menu_logic.h"
#include <stdio.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"menu line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(void){
    ZcChord c={0};int quit=0;uint32_t s=0;
    CHECK(!zc_chord_event(&c,1,1)&&!zc_chord_event(&c,1,2)&&!zc_chord_event(&c,1,0));
    CHECK(!zc_chord_event(&c,1,1));CHECK(zc_chord_event(&c,0,1)&&c.eat_start);
    CHECK(!zc_chord_event(&c,0,2));s=zc_menu_toggle(s);CHECK(s==RG64_ZC_UI_OPEN);
    CHECK(!zc_chord_event(&c,1,0)&&c.eat_start);
    CHECK(!zc_chord_event(&c,0,0)&&!c.eat_start);
    CHECK(!zc_chord_event(&c,0,1));CHECK(zc_chord_event(&c,1,1)&&c.eat_start);
    CHECK(!zc_chord_event(&c,1,2));CHECK(!zc_chord_event(&c,0,0));
    s=zc_menu_key(s,MENU_K_RIGHT,&quit);CHECK(!quit&&(s&3)==1);
    s=zc_menu_key(s,MENU_K_A,&quit);CHECK(!quit&&(s&3)==2);
    s=zc_menu_key(s,MENU_K_RIGHT,&quit);CHECK(!quit&&(s&3)==0);
    s=zc_menu_key(s,MENU_K_LEFT,&quit);CHECK(!quit&&(s&3)==2);
    s=zc_menu_key(s,MENU_K_DOWN,&quit);CHECK(!quit&&(s&RG64_ZC_UI_EXIT_ROW));
    s=zc_menu_key(s,MENU_K_A,&quit);CHECK(!quit&&(s&RG64_ZC_UI_CONFIRM));
    s=zc_menu_key(s,MENU_K_CLOSE,&quit);CHECK(!quit&&!(s&RG64_ZC_UI_CONFIRM));
    s=zc_menu_key(s,MENU_K_A,&quit);CHECK(!quit);
    s=zc_menu_key(s,MENU_K_A,&quit);CHECK(quit&&s==2);
    s=zc_menu_key(s,MENU_K_A,&quit);CHECK(!quit&&s==2);
    CHECK(zc_menu_toggle(zc_menu_toggle(s))==s);
    puts("F+START chord, FPS menu and explicit exit passed");return 0;
}
