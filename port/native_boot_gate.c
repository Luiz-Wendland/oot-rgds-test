/* Native bring-up only. Keep the real game main and platform references
 * in the link probe, but prevent a successful link from being mistaken
 * for a safe game: the pointer-bearing ROM and soundfont gates are open. */
#ifdef TARGET_RGDS_NATIVE_AUDIT
#include <stdio.h>
int Port_NativeBootAllowed(void){
    fprintf(stderr,"AArch64 link probe only: native asset layout and audio lifetime are not certified. No boot.\n");
    return 0;
}
#endif
