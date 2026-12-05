"""Build the exact-game turn-order predictor DoABC used by the P overlay.

The predictor temporarily applies the same end-of-turn unit filtering that
GameMaster.finalizeTurn performs, then calls the game's own TeamManager._-m1v
method. It snapshots and restores every cursor and unit vector it touches.
"""

def build_predictor_abc(e):
    b=e.Builder(); q=b.q
    Q={key:q('',key) for key in (
        'Object','void','Boolean','int','String','panel','simDead','visibleRows',
        'rowCount','arrow','warning','init','hide','reset','beginRows',
        'registerRow','isSimDead','onPanelTouch','predictNext','updateArrow',
        'touchable','addEventListener','removeEventListener','getTouch',
        'getLocation','phase','y','stopImmediatePropagation','indexOf','push',
        'length','splice','refresh','lastText','text','x','rotation','alpha',
        'addChild','dispose','removeElement','addElementToCertainSortingLayer',
        'scene','gameMaster','teams','value','_-Sl','_-iV','_-jy','_-m1v',
        '_-q1v','isActive','_-oS','_-Ec','_-FA','_-VV','eliminated','_-FP',
        'units','getUnits','squad','isLocal','POINTERS_LAYER','TOUCH','ENDED',
    )}
    Q.update({
        'mod':q('wormixmod','OpponentTurnOrderPredictor'),
        'Pmod':q('wormixmod','OpponentTurnOrder'),
        'Singletons':q('ru.pragmatix.wormix.controller','Singletons'),
        'services':q('','_-t'),
        'TouchEvent':q('starling.events','TouchEvent'),
        'TouchPhase':q('starling.events','TouchPhase'),
        'Sprite':q('starling.display','Sprite'),
        'Quad':q('starling.display','Quad'),
        'SortingLayer':q('ru.pragmatix.wormix.scene','SortingLayer'),
        'squadI':q('ru.pragmatix.wormix.objects:IUnit','squad'),
        'unitX':q('ru.pragmatix.wormix.objects:IUnit','x'),
        'unitY':q('ru.pragmatix.wormix.objects:IUnit','y'),
        'arraySplice':q('','splice'),
        'vectorSplice':q('http://adobe.com/AS3/2006/builtin','splice'),
        'vectorIndexOf':q('http://adobe.com/AS3/2006/builtin','indexOf'),
        'Array':q('','Array'),
    })
    arr=b.runtime()
    Q['arr']=arr
    gold=b.uint(0xFFD700)
    shaft_wing_rot=b.dbl(0.7853981633974483)
    shaft_wing_neg=b.dbl(-0.7853981633974483)
    arrow_alpha=b.dbl(0.95)

    def gl(a,n):e.get(a,n)
    def sl(a,n):e.put(a,n)
    def prop(a,name):a.op(0x60,Q['mod']);a.op(0x66,Q[name])
    def setp(a,name,fn):a.op(0x60,Q['mod']);fn();a.op(0x61,Q[name])
    def pbyte(a,n):a.op(0x24,n)
    def new_array(a,local):
        a.op(0x5d,Q['Array']);a.op(0x4a,Q['Array'],0);sl(a,local)

    # Standard class/instance/script initializers.
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0xd0);a.op(0x49,0);a.op(0x47);iinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x47);cinit=a.out()
    a=e.ASM();a.op(0xd0);a.op(0x30);a.op(0x5d,Q['mod']);a.op(0x60,Q['Object']);a.op(0x30)
    a.op(0x60,Q['Object']);a.op(0x58,0);a.op(0x1d);a.op(0x68,Q['mod']);a.op(0x47)
    scriptinit=a.out()

    # init(panel): make the panel a touch surface and attach one bubbling listener.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'panel');gl(a,1);a.br(0x13,'same_panel')
    prop(a,'panel');a.br(0x12,'attach')
    prop(a,'panel');a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['removeEventListener'],2)
    a.mark('attach')
    setp(a,'panel',lambda:gl(a,1))
    gl(a,1);a.op(0x26);a.op(0x61,Q['touchable'])
    gl(a,1);a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['addEventListener'],2)
    prop(a,'simDead');a.br(0x11,'same_panel')
    new_array(a,2);setp(a,'simDead',lambda:gl(a,2))
    a.mark('same_panel');a.op(0x47);init=a.out()

    # hide(): detach the panel listener and remove only our own world-space arrow.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'panel');a.br(0x12,'arrow')
    prop(a,'panel');a.op(0x60,Q['TouchEvent']);a.op(0x66,Q['TOUCH'])
    a.op(0x60,Q['mod']);a.op(0x66,Q['onPanelTouch'])
    a.op(0x4f,Q['removeEventListener'],2)
    setp(a,'panel',lambda:a.op(0x20))
    a.mark('arrow')
    prop(a,'arrow');a.br(0x12,'done')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,1)
    gl(a,1);a.br(0x12,'dispose_only')
    gl(a,1);prop(a,'arrow');a.op(0x4f,Q['removeElement'],1)
    a.mark('dispose_only')
    prop(a,'arrow');a.op(0x4f,Q['dispose'],0)
    setp(a,'arrow',lambda:a.op(0x20))
    a.mark('done');a.op(0x47);hide=a.out()

    # reset(): called only when the P menu moves to a different battle screen.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    a.op(0x60,Q['mod']);a.op(0x4f,Q['hide'],0)
    new_array(a,1);setp(a,'simDead',lambda:gl(a,1))
    new_array(a,1);setp(a,'visibleRows',lambda:gl(a,1))
    setp(a,'rowCount',lambda:a.op(0x24,0))
    setp(a,'warning',lambda:a.op(0x27))
    a.op(0x47);reset=a.out()

    # beginRows(): clear the hit-test map before each text refresh.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    new_array(a,1);setp(a,'visibleRows',lambda:gl(a,1))
    setp(a,'rowCount',lambda:a.op(0x24,0))
    a.op(0x47);begin_rows=a.out()

    # registerRow(unit): preserve the exact row -> unit mapping displayed by P.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'visibleRows');a.br(0x11,'has_rows')
    new_array(a,2);setp(a,'visibleRows',lambda:gl(a,2))
    a.mark('has_rows')
    prop(a,'visibleRows');gl(a,1);a.op(0x4f,Q['push'],1)
    prop(a,'rowCount');a.op(0x24,1);a.op(0xa0);a.op(0x61,Q['rowCount'])
    a.op(0x47);register_row=a.out()

    # isSimDead(unit): Boolean.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    prop(a,'simDead');a.br(0x12,'false')
    prop(a,'simDead');gl(a,1);a.op(0x46,Q['indexOf'],1);a.op(0x24,0);a.br(0x18,'true')
    a.mark('false');a.op(0x27);a.op(0x48)
    a.mark('true');a.op(0x26);a.op(0x48)
    is_sim_dead=a.out()

    # onPanelTouch(event): tap a displayed row to toggle its hypothetical faint.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.op(0x4f,Q['stopImmediatePropagation'],0)
    gl(a,1);prop(a,'panel');a.op(0x46,Q['getTouch'],1);sl(a,2)
    gl(a,2);a.br(0x12,'done')
    gl(a,2);a.op(0x66,Q['phase']);a.op(0x60,Q['TouchPhase']);a.op(0x66,Q['ENDED']);a.br(0x14,'done')
    gl(a,2);prop(a,'panel');a.op(0x46,Q['getLocation'],1);a.op(0x66,Q['y']);sl(a,3)
    gl(a,3);pbyte(a,18);a.br(0x15,'done')
    gl(a,3);prop(a,'rowCount');pbyte(a,26);a.op(0xa2);pbyte(a,18);a.op(0xa0);a.br(0x18,'done')
    gl(a,3);pbyte(a,18);a.op(0xa1);pbyte(a,26);a.op(0xa3);a.op(0x73);sl(a,4)
    prop(a,'visibleRows');gl(a,4);a.op(0x66,Q['arr']);sl(a,5)
    gl(a,5);a.br(0x12,'done')
    prop(a,'simDead');a.br(0x11,'has_sim')
    new_array(a,6);setp(a,'simDead',lambda:gl(a,6))
    a.mark('has_sim')
    prop(a,'simDead');gl(a,5);a.op(0x46,Q['indexOf'],1);sl(a,6)
    gl(a,6);pbyte(a,0);a.br(0x15,'add_sim')
    prop(a,'simDead');gl(a,6);pbyte(a,1);a.op(0x4f,Q['arraySplice'],2)
    a.br(0x10,'refresh')
    a.mark('add_sim')
    prop(a,'simDead');gl(a,5);a.op(0x4f,Q['push'],1)
    a.mark('refresh')
    a.op(0x60,Q['Pmod']);a.op(0x20);a.op(0x61,Q['lastText'])
    a.op(0x60,Q['Pmod']);a.op(0x4f,Q['refresh'],0)
    a.mark('done');a.op(0x47);panel_touch=a.out()

    # predictNext(gameMaster): invoke the ORIGINAL manager._-m1v() selection
    # routine after applying finalizeTurn's disposed-unit filtering to temporary
    # vectors. Every cursor and vector is restored before returning.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    setp(a,'warning',lambda:a.op(0x27))
    gl(a,1);a.br(0x12,'early_null')
    gl(a,1);a.op(0x66,Q['_-Sl']);sl(a,2)
    gl(a,2);a.br(0x12,'early_null')
    gl(a,2);a.op(0x66,Q['teams']);sl(a,3)
    gl(a,3);a.br(0x12,'early_null')
    gl(a,3);a.op(0x66,Q['length']);sl(a,4)
    gl(a,4);pbyte(a,0);a.br(0x13,'early_null')
    gl(a,2);a.op(0x66,Q['_-iV']);sl(a,33)
    gl(a,33);a.br(0x12,'early_null')
    gl(a,33);a.op(0x66,Q['value']);sl(a,5)
    # Locals 6..11 are snapshot arrays; 12..35 are loop/simulation scratch.
    pbyte(a,0);sl(a,25)  # modified=false
    a.op(0x20);sl(a,30)  # result=null
    a.mark('try_start')
    for n in range(6,12):new_array(a,n)
    prop(a,'simDead');sl(a,18)
    gl(a,18);a.br(0x11,'sim_ready')
    new_array(a,19);setp(a,'simDead',lambda:gl(a,19));prop(a,'simDead');sl(a,18)
    a.mark('sim_ready')
    pbyte(a,0);sl(a,22)  # totalUnits
    pbyte(a,0);sl(a,12)  # teamIndex
    a.br(0x10,'team_snapshot_guard')
    a.mark('team_snapshot',back=True)
    gl(a,3);gl(a,12);a.op(0x66,Q['arr']);sl(a,13)  # team
    gl(a,13);a.br(0x12,'snapshot_unsafe')
    gl(a,6);gl(a,13);a.op(0x66,Q['_-Ec']);a.op(0x4f,Q['push'],1)
    gl(a,7);gl(a,13);a.op(0x66,Q['_-FA']);a.op(0x4f,Q['push'],1)
    gl(a,13);a.op(0x66,Q['_-oS']);sl(a,14)  # squads
    gl(a,14);a.br(0x12,'snapshot_unsafe')
    pbyte(a,0);sl(a,15)  # squadIndex
    a.br(0x10,'squad_snapshot_guard')
    a.mark('squad_snapshot',back=True)
    gl(a,14);gl(a,15);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,16);a.br(0x12,'snapshot_unsafe')
    gl(a,8);gl(a,16);a.op(0x4f,Q['push'],1)
    gl(a,9);gl(a,16);a.op(0x66,Q['_-FP']);a.op(0x4f,Q['push'],1)
    gl(a,10);gl(a,16);a.op(0x66,Q['units']);a.op(0x4f,Q['push'],1)
    gl(a,16);a.op(0x27);a.op(0x46,Q['getUnits'],1);sl(a,17)
    gl(a,17);a.br(0x12,'snapshot_unsafe')
    pbyte(a,0);sl(a,20)  # deadIndex
    a.br(0x10,'dead_guard')
    a.mark('dead_loop',back=True)
    gl(a,18);gl(a,20);a.op(0x66,Q['arr']);sl(a,21)
    gl(a,21);a.br(0x12,'dead_next')
    gl(a,21);a.op(0x66,Q['squadI']);gl(a,16);a.br(0x14,'dead_next')
    gl(a,17);gl(a,21);a.op(0x46,Q['vectorIndexOf'],1);sl(a,23)
    gl(a,23);pbyte(a,0);a.br(0x15,'dead_next')
    gl(a,17);gl(a,23);pbyte(a,1);a.op(0x4f,Q['vectorSplice'],2)
    a.mark('dead_next');a.op(0xc2,20)
    a.mark('dead_guard');gl(a,20);gl(a,18);a.op(0x66,Q['length']);a.br(0x15,'dead_loop')
    gl(a,11);gl(a,17);a.op(0x4f,Q['push'],1)
    gl(a,22);gl(a,17);a.op(0x66,Q['length']);a.op(0xa0);sl(a,22)
    a.op(0xc2,15)
    a.mark('squad_snapshot_guard');gl(a,15);gl(a,14);a.op(0x66,Q['length']);a.br(0x15,'squad_snapshot')
    a.op(0xc2,12)
    a.mark('team_snapshot_guard');gl(a,12);gl(a,4);a.br(0x15,'team_snapshot')
    # All snapshots are complete. Begin mutation of temporary vectors.
    a.op(0x26);sl(a,25)  # modified=true before the first replacement
    pbyte(a,0);sl(a,12)
    a.br(0x10,'apply_guard')
    a.mark('apply_loop',back=True)
    gl(a,8);gl(a,12);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,11);gl(a,12);a.op(0x66,Q['arr']);sl(a,17)
    gl(a,16);gl(a,17);a.op(0x61,Q['units'])
    a.op(0xc2,12)
    a.mark('apply_guard');gl(a,12);gl(a,8);a.op(0x66,Q['length']);a.br(0x15,'apply_loop')
    # Validate the original game's odd Team.isActive / eligible-squad edge case.
    pbyte(a,0);sl(a,24)  # activeTeamCount
    pbyte(a,0);sl(a,12)
    a.br(0x10,'active_guard')
    a.mark('active_loop',back=True)
    gl(a,3);gl(a,12);a.op(0x66,Q['arr']);sl(a,13)
    gl(a,13);a.op(0x46,Q['isActive'],0);a.br(0x12,'active_next')
    gl(a,24);pbyte(a,1);a.op(0xa0);sl(a,24)
    gl(a,13);a.op(0x66,Q['_-oS']);sl(a,14)
    pbyte(a,0);sl(a,15)
    a.op(0x27);sl(a,26)  # hasEligible=false
    a.br(0x10,'eligible_guard')
    a.mark('eligible_loop',back=True)
    gl(a,14);gl(a,15);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,16);a.op(0x66,Q['eliminated']);a.br(0x11,'eligible_next')
    gl(a,16);a.op(0x46,Q['_-VV'],0);a.br(0x11,'eligible_next')
    a.op(0x26);sl(a,26)
    a.mark('eligible_next');a.op(0xc2,15)
    a.mark('eligible_guard');gl(a,15);gl(a,14);a.op(0x66,Q['length']);a.br(0x15,'eligible_loop')
    gl(a,26);a.br(0x11,'active_next')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'restore_path')
    a.mark('active_next');a.op(0xc2,12)
    a.mark('active_guard');gl(a,12);gl(a,4);a.br(0x15,'active_loop')
    # No active team means no next actor, not an invented round-robin result.
    prop(a,'warning');a.br(0x11,'restore_path')
    gl(a,24);pbyte(a,0);a.br(0x13,'restore_path')
    # Current-team shortcut in _-d1F can select it even when isActive() is false.
    gl(a,5);pbyte(a,42);a.br(0x13,'simulate')
    gl(a,5);pbyte(a,0);a.br(0x15,'bad_index')
    gl(a,5);gl(a,4);a.br(0x18,'bad_index')
    gl(a,2);a.op(0x66,Q['_-jy']);a.br(0x11,'simulate')
    gl(a,3);gl(a,5);a.op(0x66,Q['arr']);sl(a,27)
    gl(a,27);a.op(0x46,Q['_-q1v'],0);a.br(0x11,'simulate')
    gl(a,27);a.op(0x46,Q['isActive'],0);a.br(0x11,'simulate')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'restore_path')
    a.mark('bad_index')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'restore_path')
    # Repeatedly invoke the exact game method until the next non-local unit appears.
    a.mark('simulate')
    new_array(a,29)  # seen units
    pbyte(a,0);sl(a,27)  # step
    a.op(0x20);sl(a,30)  # result=null
    a.br(0x10,'step_guard')
    a.mark('step_loop',back=True)
    gl(a,2);a.op(0x46,Q['_-m1v'],0);sl(a,28)
    gl(a,28);a.br(0x12,'restore_path')
    gl(a,29);gl(a,28);a.op(0x46,Q['indexOf'],1);pbyte(a,0);a.br(0x18,'restore_path')
    gl(a,29);gl(a,28);a.op(0x4f,Q['push'],1)
    gl(a,28);a.op(0x66,Q['squadI']);sl(a,31)
    gl(a,31);a.br(0x12,'unsafe_candidate')
    gl(a,31);a.op(0x46,Q['isLocal'],0);a.br(0x11,'next_step')
    gl(a,28);sl(a,30)
    a.br(0x10,'restore_path')
    a.mark('unsafe_candidate')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'restore_path')
    a.mark('next_step');a.op(0xc2,27)
    a.mark('step_guard');gl(a,27);gl(a,22);pbyte(a,1);a.op(0xa0);a.br(0x15,'step_loop')
    a.mark('restore_path')
    a.mark('try_end')
    a.br(0x10,'restore')
    # Catch all VM exceptions from the original scheduler, then restore snapshots.
    a.mark('catch')
    a.op(0x29)
    setp(a,'warning',lambda:a.op(0x26))
    a.op(0x20);sl(a,30)
    gl(a,25);a.br(0x12,'catch_no_mutation')
    a.br(0x10,'restore')
    a.mark('catch_no_mutation')
    gl(a,30);a.op(0x48)
    # Restore manager/team/squad cursors and the original unit vectors.
    a.mark('restore')
    gl(a,2);a.op(0x66,Q['_-iV']);gl(a,5);a.op(0x61,Q['value'])
    pbyte(a,0);sl(a,12)
    a.br(0x10,'restore_team_guard')
    a.mark('restore_team_loop',back=True)
    gl(a,3);gl(a,12);a.op(0x66,Q['arr']);sl(a,13)
    gl(a,13);gl(a,6);gl(a,12);a.op(0x66,Q['arr']);a.op(0x61,Q['_-Ec'])
    gl(a,13);gl(a,7);gl(a,12);a.op(0x66,Q['arr']);a.op(0x61,Q['_-FA'])
    a.op(0xc2,12)
    a.mark('restore_team_guard');gl(a,12);gl(a,4);a.br(0x15,'restore_team_loop')
    pbyte(a,0);sl(a,32)
    a.br(0x10,'restore_squad_guard')
    a.mark('restore_squad_loop',back=True)
    gl(a,8);gl(a,32);a.op(0x66,Q['arr']);sl(a,16)
    gl(a,16);gl(a,9);gl(a,32);a.op(0x66,Q['arr']);a.op(0x61,Q['_-FP'])
    gl(a,16);gl(a,10);gl(a,32);a.op(0x66,Q['arr']);a.op(0x61,Q['units'])
    a.op(0xc2,32)
    a.mark('restore_squad_guard');gl(a,32);gl(a,8);a.op(0x66,Q['length']);a.br(0x15,'restore_squad_loop')
    gl(a,30);a.op(0x48)
    # Early exits before any temporary mutation.
    a.mark('snapshot_unsafe')
    setp(a,'warning',lambda:a.op(0x26))
    a.br(0x10,'early_null')
    a.mark('early_null');a.op(0x20);a.op(0x48)
    code_predict=a.out()
    exceptions=[(a.labels['try_start'],a.labels['try_end'],a.labels['catch'],0,0)]

    # updateArrow(target): persistent gold pointer in the game's pointer layer.
    a=e.ASM();a.op(0xd0);a.op(0x30)
    gl(a,1);a.br(0x12,'remove')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,3)
    gl(a,3);a.br(0x12,'done')
    prop(a,'arrow');a.br(0x11,'position')
    a.op(0x5d,Q['Sprite']);a.op(0x4a,Q['Sprite'],0);sl(a,2)
    gl(a,2);a.op(0x27);a.op(0x61,Q['touchable'])
    gl(a,2);a.op(0x2f,arrow_alpha);a.op(0x61,Q['alpha'])
    # Vertical shaft.
    a.op(0x5d,Q['Quad']);pbyte(a,6);pbyte(a,24);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.b.extend(b'\x24\xfd');a.op(0x61,Q['x'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    # Left and right arrowhead strokes.
    a.op(0x5d,Q['Quad']);pbyte(a,5);pbyte(a,14);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.op(0x2f,shaft_wing_rot);a.op(0x61,Q['rotation'])
    gl(a,4);a.b.extend(b'\x24\xf8');a.op(0x61,Q['x'])
    gl(a,4);pbyte(a,14);a.op(0x61,Q['y'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    a.op(0x5d,Q['Quad']);pbyte(a,5);pbyte(a,14);a.op(0x2e,gold);a.op(0x4a,Q['Quad'],3);sl(a,4)
    gl(a,4);a.op(0x2f,shaft_wing_neg);a.op(0x61,Q['rotation'])
    gl(a,4);pbyte(a,8);a.op(0x61,Q['x'])
    gl(a,4);pbyte(a,14);a.op(0x61,Q['y'])
    gl(a,2);gl(a,4);a.op(0x4f,Q['addChild'],1)
    setp(a,'arrow',lambda:gl(a,2))
    gl(a,3);prop(a,'arrow');a.op(0x60,Q['SortingLayer']);a.op(0x66,Q['POINTERS_LAYER']);a.op(0x4f,Q['addElementToCertainSortingLayer'],2)
    a.mark('position')
    prop(a,'arrow');gl(a,1);a.op(0x66,Q['unitX']);a.op(0x61,Q['x'])
    prop(a,'arrow');gl(a,1);a.op(0x66,Q['unitY']);pbyte(a,70);a.op(0xa1);a.op(0x61,Q['y'])
    a.br(0x10,'done')
    a.mark('remove')
    prop(a,'arrow');a.br(0x12,'done')
    a.op(0x60,Q['Singletons']);a.op(0x66,Q['services']);a.op(0x66,Q['scene']);sl(a,3)
    gl(a,3);a.br(0x12,'remove_dispose')
    gl(a,3);prop(a,'arrow');a.op(0x4f,Q['removeElement'],1)
    a.mark('remove_dispose')
    prop(a,'arrow');a.op(0x4f,Q['dispose'],0)
    setp(a,'arrow',lambda:a.op(0x20))
    a.mark('done');a.op(0x47);update_arrow=a.out()

    methods=[(0,Q['void'],[]),(0,Q['void'],[]),(0,Q['void'],[]),
             (1,Q['void'],[Q['Object']]),(0,Q['void'],[]),(0,Q['void'],[]),
             (0,Q['void'],[]),(1,Q['void'],[Q['Object']]),
             (1,Q['Boolean'],[Q['Object']]),(1,Q['void'],[Q['Object']]),
             (1,Q['Object'],[Q['Object']]),(1,Q['void'],[Q['Object']])]
    codes=[(iinit,2,1,4,5),(cinit,1,1,3,4),(scriptinit,3,1,1,3),
           (init,6,4,3,4),(hide,5,3,3,4),(reset,3,2,3,4),
           (begin_rows,3,2,3,4),(register_row,4,2,3,4),
           (is_sim_dead,3,2,3,4),(panel_touch,7,7,3,4),
           (code_predict,12,36,3,4,exceptions),(update_arrow,8,5,3,4)]
    output=bytearray(b.constants());output+=e.vu(len(methods))
    for argc,ret,args in methods:
        output+=e.vu(argc)+e.vu(ret)
        for arg in args:output+=e.vu(arg)
        output+=e.vu(0)+b'\0'
    output+=e.vu(0)  # metadata
    output+=e.vu(1)+e.vu(Q['mod'])+e.vu(Q['Object'])+b'\0'+e.vu(0)+e.vu(0)+e.vu(0)
    output+=e.vu(1)+e.vu(15)  # 6 static slots + 9 static methods
    for name,typeq in [('panel',Q['Object']),('simDead',Q['Object']),
        ('visibleRows',Q['Object']),('rowCount',Q['int']),('arrow',Q['Object']),
        ('warning',Q['Boolean'])]:
        output+=e.vu(Q[name])+b'\0'+e.vu(0)+e.vu(typeq)+e.vu(0)
    for i,name in [(3,'init'),(4,'hide'),(5,'reset'),(6,'beginRows'),
                   (7,'registerRow'),(8,'isSimDead'),(9,'onPanelTouch'),
                   (10,'predictNext'),(11,'updateArrow')]:
        output+=e.vu(Q[name])+b'\1'+e.vu(0)+e.vu(i)
    output+=e.vu(1)+e.vu(2)+e.vu(1)+e.vu(Q['mod'])+b'\4'+e.vu(1)+e.vu(0)
    output+=e.vu(len(codes))
    for i,entry in enumerate(codes):
        code,stack,localcount,idepth,mdepth=entry[:5]
        ex=entry[5] if len(entry)>5 else []
        output+=(e.vu(i)+e.vu(stack)+e.vu(localcount)+e.vu(idepth)+e.vu(mdepth)+
                 e.vu(len(code))+code+e.vu(len(ex)))
        for item in ex:
            for value in item:output+=e.vu(value)
        output+=e.vu(0)
    result=bytes(output)
    return result,{'class':'wormixmod::OpponentTurnOrderPredictor',
                   'algorithm':'GameMaster._-C1b -> TeamManager._-m1v -> TeamManager._-d1F -> Team._-q1V -> Squad._-kK',
                   'temporary_state':'disposed and hypothetical-dead units filtered; all pointers/vectors restored',
                   'methods':len(methods),'runtime_tested':False}
