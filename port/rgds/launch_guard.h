#ifndef RGDS_LAUNCH_GUARD_H
#define RGDS_LAUNCH_GUARD_H
/* Linux device-wide claim for opted-in RGDS ARM64 ports. Keep the returned
 * descriptor open until process exit. The kernel releases it after a crash. */
int rgds_launch_claim(void);
/* Call after the play claim, before any diagnostic or device initialization. */
int rgds_launch_redirect_log(void);
#endif
