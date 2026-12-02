/* Synthetic AArch64 linked records; requires the private patched include tree
 * produced by platform compilation, but no ROM, extracted asset or game link. */
#include <stddef.h>
#include "animation.h"

_Static_assert(sizeof(Gfx) == 8, "N64 graphics command is fixed width");
_Static_assert(sizeof(StandardLimb) == 16 && sizeof(LodLimb) == 24, "native limb layout");
_Static_assert(sizeof(SkeletonHeader) == 16 && offsetof(SkeletonHeader, limbCount) == 8, "native skeleton");
_Static_assert(sizeof(FlexSkeletonHeader) == 24 && offsetof(FlexSkeletonHeader, dListCount) == 16, "native flex");
_Static_assert(sizeof(AnimationHeader) == 32 && sizeof(JointIndex) == 6, "native animation layout");
_Static_assert(offsetof(AnimationHeader, frameData) == 8 &&
               offsetof(AnimationHeader, jointIndices) == 16 &&
               offsetof(AnimationHeader, staticIndexMax) == 24, "native animation offsets");

#ifdef FIXTURE_LINK
Gfx display[1] = {{1}};
LodLimb link_root = { {0, 0, 0}, 0xff, 0xff, {display, 0} };
void *gLinkChildLimbs[1] = { &link_root };
FlexSkeletonHeader gLinkChildSkel = {{gLinkChildLimbs, 1}, 1};
#else
s16 gFairyFrameData[] = {0, 1, 2, 3};
#ifdef FIXTURE_BAD_JOINT
JointIndex gFairyJointIndices[] = {{2, 0, 0}, {0, 1, 0}};
#else
JointIndex gFairyJointIndices[] = {{0, 0, 0}, {0, 1, 0}};
#endif
AnimationHeader gFairyAnim = {{3}, gFairyFrameData, gFairyJointIndices, 1};
StandardLimb fairy_root = {{0, 0, 0}, 0xff, 0xff, 0};
void *gFairyLimbs[1] = { &fairy_root };
SkeletonHeader gFairySkel = {gFairyLimbs, 1};
#endif
