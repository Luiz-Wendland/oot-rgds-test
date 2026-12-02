#include "rgds/native_hardware.h"
#include <stdio.h>
#include <string.h>
#define CHECK(x) do {if(!(x)){fprintf(stderr,"hardware fixture:%d %s\n",__LINE__,#x);return 1;}}while(0)
int main(int argc,char **argv){
    CHECK(argc==3);RgdsHardware h;RgdsCpuLease lease={0};
    CHECK(rgds_hardware_read(argv[1],&h)&&h.rgds==2);
    CHECK(!strcmp(h.model,"Anbernic RG DS Plus")&&!strcmp(h.governor,"schedutil"));
    CHECK(h.min_khz==408000&&h.max_khz==1416000&&h.hw_max_khz==1992000&&h.scaling_khz==1104000&&h.measured_khz==-1);
    CHECK(rgds_hardware_performance(argv[1],&lease)&&lease.changed);
    CHECK(rgds_hardware_read(argv[1],&h)&&!strcmp(h.governor,"performance")&&h.max_khz==1416000);
    CHECK(rgds_hardware_restore(argv[1],&lease)&&!lease.changed);
    CHECK(rgds_hardware_read(argv[1],&h)&&!strcmp(h.governor,"schedutil"));
    CHECK(!rgds_hardware_performance(argv[2],&lease)&&!lease.changed);
    CHECK(!rgds_hardware_read(argv[2],&h)&&!strcmp(h.governor,"schedutil"));
    puts("RG DS Plus detection, inherited frequency cap, governor lease, restoration and unknown-device refusal passed");return 0;
}
