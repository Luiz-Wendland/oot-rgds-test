#ifndef PORT_RGDS_FI_EXPORT_H
#define PORT_RGDS_FI_EXPORT_H
#include "../frame_interp.h"
#include "rg64_fi_wire.h"
int rgds_fi_pack(const FiRepl *r,uint32_t dl,uint32_t end,uint32_t step,rg64_fi_packet *p);
/* Borrowed local packet only. Unused bytes are not serializable. */
int rgds_fi_pack_live(const FiRepl *r,uint32_t dl,uint32_t end,uint32_t step,rg64_fi_packet *p);
#endif
