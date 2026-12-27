"""L10s r2228o cleaning: packed 3-level humidity and TIGHT_MOPPING, not gen5 keys."""
from .errors import normalize_errors
from . import rooms

FIELDS={'state':(2,1),'error':(2,2),'task':(4,7),'mode':(4,23),
        'customized':(4,26),'suction':(4,4),'tight':(4,29),'base':(4,25)}


def read_values(cloud):
    response=cloud.send('get_properties',[dict(did=str(cloud.device_id),siid=s,piid=p)
                                        for s,p in FIELDS.values()],retry_count=0)
    if not isinstance(response,list):raise RuntimeError('Nie udało się odczytać ustawień L10s Ultra.')
    pairs={(x.get('siid'),x.get('piid')):x.get('value') for x in response if isinstance(x,dict) and x.get('code')==0}
    return normalize_errors({key:pairs.get(pair) for key,pair in FIELDS.items()},'dreame.vacuum.r2228o')


def ready(values):
    from .cleaning import ensure_idle
    ensure_idle(values)
    if values['mode'] & 3 not in (0,1,2):raise RuntimeError('Nieznany tryb sprzątania L10s Ultra.')
    if type(values['base']) is not int or values['base'] not in (0,2):
        raise RuntimeError('Stacja wykonuje czynność lub nie odczytano jej gotowości.')


def options(cloud):
    values=read_values(cloud);ready(values)
    suction=values['suction'];water=(values['mode']>>16)&255;tight=values['tight']
    result=dict(legacy_l10s=True,mode_codes=[0,1,2],genius_supported=False,genius=0,genius_mode=None,
                mode={0:2,1:1,2:0}[values['mode']&3],rooms=[],rooms_error='',
                suction_supported=type(suction) is int and suction in (0,1,2,3),suction=suction,
                max_suction_supported=False,max_suction=0,
                water_level=water if water in (1,2,3) else None,
                wetness=None,route_supported=type(tight) is int and tight in (0,1),
                cleaning_route=1 if tight==0 else 2 if tight==1 else None,
                room_settings={},room_settings_error='W L10s używaj wspólnych parametrów wybranych pomieszczeń.')
    try:
        snapshot=rooms.read_rooms(cloud)
        result.update({k:snapshot[k] for k in ('map_id','rooms','sequence')})
    except RuntimeError as error:result['rooms_error']=str(error)
    return result


def start(cloud,plan):
    from .cleaning import validate_plan,set_value
    validate_plan(plan)
    if (plan['profile']!='custom' or plan['mode'] not in (0,1,2)
            or any(k in plan for k in ('wetness','individual','cleaning_route'))
            or plan.get('max_suction',0)!=0):
        raise RuntimeError('Wybrane funkcje nie są obsługiwane przez L10s Ultra.')
    values=read_values(cloud);ready(values)
    if values['customized'] not in (None,0,1):raise RuntimeError('Nieznany format ustawień pomieszczeń L10s.')
    if 'suction' in plan and (type(values['suction']) is not int or values['suction'] not in (0,1,2,3)):
        raise RuntimeError('Nie odczytano siły ssania L10s Ultra.')
    if 'tight_mopping' in plan and (type(values['tight']) is not int or values['tight'] not in (0,1)):
        raise RuntimeError('Nie odczytano obsługi zagęszczonego mopowania.')
    current_water=(values['mode']>>16)&255
    if 'water_level' in plan and current_water not in (1,2,3):
        raise RuntimeError('Nie odczytano nawilżenia L10s Ultra.')
    selected=plan.get('scope','all')=='rooms';snapshot=None
    if selected or 'cycles' in plan:
        snapshot=rooms.read_rooms(cloud)
        available={r['id'] for r in snapshot['rooms']}
        if snapshot['map_id']!=plan['map_id'] or (selected and not set(plan['rooms']).issubset(available)) or (
                not selected and set(plan['all_rooms'])!=available):
            raise RuntimeError('Mapa lub pomieszczenia zmieniły się. Otwórz kreator ponownie.')
        identifiers=(plan['rooms'] if selected else [i for i in snapshot['sequence'] if i in available]
                     +[r['id'] for r in snapshot['rooms'] if r['id'] not in snapshot['sequence']])
        rooms.segment_parameters(values)
    wire_mode={0:2,1:1,2:0}[plan['mode']]
    packed=(values['mode']&~3)|wire_mode
    if 'water_level' in plan:
        packed=(packed&~(255<<16))|(plan['water_level']<<16)
    if values['customized']==1:set_value(cloud,4,26,0)
    set_value(cloud,4,23,packed)
    if 'suction' in plan:set_value(cloud,4,4,plan['suction'])
    if 'tight_mopping' in plan:set_value(cloud,4,29,plan['tight_mopping'])

    def confirmed():
        current=read_values(cloud);ready(current)
        matches=current['mode']==packed and current['customized'] in (None,0)
        matches &= 'suction' not in plan or current['suction']==plan['suction']
        matches &= 'tight_mopping' not in plan or current['tight']==plan['tight_mopping']
        if not matches:raise RuntimeError('L10s nie potwierdził parametrów. Nie uruchomiono sprzątania; odczytaj ustawienia ponownie.')
        return current
    current=confirmed()
    if snapshot:
        # L10s saved maps omit cleanset/cleanareaorder, so a persistent order
        # write cannot be verified by read_rooms. Send the selected rooms in
        # the START payload, without editing the saved map's global sequence.
        latest=rooms.read_rooms(cloud)
        if latest['map_id']!=snapshot['map_id'] or {r['id'] for r in latest['rooms']}!={r['id'] for r in snapshot['rooms']}:
            raise RuntimeError('Mapa zmieniła się. Nie uruchomiono sprzątania.')
        current=confirmed();fan,water=rooms.segment_parameters(current)
        # Upstream clean_segment uses 1 when CUSTOMIZED_CLEANING is supported,
        # including L10s (4.26 exists); gen5 alone is not the deciding flag.
        constant_order=values['customized'] is not None
        rooms.send_segments(cloud,[[i,plan.get('cycles',1),fan,water,1 if constant_order else n]
                                  for n,i in enumerate(identifiers,1)])
    else:
        from .client import send_action
        send_action(cloud,'2')
    return {'message':'Robot potwierdził rozpoczęcie sprzątania L10s Ultra.'}
