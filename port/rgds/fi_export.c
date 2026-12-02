#ifdef TARGET_RGDS_ZC
#include "fi_export.h"
#include <stdlib.h>
#include <string.h>
static int address(uintptr_t v,uint32_t *out){
    if(v>UINT32_MAX||v<RG64_FI_BASE)return 0;
    *out=(uint32_t)v;return 1;
}
static int cmp(const void *a,const void *b){
    uint32_t x,y;memcpy(&x,a,4);memcpy(&y,b,4);
    return x<y?-1:x>y;
}
static int pack(const FiRepl *r,uint32_t dl,uint32_t end,uint32_t step,rg64_fi_packet *p,int full){
    if(!r||!p||r->n<0||r->n>FI_REPL_MAX||r->nSkin<0||r->nSkin>FI_SKIN_MAX||
       r->nTile<0||r->nTile>FI_TILE_HASH||r->nCmd<0||r->nCmd>FI_CMD_HASH)return 0;
    /* Deterministic captures need zeroed tails. Local synchronous replay
     * consumes only declared records, validated by both endpoints. */
    memset(p,0,full?sizeof *p:offsetof(rg64_fi_packet,matrix));
    p->magic=RG64_FI_MAGIC;p->version=RG64_FI_VERSION;p->dl=dl;p->end=end;p->step=step;
    for(unsigned i=0;i<FI_REPL_HASH;i++)if(r->key[i]){
        if(p->matrices>=RG64_FI_MTX_MAX||r->idx[i]<0||r->idx[i]>=r->n)return 0;
        rg64_fi_matrix *m=&p->matrix[p->matrices++];
        if(!address((uintptr_t)r->key[i],&m->addr))return 0;
        memcpy(m->matrix,r->m[r->idx[i]],sizeof m->matrix);
    }
    for(int i=0;i<r->nSkin;i++){
        rg64_fi_skin *s=&p->skin[p->skins++];
        if(!address(r->skin[i].dest,&s->addr)||r->skin[i].off>FI_SKIN_VTX)return 0;
        s->bytes=r->skin[i].len;
        uint32_t src=r->skin[i].off*16u;
        if(!s->bytes||s->bytes>sizeof r->vtx-src||s->bytes>sizeof p->vertices-p->vertex_bytes)return 0;
        s->offset=p->vertex_bytes;
        memcpy(p->vertices+s->offset,r->vtx+src,s->bytes);
        p->vertex_bytes+=s->bytes;
    }
    for(unsigned i=0;i<FI_TILE_HASH;i++)if(r->tkey[i]){
        if(p->tiles>=RG64_FI_TILE_MAX)return 0;
        rg64_fi_tile *t=&p->tile[p->tiles++];
        if(!address((uintptr_t)r->tkey[i],&t->addr))return 0;
        t->w0=r->tw0[i];t->w1=r->tw1[i];
    }
    for(unsigned i=0;i<FI_CMD_HASH;i++)if(r->ckey[i]){
        if(p->commands>=RG64_FI_CMD_MAX)return 0;
        rg64_fi_command *q=&p->command[p->commands++];
        if(!address((uintptr_t)r->ckey[i],&q->addr))return 0;
        memcpy(q->words,r->cw[i],sizeof q->words);
    }
    if(p->matrices!=(unsigned)r->n||p->tiles!=(unsigned)r->nTile||p->commands!=(unsigned)r->nCmd)return 0;
    qsort(p->matrix,p->matrices,sizeof p->matrix[0],cmp);
    qsort(p->skin,p->skins,sizeof p->skin[0],cmp);
    qsort(p->tile,p->tiles,sizeof p->tile[0],cmp);
    qsort(p->command,p->commands,sizeof p->command[0],cmp);
    return rg64_fi_validate(p);
}
int rgds_fi_pack(const FiRepl *r,uint32_t dl,uint32_t end,uint32_t step,rg64_fi_packet *p){return pack(r,dl,end,step,p,1);}
int rgds_fi_pack_live(const FiRepl *r,uint32_t dl,uint32_t end,uint32_t step,rg64_fi_packet *p){return pack(r,dl,end,step,p,0);}
#endif
