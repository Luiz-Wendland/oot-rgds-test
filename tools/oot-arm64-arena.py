#!/usr/bin/env python3
"""Keep OoT native room/object DMA within their owning scene allocations."""
from pathlib import Path

def one(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected arena patch anchor: {old!r}")
    return text.replace(old, new, 1)

def game(text):
    text = one(text, '    void* thaStart = gameState->tha.start;',
        '    void* thaStart = gameState->tha.start;\n    size_t requested = size;')
    text = one(text, '    if ((systemMaxFree - 0x10) < size) {',
        '    if (systemMaxFree <= 0x10) port_native_arena_reject("gameplay", requested);\n'
        '    if ((systemMaxFree - 0x10) < size) {')
    text = one(text, '        PRINTF(T("ハイラル再確保成功',
        '        port_native_arena_sample("gameplay", size, size, requested);\n'
        '        PRINTF(T("ハイラル再確保成功')
    return '#include "native_arena.h"\n' + text

def objects(text):
    text = one(text,
        '    objectCtx->slots[objectCtx->numEntries].id = objectId;\n'
        '    size = gObjectTable[objectId].vromEnd - gObjectTable[objectId].vromStart;',
        '''    if (objectId <= OBJECT_INVALID || objectId >= ARRAY_COUNT(gObjectTable) ||
        objectCtx->numEntries >= ARRAY_COUNT(objectCtx->slots) ||
        gObjectTable[objectId].vromEnd < gObjectTable[objectId].vromStart)
        port_native_arena_reject("persistent object metadata", 0);
    size = gObjectTable[objectId].vromEnd - gObjectTable[objectId].vromStart;
    if (!port_native_arena_span((uintptr_t)objectCtx->spaceStart, (uintptr_t)objectCtx->spaceEnd,
                                (uintptr_t)objectCtx->slots[objectCtx->numEntries].segment, size))
        port_native_arena_reject("persistent object", size);
    objectCtx->slots[objectCtx->numEntries].id = objectId;''')
    text = one(text, '    objectCtx->spaceStart = objectCtx->slots[0].segment =',
        '''    if (!port_native_arena_tail((uintptr_t)play->state.tha.head, (uintptr_t)play->state.tha.tail, spaceSize))
        port_native_arena_reject("object bank allocation", spaceSize);
    objectCtx->spaceStart = objectCtx->slots[0].segment =''')
    text = one(text, '    objectCtx->mainKeepSlot = Object_LoadPersistent(objectCtx, OBJECT_GAMEPLAY_KEEP);',
        '''    if (!objectCtx->spaceStart) port_native_arena_reject("object bank allocation", spaceSize);
    port_native_arena_sample("gameplay after object bank", play->state.tha.size,
                             THA_GetRemaining(&play->state.tha), spaceSize);
    objectCtx->mainKeepSlot = Object_LoadPersistent(objectCtx, OBJECT_GAMEPLAY_KEEP);''')
    return '#include "native_arena.h"\n' + text

def rooms(text):
    text = one(text, '            roomSize = roomList[i].vromEnd - roomList[i].vromStart;',
        '''            if (roomList[i].vromEnd < roomList[i].vromStart)
                port_native_arena_reject("room VROM metadata", 0);
            roomSize = roomList[i].vromEnd - roomList[i].vromStart;''')
    text = one(text, '            frontRoomSize = (frontRoom < 0)',
        '''            if (frontRoom >= play->roomList.count || backRoom >= play->roomList.count)
                port_native_arena_reject("room transition index", 0);
            frontRoomSize = (frontRoom < 0)''')
    text = one(text, '            cumulRoomSize = (frontRoom != backRoom)',
        '''            if (frontRoom != backRoom && frontRoomSize > (u32)-1 - backRoomSize)
                port_native_arena_reject("room transition capacity", 0);
            cumulRoomSize = (frontRoom != backRoom)''')
    text = one(text, '    roomCtx->bufPtrs[0] = GAME_STATE_ALLOC(&play->state, roomBufferSize, "../z_room.c", 946);',
        '''    if (!port_native_arena_tail((uintptr_t)play->state.tha.head, (uintptr_t)play->state.tha.tail, roomBufferSize))
        port_native_arena_reject("room buffer allocation", roomBufferSize);
    roomCtx->bufPtrs[0] = GAME_STATE_ALLOC(&play->state, roomBufferSize, "../z_room.c", 946);
    if (!roomCtx->bufPtrs[0]) port_native_arena_reject("room buffer allocation", roomBufferSize);
    port_native_arena_sample("gameplay after room buffer", play->state.tha.size,
                             THA_GetRemaining(&play->state.tha), roomBufferSize);''')
    text = one(text,
        '        u32 size;\n\n        roomCtx->prevRoom = roomCtx->curRoom;',
        '''        u32 size;
        uintptr_t dst;
        uintptr_t top;
        if (roomNum < 0 || roomNum >= play->roomList.count || roomCtx->activeBufPage > 1 ||
            play->roomList.romFiles[roomNum].vromEnd < play->roomList.romFiles[roomNum].vromStart)
            port_native_arena_reject("room DMA metadata", 0);
        size = play->roomList.romFiles[roomNum].vromEnd - play->roomList.romFiles[roomNum].vromStart;
        top = (uintptr_t)roomCtx->bufPtrs[roomCtx->activeBufPage];
        if (!size || top < (roomCtx->activeBufPage ? 15 : 7) || (roomCtx->activeBufPage && size > top - 15))
            port_native_arena_reject("room DMA offset", size);
        dst = ALIGN16(top - (roomCtx->activeBufPage ? (uintptr_t)size + 15 : 7));
        if (!port_native_arena_span((uintptr_t)roomCtx->bufPtrs[0], (uintptr_t)roomCtx->bufPtrs[1], dst, size))
            port_native_arena_reject("room DMA destination", size);
        if (roomCtx->curRoom.segment != NULL) {
            s32 oldRoom = roomCtx->curRoom.num;
            uintptr_t oldDst = (uintptr_t)roomCtx->curRoom.segment;
            u32 oldSize;
            if (oldRoom < 0 || oldRoom >= play->roomList.count ||
                play->roomList.romFiles[oldRoom].vromEnd < play->roomList.romFiles[oldRoom].vromStart)
                port_native_arena_reject("resident room metadata", 0);
            oldSize = play->roomList.romFiles[oldRoom].vromEnd - play->roomList.romFiles[oldRoom].vromStart;
            if (!port_native_arena_span((uintptr_t)roomCtx->bufPtrs[0], (uintptr_t)roomCtx->bufPtrs[1], oldDst, oldSize) ||
                (dst < oldDst + oldSize && oldDst < dst + size))
                port_native_arena_reject("room DMA overlaps resident room", size);
        }

        roomCtx->prevRoom = roomCtx->curRoom;''')
    text = one(text,
        '''        size = play->roomList.romFiles[roomNum].vromEnd - play->roomList.romFiles[roomNum].vromStart;
        roomCtx->roomRequestAddr = (void*)ALIGN16((uintptr_t)roomCtx->bufPtrs[roomCtx->activeBufPage] -
                                                  ((size + 8) * roomCtx->activeBufPage + 7));''',
        '        roomCtx->roomRequestAddr = (void*)dst;')
    return '#include "native_arena.h"\n' + text

def animation(text):
    old = """        osCreateMesgQueue(&task->data.loadPlayerFrame.msgQueue, &task->data.loadPlayerFrame.msg, 1);
        DMA_REQUEST_ASYNC(&task->data.loadPlayerFrame.req, frameTable,
                          LINK_ANIMATION_OFFSET(linkAnimHeader->segment, ((sizeof(Vec3s) * limbCount + 2) * frame)),
                          sizeof(Vec3s) * limbCount + 2, 0, &task->data.loadPlayerFrame.msgQueue, NULL,
                          "../z_skelanime.c", 2004);"""
    new = """        size_t stride;
        uintptr_t vrom;
        if (!linkAnimHeader || !frameTable || limbCount < 0 ||
            (size_t)limbCount > ((size_t)-1 - 2) / sizeof(Vec3s))
            port_native_arena_reject("Link animation frame metadata", 0);
        stride = sizeof(Vec3s) * (size_t)limbCount + 2;
        if (!port_native_frame_slice((uintptr_t)_link_animetionSegmentRomStart,
                                     (uintptr_t)_link_animetionSegmentRomEnd,
                                     SEGMENT_OFFSET(linkAnimHeader->segment), frame, stride, &vrom))
            port_native_arena_reject("Link animation frame DMA", stride);
        osCreateMesgQueue(&task->data.loadPlayerFrame.msgQueue, &task->data.loadPlayerFrame.msg, 1);
        if (DMA_REQUEST_ASYNC(&task->data.loadPlayerFrame.req, frameTable, vrom, stride, 0,
                              &task->data.loadPlayerFrame.msgQueue, NULL, "../z_skelanime.c", 2004) != 0)
            port_native_arena_reject("Link animation frame admission", stride);"""
    return '#include "native_arena.h"\n#include "native_asset_span.h"\n' + one(text, old, new)

def apply(oot: Path, tree: Path):
    pending = {}
    for name, transform in (("game", game), ("z_scene", objects), ("z_room", rooms),
                            ("z_skelanime", animation)):
        rel = f"src/code/{name}.c"
        path = tree / rel
        pending[path] = transform((path if path.is_file() else oot / rel).read_text())
    for path, body in pending.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
