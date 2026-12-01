from score.drafts import Problem


LOWEST_PITCH = 48
HIGHEST_PITCH = 72


def build_pitch_map(draft):
    mapping = {}
    for seat, part in draft.seats.items():
        shifted = {}
        for key, base in part['keys'].items():
            pitch = base + part['shift']
            if not LOWEST_PITCH <= pitch <= HIGHEST_PITCH:
                raise Problem('pitch_out_of_range')
            shifted[key] = pitch
        mapping[seat] = shifted
    return mapping
