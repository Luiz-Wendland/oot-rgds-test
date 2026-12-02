#include "rgds/fi_export.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"fi-export line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(void){
    FiRepl *r=calloc(1,sizeof *r);rg64_fi_packet *p=malloc(sizeof *p);
    CHECK(r&&p);
    uint32_t b=RG64_FI_BASE,e=b+0x10000;
    r->n=2;r->key[1]=(void*)(uintptr_t)(b+0x300);r->idx[1]=0;r->m[0][0]=3.0f;
    r->key[100]=(void*)(uintptr_t)(b+0x200);r->idx[100]=1;r->m[1][0]=2.0f;
    r->nSkin=1;r->skin[0].dest=b+0x400;r->skin[0].off=4;r->skin[0].len=16;r->vtx[64]=23;
    r->nTile=1;r->tkey[2]=(void*)(uintptr_t)(b+0x500);r->tw0[2]=0xf2000000;
    r->nCmd=1;r->ckey[3]=(void*)(uintptr_t)(b+0x600);r->cw[3][0]=0xfa000000;r->cw[3][1]=7;
    CHECK(rgds_fi_pack(r,b,e,1,p));
    CHECK(p->matrices==2&&p->matrix[0].addr==b+0x200&&rg64_fi_mtx(p,b+0x300)[0]==3.0f);
    CHECK(((const unsigned char*)rg64_fi_vtx(p,b+0x400,16))[0]==23&&p->vertex_bytes==16);
    CHECK(rg64_fi_scroll(p,b+0x500)->w0==0xf2000000&&rg64_fi_cmd(p,b+0x600)[1]==7);
    CHECK(p->vertices[16]==0);
    rg64_fi_packet *live=malloc(sizeof *live);CHECK(live);
    memset(live,0xa5,sizeof *live);CHECK(rgds_fi_pack_live(r,b,e,1,live));
    CHECK(!memcmp(p,live,offsetof(rg64_fi_packet,matrix)));
    CHECK(!memcmp(p->matrix,live->matrix,p->matrices*sizeof p->matrix[0]));
    CHECK(!memcmp(p->skin,live->skin,p->skins*sizeof p->skin[0]));
    CHECK(!memcmp(p->tile,live->tile,p->tiles*sizeof p->tile[0]));
    CHECK(!memcmp(p->command,live->command,p->commands*sizeof p->command[0]));
    CHECK(!memcmp(p->vertices,live->vertices,p->vertex_bytes)&&live->vertices[16]==0xa5);
    free(live);
    r->idx[1]=2;CHECK(!rgds_fi_pack(r,b,e,1,p));r->idx[1]=0;
    r->skin[0].off=FI_SKIN_VTX;CHECK(!rgds_fi_pack(r,b,e,1,p));r->skin[0].off=4;
#if UINTPTR_MAX > UINT32_MAX
    r->key[1]=(void*)(uintptr_t)(UINT64_C(0x100000000)+b+0x300);
    CHECK(!rgds_fi_pack(r,b,e,1,p));r->key[1]=(void*)(uintptr_t)(b+0x300);
#endif
    r->nCmd=0;CHECK(!rgds_fi_pack(r,b,e,1,p));
    free(r);free(p);puts("FiRepl to RFI1 export passed");return 0;
}
