#define _POSIX_C_SOURCE 200809L
#include "native_hardware.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <errno.h>

#define POLICY "/sys/devices/system/cpu/cpufreq/policy0/"
static int path_join(char *path,size_t cap,const char *root,const char *file){
    int n=snprintf(path,cap,"%s%s",root,file);
    return n>=0&&(size_t)n<cap;
}
static size_t read_blob(const char *root,const char *file,char *buf,size_t cap){
    char path[1024];buf[0]=0;
    if(!path_join(path,sizeof path,root,file))return 0;
    FILE *fp=fopen(path,"rb");if(!fp)return 0;
    size_t n=fread(buf,1,cap-1,fp);
    int overflow=!feof(fp)&&fgetc(fp)!=EOF;
    fclose(fp);
    if(overflow){buf[0]=0;return 0;}
    buf[n]=0;return n;
}
static int line(const char *root,const char *file,char *buf,size_t cap){
    size_t n=read_blob(root,file,buf,cap);
    while(n&&(!buf[n-1]||isspace((unsigned char)buf[n-1])))buf[--n]=0;
    /* Do not print untrusted control bytes from a firmware node. */
    for(size_t i=0;i<n;i++)if((unsigned char)buf[i]<32||(unsigned char)buf[i]>126)buf[i]='?';
    return n!=0;
}
static int token(const char *buf,size_t n,const char *want){
    size_t w=strlen(want);
    for(size_t i=0;i<n;){
        size_t j=i;while(j<n&&buf[j])j++;
        if(j-i==w&&!memcmp(buf+i,want,w))return 1;
        i=j+1;
    }
    return 0;
}
static long freq(const char *root,const char *file){
    char buf[64],*end;
    if(!line(root,file,buf,sizeof buf))return -1;
    errno=0;long value=strtol(buf,&end,10);
    return !errno&&end!=buf&&!*end&&value>0&&value<10000000?value:-1;
}
int rgds_hardware_read(const char *root,RgdsHardware *h){
    if(!root||!h)return 0;
    memset(h,0,sizeof *h);
    char raw[512];
    size_t n=read_blob(root,"/proc/device-tree/compatible",raw,sizeof raw);
    const char *base="/proc/device-tree/model";
    if(!n){n=read_blob(root,"/sys/firmware/devicetree/base/compatible",raw,sizeof raw);base="/sys/firmware/devicetree/base/model";}
    if(n&&token(raw,n,"anbernic,rg-ds-plus")&&token(raw,n,"rockchip,rk3568")){
        h->rgds=2;strcpy(h->compatible,"anbernic,rg-ds-plus / rockchip,rk3568");
    }else if(n&&token(raw,n,"anbernic,rg-ds")&&token(raw,n,"rockchip,rk3568")){
        h->rgds=1;strcpy(h->compatible,"anbernic,rg-ds / rockchip,rk3568");
    }else strcpy(h->compatible,"unknown");
    if(!line(root,base,h->model,sizeof h->model))strcpy(h->model,"unknown");
    if(!line(root,POLICY "scaling_governor",h->governor,sizeof h->governor))strcpy(h->governor,"unavailable");
    line(root,POLICY "scaling_available_governors",h->available,sizeof h->available);
    line(root,POLICY "related_cpus",h->cpus,sizeof h->cpus);
    h->min_khz=freq(root,POLICY "scaling_min_freq");
    h->max_khz=freq(root,POLICY "scaling_max_freq");
    h->hw_max_khz=freq(root,POLICY "cpuinfo_max_freq");
    h->scaling_khz=freq(root,POLICY "scaling_cur_freq");
    h->measured_khz=freq(root,POLICY "cpuinfo_cur_freq");
    return h->rgds!=0;
}
static int available(const char *buf,const char *want){
    size_t n=strlen(want);
    while(*buf){
        while(isspace((unsigned char)*buf))buf++;
        const char *end=buf;while(*end&&!isspace((unsigned char)*end))end++;
        if((size_t)(end-buf)==n&&!memcmp(buf,want,n))return 1;
        buf=end;
    }
    return 0;
}
static int governor_write(const char *root,const char *value){
    char path[1024],actual[64];
    if(!path_join(path,sizeof path,root,POLICY "scaling_governor"))return 0;
    FILE *fp=fopen(path,"w");if(!fp)return 0;
    int ok=fprintf(fp,"%s\n",value)>0;
    if(fclose(fp))ok=0;
    return ok&&line(root,POLICY "scaling_governor",actual,sizeof actual)&&!strcmp(actual,value);
}
int rgds_hardware_performance(const char *root,RgdsCpuLease *lease){
    RgdsHardware h;
    if(!lease||lease->changed||!rgds_hardware_read(root,&h)||h.max_khz<=0||
       !available(h.available,"performance")||!available(h.available,h.governor))return 0;
    if(!strcmp(h.governor,"performance"))return 1;
    strcpy(lease->previous,h.governor);
    /* Same CPU governor as BananaOS's superdrastic profile; unlike that
     * profile preserve existing caps and GPU governor. Never write MHz. */
    if(governor_write(root,"performance")){lease->changed=1;return 1;}
    /* A write can succeed while its verification fails. Best effort undo. */
    (void)governor_write(root,lease->previous);return 0;
}
int rgds_hardware_restore(const char *root,RgdsCpuLease *lease){
    if(!lease||!lease->changed)return 1;
    RgdsHardware h;
    if(!rgds_hardware_read(root,&h)||!strcmp(h.governor,"unavailable"))return 0;
    /* Do not override a firmware change made while the port was running. */
    if(!strcmp(h.governor,"performance")&&!governor_write(root,lease->previous))return 0;
    memset(lease,0,sizeof *lease);return 1;
}
static RgdsCpuLease cpu_lease;
void rgds_native_hardware_report(void){
    RgdsHardware h;rgds_hardware_read("",&h);
    fprintf(stderr,"[rgds-clock] model=%s compatible=%s policy=policy0 cpus=%s governor=%s min_khz=%ld max_khz=%ld hardware_max_khz=%ld scaling_cur_khz=%ld cpuinfo_cur_khz=%ld\n",
        h.model,h.compatible,h.cpus[0]?h.cpus:"unavailable",h.governor,h.min_khz,h.max_khz,h.hw_max_khz,h.scaling_khz,h.measured_khz);
}
void rgds_native_hardware_start(void){
    const char *profile=getenv("RGDS_NATIVE_CPU_PROFILE");
    int requested=profile&&!strcmp(profile,"performance");
    rgds_native_hardware_report();
    if(requested){
        int ok=rgds_hardware_performance("",&cpu_lease);
        fprintf(stderr,"[rgds-clock] requested=performance inherited_cap=1 gpu_unchanged=1 result=%s changed=%d\n",ok?"verified":"unavailable",cpu_lease.changed);
        rgds_native_hardware_report();
    }else fprintf(stderr,"[rgds-clock] requested=inherit; firmware owns frequencies\n");
}
void rgds_native_hardware_stop(void){
    if(cpu_lease.changed)fprintf(stderr,"[rgds-clock] restore=%s\n",rgds_hardware_restore("",&cpu_lease)?"ok":"failed");
}
